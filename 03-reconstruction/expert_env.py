#!/usr/bin/env python3
"""Gira Expert 4.4 under Wine: set up an offline compile environment and drive it (experimental).

Linux only (or a Linux container / WSL2). Requires: wine (32-bit), Xvfb, xdotool, xwininfo, 7z.
On Debian/Ubuntu:
    sudo dpkg --add-architecture i386 && sudo apt-get update
    sudo apt-get install --no-install-recommends wine wine32 xvfb xdotool x11-utils p7zip-full imagemagick

Usage:
    python3 expert_env.py setup  [--home DIR]          download (after confirmation), verify, install
    python3 expert_env.py new    NAME [--template blank|muster]
    python3 expert_env.py export PROJECT.hs3 OUT.hst   open a project and "save to file" (no network transfer)
    python3 expert_env.py shot   FILE.png              screenshot of the virtual display (debugging)

Nothing is uploaded to a HomeServer: only Expert's "In Datei speichern" (save to file) is used.
Vendor files are downloaded from the vendors' own sites and are never redistributed by this project.
"""
import argparse
import collections
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

GIRA_URL = 'https://partner.gira.de/service/download/index.html?aid=100'
GIRA_ZIP_SHA256 = '92776d2148517b517f97f164c848a1f496ce33fac5221ff6c897ca735c72cb6a'
GIRA_SETUP = 'gira_Experte_Setup_v4.4.0.exe'
GIRA_SETUP_SHA256 = 'cbc5b22d341389f42de1e25178084b912ef7507042f393a702bc696b39649053'
MONO_URL = 'https://dl.winehq.org/wine/wine-mono/8.1.0/wine-mono-8.1.0-x86.msi'
MONO_SHA256 = '0ed3ec533aef79b2f312155931cf7b1080009ac0c5b4c2bcfeb678ac948e0810'

DEFAULT_HOME = pathlib.Path(os.environ.get('GIRA_EXPERT_HOME', pathlib.Path.home() / '.gira-expert'))
DISPLAY = os.environ.get('GIRA_EXPERT_DISPLAY', ':99')
FOLDER = 'HS+FS Experte 4.4'          # Expert's folder name; another version's is read from its installer
PROGRAM = 'drive_c/Program Files/Gira/' + FOLDER
PUBLIC = 'drive_c/users/Public/Documents'
PROJECTS_WIN = 'C:\\users\\{user}\\Documents\\Gira\\' + FOLDER + '\\Projekte'


class EnvError(RuntimeError):
    pass


def use_folder(folder):
    """Point the module at another Expert version's folder name (stored by setup in <home>/expert-folder.txt)."""
    global FOLDER, PROGRAM, PROJECTS_WIN
    FOLDER = folder
    PROGRAM = 'drive_c/Program Files/Gira/' + FOLDER
    PROJECTS_WIN = 'C:\\users\\{user}\\Documents\\Gira\\' + FOLDER + '\\Projekte'


def load_folder(home):
    marker = home / 'expert-folder.txt'
    if marker.exists():
        use_folder(marker.read_text('utf-8').strip())


# --------------------------------------------------------------------------- helpers

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def download(url, dest, expected):
    if dest.exists() and sha256_file(dest) == expected:
        print('already downloaded:', dest.name)
        return
    tmp = dest.with_suffix(dest.suffix + '.part')
    print('downloading', url)
    with urllib.request.urlopen(url, timeout=120) as resp, open(tmp, 'wb') as out:
        shutil.copyfileobj(resp, out, 1 << 20)
    actual = sha256_file(tmp)
    if actual != expected:
        tmp.unlink()
        raise EnvError('checksum mismatch for %s (got %s); nothing installed' % (dest.name, actual))
    tmp.rename(dest)


