#!/usr/bin/env python3
"""Unpack a Gira Expert installer, as downloaded from Gira, into a folder the tools can use. Python 3.8+.

  python3 expert_unpack.py INSTALLER [--dest FOLDER]

INSTALLER is the ZIP from the Gira website (gira_Experte_Setup_v4.4.0.zip, for example) or the setup .exe inside
it. The installer is never run: 7-Zip opens it like an archive. The result is one folder per Expert version,
<FOLDER>/<version> (4.4, for example), with experte.exe, Gira's logic modules (dat/logik.dat and the bundled
logic/*.hsl), the sample projects (hsv/<language>/*.hspt), the designs and the QuadClient files, as the installer
holds them. Choose that folder as the Expert folder in the recovery window or in step 03. The default FOLDER is
Data\\Expert next to the tools. A version that is already unpacked there is used as it is.

What it gives and what not: the files of Expert are readable without installing anything (dependency checks, the
sample project as the template, the logic modules of a later Expert version). Opening, checking and saving the
project in Expert still needs Expert itself, installed with Gira's installer.

Needs 7-Zip (free, 7-zip.org); Python cannot open the installer format itself. The unpacked files are Gira's: keep
them on your computer, do not share or publish them.

Exit codes: 0 unpacked (or already there; the last line names the folder), 1 not done (the message says why).
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'catalogue'))
sys.path.insert(0, str(HERE.parent / 'gui'))

PREFIX = 'HS+FS Experte '


class UnpackError(Exception):
    pass


def sevenzip():
    from expert_catalogue import sevenzip as find
    return find()


def default_dest():
    """Data/Expert in the tools' own folder, like everything else the tools make."""
    return HERE.parent / 'Data' / 'Expert'


def listing(seven, exe):
    """The paths inside the installer, as 7-Zip lists them."""
    cp = subprocess.run([seven, 'l', '-ba', '-slt', str(exe)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        timeout=300)
    if cp.returncode != 0:
        raise UnpackError('7-Zip cannot open %s: it is not an Expert installer, or the download is incomplete'
                          % exe.name)
    return [l[7:].replace('\\', '/') for l in cp.stdout.decode('utf-8', 'replace').splitlines()
            if l.startswith('Path = ')]


def expert_name(paths, installer):
    """'HS+FS Experte 4.4': the Expert folder the installer makes in Documents, else the version in the file name."""
    if not any(p.lower() == 'experte.exe' for p in paths):
        raise UnpackError('%s is not a Gira Expert installer (it holds no experte.exe)' % installer.name)
    names = {p.split('/')[2] for p in paths if p.startswith('$DOCUMENTS/Gira/' + PREFIX) and p.count('/') >= 2}
    if len(names) == 1:
        name = names.pop()
        # the folder to unpack into is named after it: only a version number, so it cannot lead out of the folder
        if not re.match(r'^%s\d+(\.\d+){1,3}$' % re.escape(PREFIX), name):
            raise UnpackError('%s names an unexpected Expert folder: %r' % (installer.name, name))
        return name
    m = re.search(r'v?(\d+\.\d+)', installer.stem)
    if m:
        return PREFIX + m.group(1)
    raise UnpackError('cannot tell the Expert version of %s' % installer.name)


def fix_names(root):
    """7-Zip writes the installer's Windows file names as raw bytes on Linux and macOS; make them UTF-8."""
    if os.name == 'nt':
        return
    for base, dirs, files in os.walk(os.fsencode(str(root)), topdown=False):
        for name in dirs + files:
            try:
                name.decode('utf-8')
            except UnicodeDecodeError:
                os.rename(os.path.join(base, name), os.path.join(base, name.decode('cp1252').encode('utf-8')))


def setup_exe(installer, tmp):
    """The setup .exe: the file itself, or the one inside Gira's ZIP (taken out into tmp)."""
    if not zipfile.is_zipfile(str(installer)):
        return installer
    with zipfile.ZipFile(str(installer)) as z:
        exes = [i for i in z.infolist() if i.filename.lower().endswith('.exe')
                and '/' not in i.filename.strip('/') and '\\' not in i.filename and '..' not in i.filename]
        if len(exes) != 1:
            raise UnpackError('%s should hold one setup .exe; it holds %d' % (installer.name, len(exes)))
        dest = Path(tmp) / 'setup.exe'
        with z.open(exes[0]) as src, dest.open('wb') as out:
            shutil.copyfileobj(src, out, 1024 * 1024)
        print('Taken out of the ZIP: %s' % exes[0].filename, flush=True)
        return dest


MARK = '.unpacked'          # written last: the folder is complete


def unpack(installer, dest, seven=None):
    """Unpack installer into dest/<version> (dest/4.4, for example); returns that folder. Never runs the installer.
    7-Zip writes straight into that folder and nothing is renamed afterwards: on Windows, a virus scanner that is
    still reading the new files makes renaming a folder fail. A folder without the mark of a finished run is
    completed by unpacking again (7-Zip overwrites)."""
    installer, dest = Path(installer), Path(dest)
    if not installer.is_file():
        raise UnpackError('installer not found: %s' % installer)
    seven = seven or sevenzip()
    if not seven:
        raise UnpackError('7-Zip is needed to open the Expert installer and was not found. Install 7-Zip (free, '
                          '7-zip.org) and try again, or install Expert with Gira\'s installer and choose its folder')
    dest.mkdir(parents=True, exist_ok=True)
    for old in dest.glob('.u*'):                        # left behind by an earlier version of this tool
        shutil.rmtree(str(old), ignore_errors=True)
    tmp = Path(tempfile.mkdtemp(dir=str(dest), prefix='.setup-'))
    try:
        exe = setup_exe(installer, tmp)
        name = expert_name(listing(seven, exe), installer)
        folder = dest / name[len(PREFIX):] if name.startswith(PREFIX) else dest / name
        if (folder / MARK).is_file() and (folder / 'experte.exe').is_file():
            print('Already unpacked: %s' % folder, flush=True)
            return folder
        print('Unpacking %s (%s) with 7-Zip; this takes about a minute. The installer is not run.'
              % (installer.name, name), flush=True)
        cp = subprocess.run([seven, 'x', '-y', '-bd', '-o' + str(folder), str(exe)], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=1200)
        if cp.returncode != 0:
            tail = cp.stdout.decode('utf-8', 'replace').strip().splitlines()[-3:]
            raise UnpackError('7-Zip could not unpack the installer: %s' % ' / '.join(tail))
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)
    fix_names(folder)
    if not (folder / 'experte.exe').is_file():
        raise UnpackError('the unpacked installer holds no experte.exe')
    shutil.rmtree(str(folder / '$PLUGINSDIR'), ignore_errors=True)    # the installer's own helpers
    (folder / MARK).write_text(name + '\n', 'utf-8')
    hsl = len(list((folder / '$DOCUMENTS' / 'Gira' / name / 'logic').glob('*.hsl')))
    samples = len(list(folder.glob('hsv/*/*.hspt')))
    print('Logic modules: %s; bundled logic files (.hsl): %d; sample projects: %d'
          % ('dat/logik.dat' if (folder / 'dat' / 'logik.dat').is_file() else 'none', hsl, samples), flush=True)
    return folder


