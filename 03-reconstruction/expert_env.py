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
import ntpath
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


_HOME = [None]

# One Expert operation (open + check, or open + export, or new project) takes about 20 s. Anything longer means a
# window waits for input that the automation does not recognise: the operation stops with a diagnosis instead of
# waiting. GIRA_EXPERT_STEP_LIMIT overrides it (seconds).
STEP_LIMIT = int(os.environ.get('GIRA_EXPERT_STEP_LIMIT', '120'))
UI_LIMIT = 20                     # one expert_check.exe command; each window message in it is limited to 3 s
_DEADLINE = [None]


class Stuck(Exception):
    pass


class operation:
    """Context for one Expert operation: every wait inside it ends at the shared deadline."""

    def __init__(self, what, limit=None):
        self.what, self.limit = what, limit

    def __enter__(self):
        self.outer = _DEADLINE[0]
        self.started = time.time()
        self.limit = self.limit or STEP_LIMIT          # read when entered, so tests and callers can change it
        _DEADLINE[0] = self.started + self.limit if self.outer is None else min(self.outer, self.started + self.limit)
        return self

    def __exit__(self, *exc):
        _DEADLINE[0] = self.outer
        trace('%s took %.1f s' % (self.what, time.time() - self.started))
        return False


def until(seconds):
    """End time of a wait: its own timeout, but never past the operation's deadline."""
    end = time.time() + seconds
    return min(end, _DEADLINE[0]) if _DEADLINE[0] is not None else end


def overdue():
    return _DEADLINE[0] is not None and time.time() >= _DEADLINE[0]


def stuck(home, what):
    """The operation ran out of time: describe what is on the screen (windows, message boxes) and stop."""
    detail = []
    try:
        if home is not None:
            detail += [l.replace('\t', ' | ') for l in ui(home, 'windows')[1] if l.strip()][:15]
            detail += [l.replace('\t', ' | ') for l in ui(home, 'boxes')[1] if l.startswith('BOX')][:5]
            path = pathlib.Path(home) / ('stuck-%s.png' % time.strftime('%Y%m%d-%H%M%S'))
            shot(path)
            detail.append('screenshot: %s' % path)
    except Exception as exc:                          # the diagnosis must not hide the timeout
        detail.append('(diagnosis incomplete: %s)' % exc)
    return EnvError('%s: Expert operation exceeded %d s (it normally takes about 20 s); a window probably waits '
                    'for input the automation does not know.\n  %s' % (what, STEP_LIMIT, '\n  '.join(detail)))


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
    # The installer holds one experte.dat per language; 7z keeps whichever comes last (Italian in 4.13). The
    # automation matches the German captions, so the language is set to German.
    for dat in (prefix / 'drive_c/users').glob('*/AppData/Roaming/Gira/%s/experte.dat' % FOLDER):
        dat.write_text('language=de')
    if not (prefix / 'drive_c/windows/mono').exists():
        print('installing wine-mono (for QuadConfig)')
        wine(home, 'msiexec', '/i', str(dl / 'wine-mono-8.1.0-x86.msi'), '/qn')
    mono_fix(home)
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


def trace(*what):
    """Step log for diagnosing GUI automation: set GIRA_EXPERT_TRACE to a file name."""
    path = os.environ.get('GIRA_EXPERT_TRACE')
    if path:
        with open(path, 'a') as f:
            f.write('%s %s\n' % (time.strftime('%H:%M:%S'), ' '.join(str(w) for w in what)))


def wait_for(pattern, timeout=60):
    end = until(timeout)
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
            and not w['title'].startswith('Projekt übertragen') and w['title'] != 'FProgress']   # 4.13: hidden progress form


ADDON_HELP = ('QuadConfig shows its "Addon Import" dialog: an add-on package of the project (qc_hsm, qc_hst, qc_hsp) '
              'was not accepted. Expert 4.4 ships 0-0.hsm with an unescaped "&" in its version.xml; prg_to_hs3.py '
              'repairs the copies in projects it generates (quad_project.repair_packages). Nothing was transferred.')