def wine_env(home):
    # A minimal environment: very large environment variables crash the 32-bit Wine loader.
    return {'HOME': str(home), 'PATH': '/usr/bin:/bin', 'DISPLAY': DISPLAY, 'LANG': 'C.UTF-8',
            'WINEPREFIX': str(home / 'prefix'), 'WINEARCH': 'win32', 'WINEDEBUG': '-all'}


def wine(home, *args, cwd=None, wait=True, log=None):
    cmd = ['wine'] + list(args)
    out = open(log, 'w') if log else subprocess.DEVNULL
    if wait:
        return subprocess.run(cmd, env=wine_env(home), cwd=cwd, stdout=out, stderr=subprocess.STDOUT).returncode
    return subprocess.Popen(cmd, env=wine_env(home), cwd=cwd, stdout=out, stderr=subprocess.STDOUT)


def ensure_display():
    if subprocess.run(['xdpyinfo', '-display', DISPLAY], capture_output=True).returncode != 0:
        subprocess.Popen(['Xvfb', DISPLAY, '-screen', '0', '1280x1024x24'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)


def fix_names(root):
    """7z extracts the installer's Latin-1 file names as raw bytes; Wine needs UTF-8."""
    count = 0
    for base, dirs, files in os.walk(os.fsencode(root), topdown=False):
        for name in dirs + files:
            try:
                name.decode('utf-8')
            except UnicodeDecodeError:
                os.rename(os.path.join(base, name), os.path.join(base, name.decode('cp1252').encode('utf-8')))
                count += 1
    return count


def win_user(home):
    users = pathlib.Path(home, 'prefix/drive_c/users')
    names = [p.name for p in users.iterdir() if p.is_dir() and p.name != 'Public'] if users.exists() else []
    return names[0] if names else os.environ.get('USER', 'root')


def win_to_unix(home, path):
    if not re.match(r'^[A-Za-z]:\\', path):
        return pathlib.Path(path)
    return pathlib.Path(home, 'prefix', 'drive_' + path[0].lower(), *path[3:].split('\\'))


def unix_to_win(home, path):
    path = pathlib.Path(path).resolve()
    drive_c = pathlib.Path(home, 'prefix/drive_c').resolve()
    if drive_c in path.parents:
        return 'C:\\' + '\\'.join(path.relative_to(drive_c).parts)
    return 'Z:' + str(path).replace('/', '\\')


# --------------------------------------------------------------------------- setup

def setup(home, assume_yes=False, installer=None):
    for tool in ('wine', 'Xvfb', 'xdotool', 'xwininfo', '7z'):
        if not shutil.which(tool):
            raise EnvError('missing tool: %s (see the install line at the top of this file)' % tool)
    if installer:
        return setup_other(home, pathlib.Path(installer), assume_yes)
    print('This downloads the official Gira HS/FS Expert 4.4 package (about 250 MB) from partner.gira.de\n'
          'and wine-mono 8.1.0 (about 85 MB) from dl.winehq.org. By continuing you accept the Gira licence\n'
          'shipped with Expert (lizenz_gira.rtf / licence_gira.rtf).')
    if not assume_yes and input('Type YES to continue: ').strip() != 'YES':
        raise EnvError('not confirmed; nothing downloaded')
    home.mkdir(parents=True, exist_ok=True)
    dl = home / 'downloads'
    dl.mkdir(exist_ok=True)
    download(GIRA_URL, dl / 'gira-expert-4.4.zip', GIRA_ZIP_SHA256)
    download(MONO_URL, dl / 'wine-mono-8.1.0-x86.msi', MONO_SHA256)

    setup_exe = dl / GIRA_SETUP
    if not setup_exe.exists():
        with zipfile.ZipFile(dl / 'gira-expert-4.4.zip') as z:
            z.extract(GIRA_SETUP, dl)
    if sha256_file(setup_exe) != GIRA_SETUP_SHA256:
        raise EnvError('unexpected Expert setup checksum')
    extracted = dl / 'expert'
    if not extracted.exists():
        subprocess.run(['7z', 'x', '-y', '-o' + str(extracted), str(setup_exe)], check=True, stdout=subprocess.DEVNULL)
        fix_names(extracted)

    install(home, dl, extracted)


def setup_other(home, installer, assume_yes):
    """Install an Expert version this repository has not verified, from an installer (setup .exe or the ZIP
    around it) the user downloaded from Gira. Nothing is downloaded except wine-mono."""
    if not installer.is_file():
        raise EnvError('installer not found: %s' % installer)
    print('Installer %s\nSHA-256 %s\nThis Expert version is NOT verified by this repository: the compile automation,\n'
          'checks and record mappings were measured on Expert 4.4. Compare the checksum with what Gira publishes,\n'
          'and accept the Gira licence shipped with Expert.' % (installer, sha256_file(installer)))
    if not assume_yes and input('Type YES to continue: ').strip() != 'YES':
        raise EnvError('not confirmed; nothing installed')
    home.mkdir(parents=True, exist_ok=True)
    dl = home / 'downloads'
    dl.mkdir(exist_ok=True)
    download(MONO_URL, dl / 'wine-mono-8.1.0-x86.msi', MONO_SHA256)
    setup_exe = installer
    if zipfile.is_zipfile(installer):
        with zipfile.ZipFile(installer) as z:
            names = [n for n in z.namelist() if re.search(r'setup.*\.exe$', n, re.I) and '/' not in n.strip('/')]
            if len(names) != 1:
                raise EnvError('expected one setup .exe in the ZIP, found %s' % names)
            z.extract(names[0], dl)
            setup_exe = dl / names[0]
    extracted = dl / ('expert-' + sha256_file(setup_exe)[:12])
    if not extracted.exists():
        subprocess.run(['7z', 'x', '-y', '-o' + str(extracted), str(setup_exe)], check=True, stdout=subprocess.DEVNULL)
        fix_names(extracted)
    folders = [p.name for p in (extracted / '$DOCUMENTS' / 'Gira').iterdir()] if (extracted / '$DOCUMENTS' / 'Gira').is_dir() else []
    if len(folders) != 1:
        raise EnvError('cannot tell the Expert folder name from the installer (found %s)' % folders)
    use_folder(folders[0])
    (home / 'expert-folder.txt').write_text(folders[0], 'utf-8')
    install(home, dl, extracted)


def install(home, dl, extracted):
    ensure_display()
    if not (home / 'prefix').exists():
        print('initialising Wine prefix')
        wine(home, 'wineboot', '-i')
    prefix = home / 'prefix'
    program = prefix / PROGRAM
    if not (program / 'experte.exe').exists():
        program.mkdir(parents=True, exist_ok=True)
        for item in extracted.iterdir():
            if item.name.startswith('$'):
                continue
            dest = program / item.name
            (shutil.copytree if item.is_dir() else shutil.copy2)(item, dest)
        # $DOCUMENTS is the shared ("Public") documents folder, $APPDATA the user's roaming folder.
        shutil.copytree(extracted / '$DOCUMENTS', prefix / PUBLIC, dirs_exist_ok=True)
        user = win_user(home)
        shutil.copytree(extracted / '$APPDATA', prefix / 'drive_c/users' / user / 'AppData/Roaming', dirs_exist_ok=True)
    if not (prefix / 'drive_c/windows/mono').exists():
        print('installing wine-mono (for QuadConfig)')
        wine(home, 'msiexec', '/i', str(dl / 'wine-mono-8.1.0-x86.msi'), '/qn')
    print('ready:', program / 'experte.exe')


# --------------------------------------------------------------------------- UI automation

def _x(*args):
    return subprocess.run(list(args), env=dict(os.environ, DISPLAY=DISPLAY), capture_output=True, text=True).stdout


def windows():
    out = []
    for line in _x('xwininfo', '-root', '-tree').splitlines():
        m = re.match(r'\s+(0x[0-9a-f]+) "(.*)": \("([^"]*)".*?\)\s+(\d+)x(\d+)\+(-?\d+)\+(-?\d+)\s+\+(-?\d+)\+(-?\d+)', line)
        if m and m.group(3) != 'explorer.exe' and m.group(2) != 'Default IME' and int(m.group(4)) > 2:
            out.append({'title': m.group(2), 'w': int(m.group(4)), 'h': int(m.group(5)),
                        'x': int(m.group(8)), 'y': int(m.group(9))})
    return out


def find(pattern):
    return [w for w in windows() if re.search(pattern, w['title'])]


def wait_for(pattern, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        hit = find(pattern)
        if hit:
            return hit[0]
        time.sleep(0.5)
    raise EnvError('window %r did not appear' % pattern)


def click(x, y, repeat=1):
    _x('xdotool', 'mousemove', str(x), str(y), 'click', '--repeat', str(repeat), '1')


def type_text(text):
    _x('xdotool', 'type', '--delay', '30', text)


def shot(path):
    _x('import', '-window', 'root', str(path))


def is_main(w):
    return w['title'].startswith('HS Experte')


def message_boxes():
    return [w for w in windows() if not is_main(w) and 150 < w['w'] and 60 < w['h'] < 300
            and not w['title'].startswith('Projekt übertragen')]


ADDON_HELP = ('QuadConfig shows its "Addon Import" dialog: an add-on package of the project (qc_hsm, qc_hst, qc_hsp) '
              'was not accepted. Expert 4.4 ships 0-0.hsm with an unescaped "&" in its version.xml; prg_to_hs3.py '
              'repairs the copies in projects it generates (quad_project.repair_packages). Nothing was transferred.')


def addon_dialog():
    return [w for w in windows() if re.search(r'(?i)addon', w['title'])]


def dismiss(messages, limit=1):
    """Press the default (bottom centre) button of message boxes, recording their titles."""
    if addon_dialog():
        raise EnvError(ADDON_HELP)
    for w in message_boxes()[:limit]:
        messages.append(w['title'])
        if w['title'] == 'Achtung':
            # "Your settings make the HomeServer connect to the internet permanently": a notice about the
            # project's own internet setting. Return does not reliably reach the box (the transfer then stays
            # cancelled), so its "Übertragen" button (left of "Abbrechen", bottom right) is clicked. This box only
            # appears after "Starten", which export_hst presses only with the file tab confirmed.
            click(w['x'] + w['w'] - 127, w['y'] + w['h'] - 20)
        elif w['title'] == 'Bestätigung':
            # "Save the project before transferring?": the default button is "Ja" (yes)
            click(w['x'] + 20, w['y'] + 8)
            _x('xdotool', 'key', 'Return')
        else:
            click(w['x'] + w['w'] // 2, w['y'] + w['h'] - 28)
        time.sleep(1.5)


def stop_expert(home):
    """End every Wine process of this environment's prefix only (other prefixes keep running)."""
    subprocess.run(['wineserver', '-k'], env=wine_env(home), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)


def start_expert(home, *args):
    stop_expert(home)
    ensure_display()
    return wine(home, 'experte.exe', *args, cwd=home / 'prefix' / PROGRAM, wait=False, log=home / 'experte.log')


def first_run_dialog():
    w = find('einrichten')
    if w:
        click(w[0]['x'] + 420, w[0]['y'] + 321)       # "Ok": accept default folders
        time.sleep(3)
        return True
    return False


def new_project(home, name, template='blank'):
    if not re.match(r'^[A-Za-z0-9_-]{1,40}$', name):
        raise EnvError('project name: letters, digits, - and _ only')
    start_expert(home)
    end = time.time() + 120
    while time.time() < end and not find('Neues Projekt'):
        if not first_run_dialog() and find('^HS Experte'):
            click(38, 64)                              # toolbar "Neu"
        time.sleep(2)
    w = wait_for('Neues Projekt', 30)
    x, y = w['x'], w['y']
    if template == 'muster':
        click(x + 28, y + 58); time.sleep(0.5)        # "Mustervorlage"
        click(x + 469, y + 82); time.sleep(1)         # open list
        click(x + 178, y + 172); time.sleep(0.5)      # muster-20110715-av-de
    click(x + 294, y + 211); type_text(name); time.sleep(0.5)
    click(x + 375, y + 269)                            # Ok
    messages = []
    end = time.time() + 180
    while time.time() < end:
        if find('^HS Experte.*' + re.escape(name)) and not message_boxes():
            break
        dismiss(messages)
        time.sleep(1)
    path = PROJECTS_WIN.format(user=win_user(home)) + '\\%s\\%s.hs3' % (name, name)
    print('created', path, 'messages:', messages)
    return path


def quad_status(home, hs3_win, since):
    """QuadConfig's verdict on the last conversion (quadconfig/transfer/transfer.log); Expert stops silently on errors."""
    folder = win_to_unix(home, hs3_win[:-4])
    log = folder / 'quadconfig' / 'transfer' / 'transfer.log'
    if not log.exists() or log.stat().st_mtime < since:
        return ''
    text = log.read_text('latin-1')
    state = re.search(r'<state>(\d+)</state>', text)
    keys = collections.Counter(re.findall(r'key="([^"]+)"', text))
    detail = os.path.join(str(home / 'prefix/drive_c/users'), win_user(home), 'AppData/Roaming/Gira', FOLDER, 'transfer_log_error.txt')
    return ('\nQuadConfig conversion state %s (0 = ok), messages by key: %s\nDetails: %s'
            % (state.group(1) if state else '?', dict(keys), detail))


CHECK_SRC = pathlib.Path(__file__).with_name('expert_check.cs')
CSC = r'C:\windows\Microsoft.NET\Framework\v4.0.30319\csc.exe'      # ships with wine-mono


def check_tool(home):
    """Build tools/expert_check.exe (reads Expert's check result window) with wine-mono's C# compiler."""
    exe = home / 'tools' / 'expert_check.exe'
    if not exe.exists() or exe.stat().st_mtime < CHECK_SRC.stat().st_mtime:
        exe.parent.mkdir(exist_ok=True)
        wine(home, CSC, '/nologo', '/out:' + unix_to_win(home, exe), unix_to_win(home, CHECK_SRC))
        if not exe.exists():
            raise EnvError('could not build %s' % exe.name)
    return exe


def transfer_tabs(home):
    """Tabs of the open "Projekt übertragen" dialog: [{'index', 'selected', 'text', 'x', 'y', 'w', 'h'}]."""
    r = subprocess.run(['wine', str(check_tool(home)), 'tabs'], env=wine_env(home), capture_output=True)
    tabs = []
    for line in r.stdout.decode('utf-8', 'replace').splitlines():
        part = line.rstrip('\r').split('\t')
        if part[0] == 'TAB' and len(part) == 8:
            tabs.append({'index': int(part[1]), 'selected': part[2] == '1', 'text': part[3],
                         'x': int(part[4]), 'y': int(part[5]), 'w': int(part[6]), 'h': int(part[7])})
    return tabs


def select_file_tab(home, dialog):
    """Select the "In Datei speichern" (save to file) tab and confirm it is selected.

    The dialog's tabs depend on the project (a project with users also offers "Über Netzwerk", which would
    address a real HomeServer), so the tab is found by its text, and nothing is started unless the file tab
    is confirmed selected."""
    right = dialog['x'] + dialog['w']
    for _ in range(4):
        tabs = transfer_tabs(home)
        target = [t for t in tabs if t['text'].replace('&', '').startswith('In Datei')]
        if not target:
            raise EnvError('transfer dialog has no "In Datei speichern" tab (tabs: %r)' % [t['text'] for t in tabs])
        t = target[0]
        if t['selected']:
            return
        x = min(t['x'] + 12, right - 60)                # the tab strip may be scrolled: click its visible part
        if t['x'] + 4 >= right - 50:
            click(dialog['x'] + 292, dialog['y'] + 16)    # strip arrow ">" scrolls the tabs into view
            time.sleep(1)
            continue
        click(x, t['y'] + t['h'] // 2)
        time.sleep(1.5)
    raise EnvError('could not select the "In Datei speichern" tab; nothing was started')


def check_errors(home):
    """(error count or None, [(message, detail), ...]) from the open Expert window ("Meldungen" tab, status bar)."""
    r = subprocess.run(['wine', str(check_tool(home))], env=wine_env(home), capture_output=True)
    count, rows = None, []
    for line in r.stdout.decode('utf-8', 'replace').splitlines():
        part = line.rstrip('\r').split('\t')
        if part[0] == 'STATUS':
            text = part[1] if len(part) > 1 else ''
            m = re.search(r'Fehler: (\d+)', text)
            if m:
                count = int(m.group(1))
            elif 'erfolgreich abgeschlossen' in text:   # "Prüfvorgang erfolgreich abgeschlossen": no errors
                count = 0
        elif part[0] == 'ROW' and len(part) >= 4 and part[2]:
            rows.append((part[2], part[3]))
    return count, rows


def run_check(home, timeout=300):
    """Press "Prüfen" and wait for the result; returns check_errors()."""
    click(72, 36); time.sleep(1.5)                     # menu "HomeServer"
    click(88, 56)                                      # "Projekt prüfen" (the toolbar button may only focus)
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(3)
        count, rows = check_errors(home)
        if count is not None:
            return count, rows
    raise EnvError('project check did not finish')


def format_check(count, rows, limit=40):
    lines = ['Expert project check: %s error(s)' % count]
    for msg, detail in rows[:limit]:
        lines.append('  - %s  [%s]' % (msg, detail))
    if len(rows) > limit:
        lines.append('  ... %d more' % (len(rows) - limit))
    return '\n'.join(lines)


def open_project(home, hs3):
    hs3_win = hs3 if re.match(r'^[A-Za-z]:\\', hs3) else unix_to_win(home, hs3)
    start_expert(home, hs3_win)
    messages = []
    end = time.time() + 240
    while time.time() < end:
        first_run_dialog()
        if find('Neues Projekt'):
            raise EnvError('Expert did not open the project (new-project dialog shown)')
        main = find('^HS Experte')
        # The main window appears while the project is still being read (splash "Projekt einlesen");
        # it is maximised (at the top left) only once loading has finished.
        if main and main[0]['x'] <= 0 and not message_boxes():
            time.sleep(2)
            return hs3_win, messages
        if any(w['title'] == 'Warnung' for w in message_boxes()):
            # e.g. "design definition not found, remove the design from the project?": answering would change
            # the project, so stop and leave the decision to the user.
            shot_path = pathlib.Path(home) / 'load-warning.png'
            shot(shot_path)
            stop_expert(home)
            raise EnvError('Expert shows a warning while loading the project (screenshot: %s); nothing was '
                           'changed' % shot_path)
        dismiss(messages)
        time.sleep(1)
    raise EnvError('Expert did not finish loading the project')


def check_project(home, hs3):
    try:
        open_project(home, hs3)
        time.sleep(2)
        count, rows = run_check(home)
    finally:
        stop_expert(home)
    print(format_check(count, rows, limit=10000))
    return count, rows


def transfer_started(x, y, messages, out, timeout=30):
    """True once the transfer dialog's message list shows text (or the file exists). An empty file name makes
    "Starten" do nothing, which is otherwise only noticed when the export times out."""
    end = time.time() + timeout
    first = True
    while first or time.time() < end:
        first = False
        dismiss(messages)
        if out.exists():
            return True
        png = pathlib.Path('/tmp') / ('expert-msg-%d.png' % os.getpid())
        try:
            _x('import', '-window', 'root', '-crop', '240x175+%d+%d' % (x + 315, y + 158), str(png))
            from PIL import Image
            px = Image.open(png).convert('L').getdata()
            if sum(1 for v in px if v < 128) > 20:     # dark pixels: text in the white message list
                return True
        except Exception:
            return True                                # cannot tell: assume started, the 900 s wait still applies
        finally:
            png.unlink(missing_ok=True)
        time.sleep(2)
    return False


def wait_complete(out, timeout=600, settle=3):
    """Wait until the file size stops changing; then the archive must pass recon_checks.verify_hst."""
    end = time.time() + timeout
    size = -1
    while time.time() < end:
        now = out.stat().st_size
        if now == size and now > 0:
            break
        size = now
        time.sleep(settle)
    else:
        return ['size still changing after %d s' % timeout]
    return verify_hst(out.read_bytes())


def verify_hst(raw):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import recon_checks
    return recon_checks.verify_hst(raw)


def export_hst(home, hs3, hst):
    """Export with Expert's "In Datei speichern". Expert is stopped on every path, also after a failure. The written
    file counts only when it is a complete HST (recon_checks.verify_hst); otherwise it is renamed *.incomplete."""
    out = pathlib.Path(hst).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise EnvError('output exists: %s' % out)
    hst_win = unix_to_win(home, out)
    started = time.time()
    try:
        hs3_win, messages = open_project(home, hs3)
        time.sleep(2)
        for _ in range(6):
            click(338, 64)                                 # toolbar "Übertragen"
            try:
                w = wait_for('Projekt übertragen', 15)
                break
            except EnvError:
                dismiss(messages)
        else:
            detail = quad_status(home, hs3_win, started)
            try:
                count, rows = run_check(home, timeout=120)
                detail += '\n' + format_check(count, rows)
            except EnvError as exc:
                detail += '\n(project check result not readable: %s)' % exc
            raise EnvError('transfer dialog did not open; messages: %r%s' % (messages, detail))
        x, y = w['x'], w['y']
        select_file_tab(home, w)
        for attempt in range(3):
            time.sleep(2)                                  # the dialog ignores input right after it opens
            click(x + 187, y + 46)
            _x('xdotool', 'key', 'ctrl+a', 'BackSpace')    # a triple click does not select the whole path
            type_text(hst_win); time.sleep(0.5)
            if not [t for t in transfer_tabs(home) if t['selected'] and t['text'].replace('&', '').startswith('In Datei')]:
                raise EnvError('the "In Datei speichern" tab is no longer selected; nothing was started')
            click(x + 523, y + 365)                        # "Starten"
            if not transfer_started(x, y, messages, out):
                continue
            # A short-lived message box can look like a started transfer. If no file appears and the message
            # list is still empty after a minute, the start is tried again instead of waiting the full time.
            end = time.time() + 900
            while time.time() < end and not out.exists():
                dismiss(messages)
                time.sleep(2)
                if time.time() > end - 840 and not out.exists() and not transfer_started(x, y, messages, out, 0):
                    break
            if out.exists():
                break
        else:
            raise EnvError('the transfer did not start or wrote no HST (file name not accepted); messages: %r'
                           % messages)
        problems = wait_complete(out)
    finally:
        stop_expert(home)
    if problems:
        bad = out.with_name(out.name + '.incomplete')
        out.replace(bad)
        raise EnvError('the written HST is not complete (%s); kept as %s; messages: %r' % ('; '.join(problems), bad, messages))
    print('exported', out, '(structure verified) messages:', messages)
    return messages


def run_self_test():
    """Offline: no Wine, no display. The UI calls are replaced by stubs to test the failure handling."""
    import tempfile
    names = ('open_project', 'click', 'wait_for', 'select_file_tab', '_x', 'type_text', 'transfer_tabs',
             'transfer_started', 'dismiss', 'stop_expert', 'quad_status', 'run_check', 'wait_complete')
    saved = {n: globals()[n] for n in names}
    stops = []
    checks = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='expert_env_test_'))
    try:
        g = globals()
        g.update(open_project=lambda home, hs3: ('C:\\x.hs3', []), click=lambda *a, **k: None,
                 wait_for=lambda *a, **k: {'x': 0, 'y': 0}, select_file_tab=lambda *a: None, _x=lambda *a: '',
                 type_text=lambda *a: None, dismiss=lambda *a, **k: None,
                 transfer_tabs=lambda home: [{'selected': True, 'text': 'In Datei speichern'}],
                 stop_expert=lambda home: stops.append(1), quad_status=lambda *a: '', run_check=lambda *a, **k: (0, []))
        g['transfer_started'] = lambda *a, **k: False
        try:
            export_hst(tmp, tmp / 'a.hs3', tmp / 'a.hst')
        except EnvError:
            pass
        checks.append(('Expert stopped when the transfer does not start', stops == [1]))

        def writes(data):
            def started(x, y, messages, out, timeout=30):
                out.write_bytes(data)
                return True
            return started
        g['wait_complete'] = lambda out, timeout=600, settle=3: verify_hst(out.read_bytes())
        g['transfer_started'] = writes(b'PK\x03\x04 truncated')
        try:
            export_hst(tmp, tmp / 'a.hs3', tmp / 'b.hst')
            refused = False
        except EnvError:
            refused = True
        checks.append(('truncated HST refused, renamed .incomplete, Expert stopped',
                       refused and (tmp / 'b.hst.incomplete').exists() and not (tmp / 'b.hst').exists() and len(stops) == 2))
        g['open_project'] = lambda home, hs3: (_ for _ in ()).throw(KeyboardInterrupt())
        try:
            export_hst(tmp, tmp / 'a.hs3', tmp / 'c.hst')
        except KeyboardInterrupt:
            pass
        checks.append(('Expert stopped after an interruption', len(stops) == 3))
    finally:
        globals().update(saved)
        shutil.rmtree(tmp, ignore_errors=True)
    env = wine_env(pathlib.Path('/x'))
    checks.append(('Wine runs with a minimal environment', set(env) == {'HOME', 'PATH', 'DISPLAY', 'LANG', 'WINEPREFIX',
                                                                          'WINEARCH', 'WINEDEBUG'}))
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv) == ['--self-test']:
        return run_self_test()
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--home', type=pathlib.Path, default=DEFAULT_HOME, help='environment folder (default %(default)s)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('setup'); s.add_argument('--yes', action='store_true', help='confirm the download non-interactively')
    s.add_argument('--installer', help='an Expert installer (setup .exe or its ZIP) of another version, downloaded '
                                       'from Gira yourself; see versions.py for the version a project needs')
    n = sub.add_parser('new'); n.add_argument('name'); n.add_argument('--template', choices=('blank', 'muster'), default='blank')
    e = sub.add_parser('export'); e.add_argument('hs3'); e.add_argument('hst')
    c = sub.add_parser('check'); c.add_argument('hs3')
    p = sub.add_parser('shot'); p.add_argument('png')
    args = ap.parse_args(argv)
    args.home = args.home.expanduser().resolve()
    load_folder(args.home)
    try:
        if args.cmd == 'setup':
            setup(args.home, args.yes, args.installer)
        elif args.cmd == 'new':
            new_project(args.home, args.name, args.template)
        elif args.cmd == 'export':
            export_hst(args.home, args.hs3, args.hst)
        elif args.cmd == 'check':
            count, _ = check_project(args.home, args.hs3)
            return 0 if count == 0 else 2
        elif args.cmd == 'shot':
            shot(args.png)
    except EnvError as exc:
        print('ERROR:', exc, file=sys.stderr)
        return 1
    finally:
        if args.cmd in ('new', 'export', 'check'):
            stop_expert(args.home)          # no Expert process outlives a command, also after an error
    return 0


if __name__ == '__main__':
    sys.exit(main())