def synthetic_installer(t, seven):
    """A stand-in for the setup .exe (a 7-Zip archive with Expert's layout and made-up files), for tests."""
    src = Path(t) / 'src'
    (src / '$DOCUMENTS/Gira/HS+FS Experte 9.9/logic').mkdir(parents=True)
    (src / '$DOCUMENTS/Gira/HS+FS Experte 9.9/quad/templates').mkdir(parents=True)
    (src / '$DOCUMENTS/Gira/HS+FS Experte 9.9/quad/templates/readme.txt').write_bytes(b'synthetic')
    (src / '$PLUGINSDIR').mkdir()
    (src / 'hsv/en').mkdir(parents=True)
    (src / 'dat').mkdir()
    (src / 'experte.exe').write_bytes(b'MZ synthetic')
    (src / 'dat/logik.dat').write_bytes(b'synthetic')
    (src / 'hsv/en/sample.hspt').write_bytes(b'PK')
    (src / '$DOCUMENTS/Gira/HS+FS Experte 9.9/logic/10001_Synthetic.hsl').write_bytes(b'5000|"Synthetic"')
    (src / '$PLUGINSDIR/helper.dll').write_bytes(b'x')
    exe = Path(t) / 'Synthetic Experte Setup v9.9.0.exe'
    subprocess.run([seven, 'a', '-t7z', str(Path(t) / 'a.7z'), '.'], cwd=str(src), stdout=subprocess.DEVNULL,
                   check=True)
    (Path(t) / 'a.7z').rename(exe)
    return exe