def addon_dialog():
    return [w for w in windows() if re.search(r'(?i)addon', w['title'])]


BOX_BUTTONS = {
    # "Your settings make the HomeServer connect to the internet permanently": a notice about the project's own
    # internet setting; "Übertragen" continues the transfer to the file. This box only appears after "Starten",
    # which export_hst presses only with the file page confirmed shown.
    'Achtung': ('Übertragen',),
    # "Save the project before transferring?"
    'Bestätigung': ('Ja',),
    # first start of this environment's Expert: accept the default folders (as first_run_dialog does)
    'HS/FS Experte einrichten': ('Ok',),
}


def dismiss(messages, limit=1, home=None):
    """Answer message boxes with a button chosen by caption (BOX_BUTTONS, else OK / Ja / Schließen), recording
    their title and text. Without home (older callers) the boxes are found by window size and the bottom centre
    is clicked."""
    if addon_dialog():
        raise EnvError(ADDON_HELP)
    home = home or _HOME[0]
    if home is None:
        for w in message_boxes()[:limit]:
            messages.append(w['title'])
            click(w['x'] + w['w'] // 2, w['y'] + w['h'] - 28)
            time.sleep(1.5)
        return
    rc, lines = ui(home, 'boxes')
    for line in [l for l in lines if l.startswith('BOX\t')][:limit]:
        _, cls, title, text, buttons = (line.split('\t') + ['', '', '', ''])[:5]
        messages.append(title if not text else '%s: %s' % (title, text))
        for caption in BOX_BUTTONS.get(title, ('OK', 'Ja', 'Schließen')):
            if caption in buttons.split(',') and ui(home, 'boxpress', title, caption)[0] == 0:
                break
        else:
            raise EnvError('message box %r (%s) has no known button: %s' % (title, text, buttons))
        time.sleep(1.5)


def stop_expert(home):
    """End every Wine process of this environment's prefix only (other prefixes keep running)."""
    subprocess.run(['wineserver', '-k'], env=wine_env(home), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)


def start_expert(home, *args):
    stop_expert(home)
    _HOME[0] = home                                    # message boxes are answered through this environment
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
    with operation('new project'):
        return _new_project(home, name, template)


def _new_project(home, name, template):
    start_expert(home)
    end = until(120)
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
    end = until(180)
    while time.time() < end:
        if find('^HS Experte.*' + re.escape(name)) and not message_boxes():
            break
        dismiss(messages)
        time.sleep(1)
    else:
        raise stuck(home, 'the new project did not open')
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


MONO_FIX_SRC = pathlib.Path(__file__).with_name('mono_fix.cs')
MONO_LIB = pathlib.Path('drive_c/windows/mono/mono-2.0/lib/mono')
CECIL = r'C:\windows\mono\mono-2.0\lib\mono\gac\Mono.Cecil\0.11.1.0__0738eb9f132ed756\Mono.Cecil.dll'
MONO_FIX_TARGETS = (     # (fix, assembly of wine-mono 8.1)
    ('rsa', '4.5/mscorlib.dll'),
    ('winforms', 'gac/System.Windows.Forms/4.0.0.0__b77a5c561934e089/System.Windows.Forms.dll'),
    ('winforms', '4.5/System.Windows.Forms.dll'),
)


def mono_fix(home):
    """Fix two gaps of wine-mono that stop Expert 4.13's QuadConfig under Wine (mono_fix.cs): an RSA signature check
    by algorithm name, and the missing Windows Forms text resource. Each assembly is fixed once; its original is kept
    as *.orig. Returns the assemblies fixed now. Does nothing without wine-mono, or for Expert 4.4."""
    lib = home / 'prefix' / MONO_LIB
    if not lib.is_dir() or FOLDER == 'HS+FS Experte 4.4':
        # Expert 4.4's QuadConfig converts without them, as validated; with them its window runs on and asks to
        # import symbol packages the project has and the installation lacks, as on Windows
        return []
    tools = home / 'tools'
    tools.mkdir(exist_ok=True)
    marker = tools / 'mono_fix.done'
    targets = [(fix, lib / rel) for fix, rel in MONO_FIX_TARGETS if (lib / rel).exists()]
    state = '\n'.join('%s %s' % (sha256_file(t), t.name) for _, t in targets)
    if marker.exists() and marker.read_text() == state:
        return []
    exe = tools / 'mono_fix.exe'
    if not exe.exists() or exe.stat().st_mtime < MONO_FIX_SRC.stat().st_mtime:
        wine(home, CSC, '/nologo', '/r:' + CECIL, '/out:' + unix_to_win(home, exe), unix_to_win(home, MONO_FIX_SRC))
        if not exe.exists():
            raise EnvError('could not build %s' % exe.name)
    fixed = []
    for fix, target in targets:
        out = tools / ('%s.%s.fixed' % (target.name, fix))
        if out.exists():
            out.unlink()
        r = subprocess.run(['wine', str(exe), fix, unix_to_win(home, target), unix_to_win(home, out)],
                           env=wine_env(home), capture_output=True, timeout=300)
        if r.returncode == 2:
            continue
        if r.returncode != 0 or not out.exists():
            raise EnvError('wine-mono fix %s of %s failed: %s' % (fix, target.name,
                                                                   r.stderr.decode('utf-8', 'replace')[-300:]))
        orig = target.with_name(target.name + '.orig')
        if not orig.exists():
            shutil.copy2(target, orig)
        shutil.copyfile(out, target)
        out.unlink()
        fixed.append(str(target.relative_to(lib)).replace('\\', '/'))
    marker.write_text('\n'.join('%s %s' % (sha256_file(t), t.name) for _, t in targets))
    if fixed:
        print('wine-mono fixed for QuadConfig: %s' % ', '.join(fixed))
    return fixed


def ui(home, *args):
    """Run a window-message command of expert_check.exe: (exit code, output lines). Controls are found by class
    and caption and driven with window messages, so a moved or covered window does not change what is done."""
    try:
        r = subprocess.run(['wine', str(check_tool(home))] + [str(a) for a in args], env=wine_env(home),
                           capture_output=True, timeout=UI_LIMIT)
    except subprocess.TimeoutExpired:
        trace('ui', *args, '-> no answer within %d s' % UI_LIMIT)
        return 124, ['no answer within %d s' % UI_LIMIT]
    lines = [l.rstrip('\r') for l in r.stdout.decode('utf-8', 'replace').splitlines() if l.strip()]
    trace('ui', *args, '->', r.returncode, lines[:3])
    return r.returncode, lines


def box_shown(home):
    return any(l.startswith('BOX\t') for l in ui(home, 'boxes')[1])


def tool_output(home, *args):
    """stdout of an expert_check.exe command; empty when it does not answer within UI_LIMIT."""
    try:
        r = subprocess.run(['wine', str(check_tool(home))] + list(args), env=wine_env(home), capture_output=True,
                           timeout=UI_LIMIT)
    except subprocess.TimeoutExpired:
        trace('tool', *args, '-> no answer within %d s' % UI_LIMIT)
        return ''
    return r.stdout.decode('utf-8', 'replace')


def dialog_messages(home):
    """Lines of the transfer dialog's "Meldungen" list, or None without a dialog."""
    rc, lines = ui(home, 'messages')
    if rc:
        return None
    return [l.split('\t', 1)[1] for l in lines if l.startswith('MSG\t')]


# The page of the transfer dialog that saves to a file. Expert 4.4: the tab "In Datei speichern". Expert 4.13: the tab
# "Über USB-Speicher" with its radio button "Als Datei:" checked. The tab "Über Netzwerk" is never used.
def file_page():
    if FOLDER == 'HS+FS Experte 4.4':
        return 'In Datei', None
    return 'Über USB', 'Als Datei:'


def file_tab_shown(home):
    tab, radio = file_page()
    rc, lines = ui(home, 'controls')
    rows = [l.split('\t') for l in lines if l.startswith('CTL\t')]
    shown = any(r[1] == 'TTabSheet' and r[3] == '1' and r[2].startswith(tab) for r in rows)
    if radio is None or not shown:
        return shown
    return any(r[1] == 'TRadioButton' and r[2].replace('&', '') == radio and r[3] == '1' and r[-1] == '1' for r in rows)


def transfer_tabs(home):
    """Tabs of the open "Projekt übertragen" dialog: [{'index', 'selected', 'text', 'x', 'y', 'w', 'h'}]."""
    tabs = []
    for line in tool_output(home, 'tabs').splitlines():
        part = line.rstrip('\r').split('\t')
        if part[0] == 'TAB' and len(part) == 8:
            tabs.append({'index': int(part[1]), 'selected': part[2] == '1', 'text': part[3],
                         'x': int(part[4]), 'y': int(part[5]), 'w': int(part[6]), 'h': int(part[7])})
    return tabs


def select_file_tab(home, dialog=None):
    """Select the "In Datei speichern" (save to file) tab and confirm that its page is the one shown.

    The dialog's tabs depend on the project (a project with users also offers "Über Netzwerk", which would
    address a real HomeServer), so the tab is found by its text, and nothing is started unless the file page is
    confirmed shown."""
    tab, radio = file_page()
    for _ in range(3):
        rc, lines = ui(home, 'selecttab', tab)
        if rc == 0 and radio:
            time.sleep(0.5)
            rc, lines = ui(home, 'press', radio)
            time.sleep(0.5)
        if rc == 0 and file_tab_shown(home):
            return
        time.sleep(1)
    raise EnvError('could not select the save-to-file page (%s); nothing was started' % lines)


def check_errors(home):
    """(error count or None, [(message, detail), ...]) from the open Expert window ("Meldungen" tab, status bar)."""
    count, rows, errors_by_icon = None, [], None
    for line in tool_output(home).splitlines():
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
            if part[-1] == 'IMG0':      # Expert 4.13 shows no count: rows with the error icon are the errors
                errors_by_icon = (errors_by_icon or 0) + 1
            elif part[-1].startswith('IMG') and errors_by_icon is None:
                errors_by_icon = 0
    if count is None and errors_by_icon is not None:
        return None, rows, errors_by_icon
    return count, rows


QUADCONFIG_NOTICE = 'changelog'      # "Bitte die Hinweise zur Version im changelog beachten." (OK only)
QUADCONFIG_ADMIN = 'Benutzer Admin anlegen'


def quadconfig_boxes(home):
    """Answer the notice QuadConfig 4.13 shows once when it upgrades a QuadClient configuration of an older version
    (OK only). Its question to add a user QCAdmin (configurations without a version; step 06 marks them so that it is
    not asked) is never answered: that would add a user."""
    rc, lines = ui(home, 'boxes')
    for line in lines:
        if not line.startswith('BOX\t'):
            continue
        _, cls, title, text, buttons = (line.split('\t') + ['', '', '', ''])[:5]
        if title.startswith('QuadConfig') and QUADCONFIG_NOTICE in text and 'OK' in buttons.split(','):
            trace('quadconfig notice answered with OK')
            ui(home, 'boxpress', title, 'OK')
        elif QUADCONFIG_ADMIN in title or QUADCONFIG_ADMIN in text:
            raise EnvError('QuadConfig asks to add a user QCAdmin: the QuadClient configuration has no version. '
                           'Convert the project with step 06, which carries the QuadClient users over')


def run_check(home, timeout=300):
    """Press "Prüfen" and wait for the result; returns check_errors()."""
    rc, lines = ui(home, 'toolbar', 'Prüfen')          # mouse messages to the toolbar window, not a screen click
    if rc:
        raise EnvError('toolbar button "Prüfen" not available: %s' % lines)
    end = until(timeout)
    last, stable = None, 0
    while time.time() < end:
        time.sleep(1)
        if FOLDER != 'HS+FS Experte 4.4':
            quadconfig_boxes(home)
        got = check_errors(home)
        if got[0] is not None:
            return got[0], got[1]
        if FOLDER != 'HS+FS Experte 4.4' and not got[1]:
            # Expert 4.13 reports a clean project in a box "Keine Fehler gefunden." (OK only) and lists nothing
            rc, lines = ui(home, 'boxes')
            if any(l.startswith('BOX\tTMessageForm\t') and l.rstrip().endswith('\tOK') and l.count('\t') <= 4
                   for l in lines):
                ui(home, 'boxpress', FOLDER.replace('HS+FS ', ''), 'OK')
                return 0, []
        if len(got) == 3:
            # Expert 4.13 writes no result to the status bar: the check is done once the list stops changing
            stable = stable + 1 if got[1] == last else 0
            last = got[1]
            if stable >= 4:
                return got[2], got[1]
    raise stuck(home, 'project check did not finish') if overdue() else EnvError('project check did not finish')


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
    end = until(240)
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
        # Expert 4.13 does not maximise its window; it names the project file in the title once it is loaded.
        if main and FOLDER != 'HS+FS Experte 4.4' and ntpath.basename(hs3_win).lower() in main[0]['title'].lower() \
                and not message_boxes():
            time.sleep(3)
            if not message_boxes():
                return hs3_win, messages
        if any(w['title'] == 'Warnung' for w in message_boxes()):
            # e.g. "design definition not found, remove the design from the project?": answering would change
            # the project, so stop and leave the decision to the user.
            shot_path = pathlib.Path(home) / 'load-warning.png'
            shot(shot_path)
            stop_expert(home)
            raise EnvError('Expert shows a warning while loading the project (screenshot: %s); nothing was '
                           'changed' % shot_path)
        boxes = [l for l in ui(home, 'boxes')[1] if l.startswith('BOX\t')] if message_boxes() else []
        if any('Fehler beim Öffnen des Projekts' in l for l in boxes):
            # Expert 4.13 could not read part of the project (its error.log names each part); answering the box
            # only brings the next one, so stop at once
            stop_expert(home)
            raise EnvError('Expert reports "Fehler beim Öffnen des Projekts aufgetreten." (details in error.log '
                           'under AppData/Roaming/Gira of the Wine prefix); nothing was changed')
        dismiss(messages)
        time.sleep(1)
    raise stuck(home, 'Expert did not finish loading the project')


def check_project(home, hs3):
    mono_fix(home)
    try:
        with operation('check'):
            open_project(home, hs3)
            time.sleep(1)
            count, rows = run_check(home)
    finally:
        stop_expert(home)
    print(format_check(count, rows, limit=10000))
    return count, rows


def wait_complete(out, timeout=600, settle=3):
    """Wait until the file size stops changing; then the archive must pass recon_checks.verify_hst."""
    end = until(timeout)
    size = -1
    while time.time() < end:
        now = out.stat().st_size
        if now == size and now > 0:
            break
        size = now
        time.sleep(settle)
    else:
        return ['size still changing when the time limit was reached']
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
    mono_fix(home)
    if out.exists():
        raise EnvError('output exists: %s' % out)
    hst_win = unix_to_win(home, out)
    started = time.time()
    try:
        with operation('export'):
            problems, messages = _export(home, hs3, out, hst_win, started)
    finally:
        stop_expert(home)
    if problems:
        bad = out.with_name(out.name + '.incomplete')
        out.replace(bad)
        raise EnvError('the written HST is not complete (%s); kept as %s; messages: %r' % ('; '.join(problems), bad, messages))
    print('exported', out, '(structure verified) messages:', messages)
    return messages


def _export(home, hs3, out, hst_win, started):
    if True:
        trace('open', hs3)
        hs3_win, messages = open_project(home, hs3)
        trace('opened', messages)
        time.sleep(1)
        # "Übertragen" may first ask to save the project (answered by dismiss); while Expert saves, the toolbar
        # is briefly unavailable. Only presses that open nothing count as attempts.
        opened, attempts = False, 0
        while attempts < 3 and not overdue():
            if ui(home, 'toolbar', 'Übertragen')[0] != 0:
                dismiss(messages, home=home)
                time.sleep(0.5)
                continue
            end = until(30)                            # Expert 4.13 needs about 20 s before the dialog shows
            while time.time() < end and dialog_messages(home) is None and not box_shown(home):
                time.sleep(0.5)
            if dialog_messages(home) is not None:
                opened = True
                break
            if box_shown(home):
                dismiss(messages, home=home)
                continue
            attempts += 1
        if not opened:
            if overdue():
                raise stuck(home, 'the transfer dialog did not open; ' + quad_status(home, hs3_win, started).strip())
            detail = quad_status(home, hs3_win, started)
            try:
                count, rows = run_check(home, timeout=30)
                detail += '\n' + format_check(count, rows)
            except EnvError as exc:
                detail += '\n(project check result not readable: %s)' % exc
            raise EnvError('transfer dialog did not open; messages: %r%s' % (messages, detail))
        select_file_tab(home)
        rc, lines = ui(home, 'setfile', hst_win)
        if rc:
            raise EnvError('file name not set in the transfer dialog (%s); nothing was started' % lines)
        if not file_tab_shown(home):
            raise EnvError('the save-to-file page is no longer shown; nothing was started')
        if ui(home, 'press', 'Starten')[0]:
            raise EnvError('"Starten" could not be pressed; nothing was started')
        # The dialog's message list says when the file is saved ("Datei erfolgreich gespeichert").
        end = until(900)
        done = False
        while time.time() < end and not done:
            dismiss(messages, home=home)
            log = dialog_messages(home) or []
            # 4.4: "Datei erfolgreich gespeichert"; 4.13 (save-to-file page): "Daten erfolgreich übertragen"
            done = any('erfolgreich gespeichert' in l or 'erfolgreich übertragen' in l for l in log) and out.exists()
            if not done and any('Fehler' in l or 'abgebrochen' in l for l in log):
                raise EnvError('the transfer reports: %s' % ' / '.join(log[-5:]))
            if not done:
                time.sleep(1)
        if not done and overdue():
            raise stuck(home, 'the export did not finish; dialog: %r' % (dialog_messages(home),))
        if not out.exists():
            raise EnvError('no HST written; messages: %r; dialog: %r' % (messages, dialog_messages(home)))
        trace('file appeared')
        problems = wait_complete(out, settle=1)
        trace('complete', problems)
        return problems, messages


def run_self_test():
    """Offline: no Wine, no display. The UI calls are replaced by stubs to test the failure handling."""
    import tempfile
    names = ('open_project', 'ui', 'dialog_messages', 'file_tab_shown', 'dismiss', 'stop_expert', 'quad_status',
             'run_check', 'wait_complete', 'select_file_tab')
    saved = {n: globals()[n] for n in names}
    saved_limit = STEP_LIMIT
    stops, calls = [], []
    checks = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='expert_env_test_'))

    def fake_ui(write=None, tab_ok=True, set_ok=True):
        def f(home, *args):
            calls.append(args)
            if args[0] == 'press' and args[1] == 'Starten' and write is not None:
                write()
            if args[0] == 'setfile':
                return (0 if set_ok else 1), []
            return 0, []
        return f
    try:
        g = globals()
        g.update(open_project=lambda home, hs3: ('C:\\x.hs3', []), dismiss=lambda *a, **k: None,
                 stop_expert=lambda home: stops.append(1), quad_status=lambda *a: '', run_check=lambda *a, **k: (0, []),
                 select_file_tab=lambda home, dialog=None: None, file_tab_shown=lambda home: True)
        g['ui'] = fake_ui(set_ok=False)
        g['dialog_messages'] = lambda home: []
        try:
            export_hst(tmp, tmp / 'a.hs3', tmp / 'a.hst')
            refused = False
        except EnvError:
            refused = True
        checks.append(('file name not confirmed: "Starten" not pressed, Expert stopped',
                       refused and stops == [1] and ('press', 'Starten') not in calls))
        g['file_tab_shown'] = lambda home: False
        g['ui'] = fake_ui()
        calls.clear()
        try:
            export_hst(tmp, tmp / 'a.hs3', tmp / 'a2.hst')
        except EnvError:
            pass
        checks.append(('file page not shown: nothing started', ('press', 'Starten') not in calls and len(stops) == 2))
        g['file_tab_shown'] = lambda home: True
        g['wait_complete'] = lambda out, timeout=600, settle=3: verify_hst(out.read_bytes())
        g['ui'] = fake_ui(write=lambda: (tmp / 'b.hst').write_bytes(b'PK\x03\x04 truncated'))
        g['dialog_messages'] = lambda home: ['Datei erfolgreich gespeichert.']
        try:
            export_hst(tmp, tmp / 'a.hs3', tmp / 'b.hst')
            refused = False
        except EnvError:
            refused = True
        checks.append(('truncated HST refused, renamed .incomplete, Expert stopped',
                       refused and (tmp / 'b.hst.incomplete').exists() and not (tmp / 'b.hst').exists() and len(stops) == 3))
        g['ui'] = fake_ui()
        g['dialog_messages'] = lambda home: ['Fehler beim Packen']
        try:
            export_hst(tmp, tmp / 'a.hs3', tmp / 'e.hst')
            refused = False
        except EnvError as exc:
            refused = 'Fehler beim Packen' in str(exc)
        checks.append(('an error in the dialog\'s message list ends the export at once', refused and len(stops) == 4))
        g['open_project'] = lambda home, hs3: (_ for _ in ()).throw(KeyboardInterrupt())
        try:
            export_hst(tmp, tmp / 'a.hs3', tmp / 'c.hst')
        except KeyboardInterrupt:
            pass
        checks.append(('Expert stopped after an interruption', len(stops) == 5))
        # a window that waits for input: the export stops at the operation limit, with a diagnosis
        g['open_project'] = lambda home, hs3: ('C:\\x.hs3', [])
        g['ui'] = fake_ui()
        g['dialog_messages'] = lambda home: ['Übertragung läuft']
        g['STEP_LIMIT'] = 3
        t0 = time.time()
        try:
            export_hst(tmp, tmp / 'a.hs3', tmp / 's.hst')
            msg = ''
        except EnvError as exc:
            msg = str(exc)
        took = time.time() - t0
        g['STEP_LIMIT'] = saved_limit
        checks.append(('a hanging export ends at the operation limit with a diagnosis, Expert stopped',
                       'exceeded 3 s' in msg and took < 8 and len(stops) == 6 and _DEADLINE[0] is None))
    finally:
        globals().update(saved)
        shutil.rmtree(tmp, ignore_errors=True)
    global FOLDER
    folder, saved_ui = FOLDER, globals()['ui']
    with tempfile.TemporaryDirectory() as t:
        home = pathlib.Path(t)
        checks.append(('wine-mono fix: nothing to do without wine-mono', mono_fix(home) == []))
        (home / 'prefix' / MONO_LIB / '4.5').mkdir(parents=True)
        (home / 'prefix' / MONO_LIB / '4.5' / 'mscorlib.dll').write_bytes(b'x')
        FOLDER = 'HS+FS Experte 4.4'
        checks.append(('wine-mono fix: left alone for Expert 4.4 (validated without it)',
                       mono_fix(home) == [] and not (home / 'tools').exists()))
    pressed = []
    try:
        FOLDER = 'HS+FS Experte 4.13'
        globals()['ui'] = lambda home, *a: (pressed.append(a), (0, [
            'BOX\t#32770\tQuadConfig 4.13.0 (.NET 4.5)\tBitte die Hinweise zur Version im changelog beachten.\tOK']))[1]
        quadconfig_boxes(None)
        notice = ('boxpress', 'QuadConfig 4.13.0 (.NET 4.5)', 'OK') in pressed
        globals()['ui'] = lambda home, *a: (0, ['BOX\t#32770\tBenutzer Admin anlegen\tSoll ein Benutzer Admin angelegt '
                                                'werden?\tYes,No'])
        try:
            quadconfig_boxes(None)
            admin = False
        except EnvError:
            admin = True
    finally:
        FOLDER, globals()['ui'] = folder, saved_ui
    checks.append(('QuadConfig\'s upgrade notice is answered with OK; its question to add a user QCAdmin never',
                   notice and admin))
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
