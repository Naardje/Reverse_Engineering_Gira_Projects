#!/usr/bin/env python3
"""The part of the Gira Recovery window that needs no screen: default folders, loading steps 01 and 05, the command
lines of steps 02, 03, 04, 05 (offline check) and 06, and what their exit codes mean. The window (recovery_gui.py) only shows fields and runs these commands.

  python3 gui_core.py --self-test
"""
import io
import os
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXTRACT = ROOT / '01-extraction' / 'hs_transfer_readonly.py'
DECODE = ROOT / '02-decoding' / 'prg_decode.py'
UPLOAD = ROOT / '05-transfer' / 'hs_transfer_upload.py'
RECONSTRUCT = ROOT / '03-reconstruction' / 'reconstruct.py'
AUDIT = ROOT / '04-validation' / 'hst_audit.py'
CONVERT = ROOT / '06-conversion' / 'hs3_to_hs4.py'
HST_LIMIT = 512 * 1024 * 1024


def load(script):
    """Steps 01 and 05 as modules: the window calls their extract() and upload_flow() in a thread, so the password
    goes from the masked field to the tool without a command line, environment variable or file."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(pathlib.Path(script).stem, str(script))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def password_bytes(text):
    """The password as the tools take it (ISO-8859-1), or None when it cannot be encoded."""
    try:
        return text.encode('latin-1')
    except UnicodeError:
        return None


def downloaded_prg(lines):
    """The PRG.DAT that step 01 reported as verified, or None."""
    for line in reversed(list(lines)):
        if line.startswith('Verified download: '):
            return line[len('Verified download: '):].strip()
    return None


def check_upload_command(hst, expert=None):
    """Step 05 without network: check the HST as the upload would (with Expert's signature salt when given)."""
    return python(UPLOAD, *(['--expert', expert] if expert else []), '--check', hst)


def python(script, *args):
    """The command line of one of the tools, run by the same Python as the window: isolated, unbuffered (the
    output shows while it runs), UTF-8."""
    return [sys.executable, '-I', '-B', '-u', '-X', 'utf8', str(script)] + [str(a) for a in args]


def expert_folder(version, env=None):
    """Program folder of an installed Expert ('4.4', '4.13'), or None."""
    env = os.environ if env is None else env
    for var in ('ProgramFiles(x86)', 'ProgramFiles'):
        if env.get(var):
            p = pathlib.Path(env[var]) / 'Gira' / ('HS+FS Experte ' + version)
            if (p / 'experte.exe').is_file():
                return p
    return None


def documents_folder(version, sub, env=None, home=None):
    """Expert's own folder in Documents ('Projekte'), or the shared 'quad' folder in Public Documents."""
    env = os.environ if env is None else env
    base = pathlib.Path(env['PUBLIC']) if sub == 'quad' and env.get('PUBLIC') else pathlib.Path(home or pathlib.Path.home())
    return base / 'Documents' / 'Gira' / ('HS+FS Experte ' + version) / sub


def firmware(path):
    """Firmware build named in an HST ('145' for Expert 4.4, '207' for 4.13), or None (PRG.DAT, unreadable)."""
    try:
        p = pathlib.Path(path)
        if not p.is_file() or p.stat().st_size > HST_LIMIT:
            return None
        with zipfile.ZipFile(str(p)) as z:
            names = {n.lower(): n for n in z.namelist()}
            if 'project/version.dat' in names:
                return z.read(names['project/version.dat']).decode('latin-1').strip() or None
            if 'info.dat' in names:
                for line in z.read(names['info.dat']).decode('latin-1').splitlines():
                    if line.startswith('FW='):
                        return line[3:].strip() or None
    except (OSError, zipfile.BadZipFile, KeyError, ValueError):
        return None
    return None


def across_versions(export, reference):
    """True when both files name a firmware and they differ: compare by source object ID (step 04 --migration)."""
    a, b = firmware(export), firmware(reference)
    return bool(a and b and a != b)


def new_path(path):
    """path, or path with -2, -3, ... before the suffix when it exists: the tools never overwrite."""
    p = pathlib.Path(path)
    n = 2
    while p.exists():
        p = pathlib.Path(path).with_name('%s-%d%s' % (pathlib.Path(path).stem, n, pathlib.Path(path).suffix))
        n += 1
    return p


def work_folder(source):
    """Default work folder of a reconstruction: '<input>-reconstruction' next to the input."""
    s = pathlib.Path(source)
    return s.parent / (s.stem + '-reconstruction')


def decode_json(prg):
    """Default JSON file of a decoded PRG.DAT: '<name>-projection.json' next to it, under a new name."""
    p = pathlib.Path(prg)
    return new_path(p.with_name(p.stem + '-projection.json'))


def decode_command(prg, json_out):
    """Step 02: PRG.DAT to its JSON projection (read-only; the output must be a new file)."""
    return python(DECODE, prg, '-o', json_out)


def reconstruct_command(source, template, out, name, work, expert=None, supplied=None, blank=None, rebuild=True):
    """Step 03, up to the generated project (the Expert check and export are done in Expert afterwards)."""
    args = [source, '--base', template, '--out', out, '--name', name, '--work', work,
            '--deps-policy', 'rebuild' if rebuild else 'stop']
    if expert:
        args += ['--expert', expert]
    if supplied:
        args += ['--deps', supplied]
    if blank:
        args += ['--blank', blank]
    return python(RECONSTRUCT, *args)


def resume_command(work, hst, checked):
    """Step 03 after Check and Transfer in Expert: audit the saved HST."""
    return python(RECONSTRUCT, '--resume', '--work', work, '--hst', hst, *(['--checked'] if checked else []))


def convert_command(hs3, blank, out, quad=None, quad_import=False):
    """Step 06: .hs3 of Expert 4.4 to .hs4 of Expert 4.13. With quad, Expert 4.13's QuadClient folder is compared;
    with quad_import too, the project's missing templates and plug-ins are added there (never replaced)."""
    return python(CONVERT, hs3, '--blank', blank, '--out', out, *(['--quad', quad] if quad else []),
                  *(['--quad-import'] if quad and quad_import else []))


def compare_command(export, reference, report, migration):
    """Step 04: audit an export against a PRG.DAT or HST; across Expert versions by source object ID."""
    return python(AUDIT, '--strict', *(['--migration'] if migration else []), export, reference, '-o', report)


MEANING = {
    'extract': {0: ('ok', 'PRG.DAT downloaded and verified. It is filled in on tab 2 (Decode).'),
                1: ('error', 'Stopped. See the messages above; nothing was written to the HomeServer.')},
    'check': {0: ('ok', 'HST check passed. Nothing was sent.'),
              1: ('error', 'The HST was refused. See the messages above. Nothing was sent.')},
    'upload': {0: ('ok', 'Upload accepted. The HomeServer restarts now; wait until it answers again.'),
               1: ('error', 'Stopped or not confirmed by the HomeServer. See the messages above; the backup and the '
                            'report are in the backup folder.')},
    'decode': {0: ('ok', 'Decoded. Problems in the data, if any, are listed under "problems" in the JSON.'),
               1: ('error', 'Error: not a readable PRG.DAT, or the JSON file already exists. Nothing was written.')},
    'reconstruct': {0: ('ok', 'Passed: the audit found no differences.'),
                    1: ('error', 'Failed. See the messages above and the report in the work folder.'),
                    2: ('warn', 'Done, with differences to review (work folder: report.json, audit.json).'),
                    3: ('error', 'Not supported yet: this input is a research case (work folder: research.json).'),
                    4: ('next', 'Project written. Next, in Expert: open it, click Check (Prüfen), then Transfer '
                                '(Übertragen) → Save in file (In Datei speichern). Then click "Audit saved HST".'),
                    5: ('warn', 'Stopped: something the input needs is missing. Put it in the supplied files folder '
                                'and run again, or choose "rebuild from the input".')},
    'convert': {0: ('ok', 'Converted; nothing to review. Next, in Expert 4.13: open the .hs4, check it and export it.'),
                1: ('error', 'Error; nothing was written. See the messages above.'),
                2: ('warn', 'Converted, with items to review in the report (NAME-conversion.json).')},
    'compare': {0: ('ok', 'No judged differences found.'),
                1: ('error', 'Error: a file could not be read. See the messages above.'),
                2: ('warn', 'Differences found. See the list above and the report.'),
                3: ('warn', 'Only differences whose effect is unknown were found. See the list above and the report.')},
}


def outcome(tool, code):
    """(level, sentence) for a tool's exit code; level is ok, next, warn or error."""
    if code is None:
        return 'warn', 'Stopped by you.'
    return MEANING[tool].get(code, ('error', 'Ended with exit code %s.' % code))


def run_self_test():
    import tempfile
    checks = []
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        h44, h413 = t / 'a44.hst', t / 'b413.hst'
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, 'w') as z:
            z.writestr('project/version.dat', '145\r\n')
        with zipfile.ZipFile(str(h44), 'w') as z:
            z.writestr('info.dat', 'FW=145\r\nDEV=HS\r\n')
            z.writestr('hs.dat', inner.getvalue())
        with zipfile.ZipFile(str(h413), 'w') as z:
            z.writestr('project/version.dat', '207\r\n')
        (t / 'prg.dat').write_bytes(b'\x00' * 64)
        checks.append(('firmware of a 4.4 HST, a 4.13 HST, and none for a PRG.DAT',
                       (firmware(h44), firmware(h413), firmware(t / 'prg.dat'), firmware(t / 'none')) ==
                       ('145', '207', None, None)))
        checks.append(('two Expert versions compare by source ID; the same version or a PRG.DAT does not',
                       across_versions(h413, h44) and not across_versions(h44, h44)
                       and not across_versions(h413, t / 'prg.dat')))
        (t / 'r.json').write_text('x')
        (t / 'r-2.json').write_text('x')
        checks.append(('an existing report name gets -2, -3: nothing is overwritten',
                       new_path(t / 'r.json').name == 'r-3.json' and new_path(t / 'n.json').name == 'n.json'))
        exe = t / 'pf' / 'Gira' / 'HS+FS Experte 4.13'
        exe.mkdir(parents=True)
        (exe / 'experte.exe').write_bytes(b'')
        env = {'ProgramFiles(x86)': str(t / 'none'), 'ProgramFiles': str(t / 'pf'), 'PUBLIC': str(t / 'pub')}
        checks.append(('installed Expert found in Program Files; a missing version is None',
                       expert_folder('4.13', env) == exe and expert_folder('4.4', env) is None))
        checks.append(('projects in Documents, the QuadClient folder in Public Documents',
                       documents_folder('4.4', 'Projekte', env, t) == t / 'Documents/Gira/HS+FS Experte 4.4/Projekte'
                       and documents_folder('4.13', 'quad', env) == t / 'pub/Documents/Gira/HS+FS Experte 4.13/quad'))
    n = len(python('x'))                                # index of the tool's first own argument
    cmd = reconstruct_command('in.dat', 'T.hs3', 'P', 'Recovered', 'W', expert='E', supplied='S', rebuild=False)
    checks.append(('reconstruction command: isolated, unbuffered Python, the given folders, no console question',
                   cmd[1:6] == ['-I', '-B', '-u', '-X', 'utf8'] and cmd[n - 1] == str(RECONSTRUCT)
                   and cmd[n:] == ['in.dat', '--base', 'T.hs3', '--out', 'P', '--name', 'Recovered', '--work', 'W',
                                   '--deps-policy', 'stop', '--expert', 'E', '--deps', 'S']))
    checks.append(('resume, convert and compare commands',
                   resume_command('W', 'x.hst', True)[n:] == ['--resume', '--work', 'W', '--hst', 'x.hst', '--checked']
                   and convert_command('p.hs3', 'b.hs4', 'O')[n:] == ['p.hs3', '--blank', 'b.hs4', '--out', 'O']
                   and convert_command('p', 'b', 'O', 'Q', True)[-3:] == ['--quad', 'Q', '--quad-import']
                   and '--quad-import' not in convert_command('p', 'b', 'O', None, True)
                   and compare_command('e', 'r', 'o.json', True)[n:] == ['--strict', '--migration', 'e', 'r', '-o',
                                                                          'o.json']
                   and compare_command('e', 'r', 'o.json', False)[n:] == ['--strict', 'e', 'r', '-o', 'o.json']))
    checks.append(('decode command and its default JSON name next to the input',
                   decode_command('PRG.DAT', 'out.json')[n - 1:] == [str(DECODE), 'PRG.DAT', '-o', 'out.json']
                   and decode_json('/x/PRG.DAT') == pathlib.Path('/x/PRG-projection.json')
                   and outcome('decode', 0)[0] == 'ok'))
    checks.append(('steps 01 and 05 load as modules with the functions the window calls; nothing is sent',
                   hasattr(load(EXTRACT), 'extract') and hasattr(load(UPLOAD), 'upload_flow')))
    checks.append(('password encoding, the verified download found in the output, offline HST check command',
                   password_bytes('pässword') == 'pässword'.encode('latin-1') and password_bytes('\u20ac') is None
                   and downloaded_prg(['x', 'Verified download: /d/prg/prg.dat', 'SHA-256: 0']) == '/d/prg/prg.dat'
                   and downloaded_prg(['Stopped: x']) is None
                   and check_upload_command('a.hst', 'E')[n:] == ['--expert', 'E', '--check', 'a.hst']))
    checks.append(('every tool script exists',
                   all(p.is_file() for p in (EXTRACT, DECODE, RECONSTRUCT, AUDIT, UPLOAD, CONVERT))))
    checks.append(('exit codes explained; unknown codes and a stop by the user too',
                   outcome('reconstruct', 4)[0] == 'next' and outcome('convert', 2)[0] == 'warn'
                   and outcome('compare', 9)[0] == 'error' and outcome('compare', None)[1] == 'Stopped by you.'))
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(checks), len(failed)))
    if not failed:
        print('OK')
    return 1 if failed else 0


if __name__ == '__main__':
    if '--self-test' in sys.argv[1:]:
        sys.exit(run_self_test())
    print(__doc__)