def run_self_test():
    checks = []
    try:
        expert_name(['experte.exe', '$DOCUMENTS/Gira/%s../x' % PREFIX], Path('setup.exe'))
        odd = False
    except UnpackError:
        odd = True
    checks.append(('an installer whose Expert folder is not named after a version number is refused (the unpack '
                   'folder is named after it)', odd and expert_name(['experte.exe', '$DOCUMENTS/Gira/%s4.13/x'
                                                                     % PREFIX], Path('s.exe')) == PREFIX + '4.13'))
    seven = sevenzip()
    if not seven:
        print('%s %s' % ('ok  ' if checks[0][1] else 'FAIL', checks[0][0]))
        print('Ran 1 check; the unpack checks were skipped: 7-Zip not found')
        return 0 if checks[0][1] else 1
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        exe = synthetic_installer(t, seven)
        src = t / 'src'
        zpath = t / 'synthetic_experte_setup_v9.9.0.zip'
        with zipfile.ZipFile(str(zpath), 'w') as z:
            z.write(str(exe), exe.name)
        dest = t / 'out'
        folder = unpack(zpath, dest, seven)
        logic = folder / '$DOCUMENTS/Gira/HS+FS Experte 9.9/logic/10001_Synthetic.hsl'
        checks.append(('the ZIP from the website: its setup .exe is opened, not run, and unpacked into '
                       'a short folder named after the version', folder == dest / '9.9'
                       and (folder / 'experte.exe').is_file() and logic.is_file()
                       and (folder / 'hsv/en/sample.hspt').is_file()))
        checks.append(('the installer\'s own helpers are left out and no temporary folder stays behind',
                       not (folder / '$PLUGINSDIR').exists() and sorted(p.name for p in dest.iterdir()) ==
                       ['9.9']))
        import logic_library
        checks.append(('step 03 finds the bundled logic modules in the unpacked folder',
                       '10001' in logic_library.build(folder) or logic_library.documents_dirs(folder) ==
                       [folder / '$DOCUMENTS/Gira/HS+FS Experte 9.9']))
        (folder / MARK).unlink()                          # as if the run had been interrupted
        (folder / 'dat/logik.dat').unlink()
        again = unpack(exe, dest, seven)
        checks.append(('an interrupted unpack (no mark of a finished run) is completed by unpacking again',
                       (folder / 'dat/logik.dat').is_file() and (folder / MARK).is_file()))
        import dependencies
        checks.append(('the QuadClient check finds the templates, plug-ins, symbols and designs in the unpacked folder',
                       dependencies.quad_root(folder) == (folder / '$DOCUMENTS/Gira/HS+FS Experte 9.9/quad').resolve()))
        again = unpack(exe, dest, seven)
        checks.append(('the setup .exe itself also works; a version already unpacked is used as it is',
                       again == folder))
        bad = t / 'other.zip'
        with zipfile.ZipFile(str(bad), 'w') as z:
            z.writestr('readme.txt', 'x')
        try:
            unpack(bad, dest, seven)
            refused = False
        except UnpackError as e:
            refused = 'one setup .exe' in str(e)
        notexp = t / 'notexpert.exe'
        subprocess.run([seven, 'a', '-t7z', str(t / 'b.7z'), 'hsv'], cwd=str(src), stdout=subprocess.DEVNULL,
                       check=True)
        (t / 'b.7z').rename(notexp)
        try:
            unpack(notexp, dest, seven)
            refused2 = False
        except UnpackError as e:
            refused2 = 'not a Gira Expert installer' in str(e)
        checks.append(('a ZIP without a setup .exe, or an archive without experte.exe, is refused and nothing is '
                       'unpacked', refused and refused2 and sorted(p.name for p in dest.iterdir()) ==
                       ['9.9']))
        try:
            unpack(exe, t / 'none', seven='/nonexistent/7z')
            nf = False
        except (UnpackError, OSError):
            nf = True
        checks.append(('without a working 7-Zip it stops with a message', nf))
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(checks), len(failed)))
    if not failed:
        print('OK')
    return 1 if failed else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('installer', nargs='?', help='the Expert ZIP from the Gira website, or the setup .exe in it')
    ap.add_argument('--dest', help='where to put the Expert folder (default Data\\Expert next to the tools)')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return run_self_test()
    if not a.installer:
        ap.error('give the installer')
    try:
        folder = unpack(Path(a.installer), Path(a.dest) if a.dest else default_dest())
    except (UnpackError, OSError, zipfile.BadZipFile, subprocess.TimeoutExpired) as e:
        print('ERROR: %s' % e)
        return 1
    print('Expert folder: %s' % folder)
    return 0


if __name__ == '__main__':
    sys.exit(main())
