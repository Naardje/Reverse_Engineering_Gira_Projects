#!/usr/bin/env python3
"""The part of the Gira Recovery window that needs no screen: default folders, loading steps 01 and 05, the command
lines of steps 02, 03, 04, 05 (offline check) and 06, what their exit codes mean, and the project summary and
dependency list the window shows (read with the tools' own readers). The window (recovery_gui.py) only shows fields
and runs these commands.

  python3 gui_core.py --self-test
"""
import io
import os
import pathlib
import re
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


def version_key(v):
    return tuple(int(x) for x in re.findall(r'\d+', v or '')[:3])


def expert_version(folder):
    """Expert version of a program folder ('4.4', '4.13') from its name, when it holds experte.exe; else None."""
    if not folder:
        return None
    p = pathlib.Path(folder)
    m = re.search(r'(\d+\.\d+)\s*$', p.name)
    return m.group(1) if m and (p / 'experte.exe').is_file() else None


def installed_experts(env=None):
    """{version: program folder} of every Expert installed in Program Files."""
    env = os.environ if env is None else env
    found = {}
    for var in ('ProgramFiles(x86)', 'ProgramFiles'):
        gira = pathlib.Path(env[var]) / 'Gira' if env.get(var) else None
        if gira and gira.is_dir():
            for d in gira.glob('HS+FS Experte *'):
                v = expert_version(d)
                if v:
                    found.setdefault(v, d)
    return found


def default_expert(env=None, wanted=None):
    """The Expert to suggest: the wanted version when installed, else the newest installed one, else None."""
    found = installed_experts(env)
    if wanted in found:
        return found[wanted]
    return found[max(found, key=version_key)] if found else None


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
    """Default work folder of a reconstruction: '<input>-reconstruction' next to the input; for the projection.json
    of a decoded folder, next to that folder."""
    s = pathlib.Path(source)
    if s.name.lower() == 'projection.json':
        return s.parent.parent / (s.parent.name + '-reconstruction')
    return s.parent / (s.stem + '-reconstruction')


def decode_command(prg, folder):
    """Step 02: PRG.DAT to a new PRG-Decode-<time> folder in folder (projection.json, records.txt, files/), the input
    step 03 reads. Read-only; nothing is overwritten."""
    return python(DECODE, prg, '--auto-in', folder)


def decoded_json(lines):
    """The projection.json of the folder step 02 reported ('Written to ...'), or None."""
    for line in reversed(list(lines)):
        if line.startswith('Written to '):
            return str(pathlib.Path(line[len('Written to '):].strip()) / 'projection.json')
    return None


def reconstruct_command(source, out, name, work, expert=None, supplied=None, blank=None, rebuild=True, template=None):
    """Step 03, up to the generated project (the Expert check and export are done in Expert afterwards). Without a
    template, step 03 unpacks Gira's sample project from the Expert folder."""
    args = [source, '--out', out, '--name', name, '--work', work, '--deps-policy', 'rebuild' if rebuild else 'stop']
    if template:
        args += ['--base', template]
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


def _step03():
    for d in (ROOT / '03-reconstruction', ROOT / '02-decoding'):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))


def _version_dat(path):
    """VERSION.DAT that step 01 saves next to the PRG.DAT (also found from a decoded folder next to it)."""
    p = pathlib.Path(path)
    for folder in (p.parent, p.parent.parent):
        for name in ('version.dat', 'VERSION.DAT'):
            f = folder / name
            if f.is_file() and f.stat().st_size < 4096:
                return f.read_bytes()
    return None


def project_info(path):
    """What the window shows about a program download (projection.json of step 02, PRG.DAT or HST): versions and
    counts, read with step 03's own reader. Counts only; no names, addresses or passwords."""
    _step03()
    import prg_decode
    import prg_to_hs3
    import versions
    records, files, source = prg_to_hs3.load_source(path)
    files = dict(files)
    if 'VERSION.DAT' not in files:
        raw = _version_dat(path)
        if raw:
            files['VERSION.DAT'] = raw
    v = versions.detect(records, files)
    problems = []
    rec = prg_decode.decode_records(records, problems)
    quad = prg_decode.decode_quadclient(files, rec['objects'], problems) or {}
    q = quad.get('summary', {})
    objects = list(rec['objects'].values())
    rec_v = v.get('recommended')
    prof = versions.PROFILES.get(rec_v or '', {})
    return {
        'input': source.get('kind') if isinstance(source, dict) else None,
        'integrity': source.get('integrity_ok') if isinstance(source, dict) else None,
        'compiled': v.get('compiled'), 'firmware': v.get('firmware'),
        'expert': rec_v, 'expert_verified': bool(prof.get('verified')), 'download_page': prof.get('download_page'),
        'counts': [('Objects', len(objects)),
                   ('with a group address', sum(o.get('group_address') is not None for o in objects)),
                   ('Logic modules', len(rec['modules'])), ('Logic blocks', len(rec['instances'])),
                   ('HomeServer users', len(prg_decode.homeserver_users(records))),
                   ('QuadClient functions', q.get('functions', 0)), ('QuadClient rooms', q.get('rooms', 0)),
                   ('Embedded files', len(files)), ('Records', len(records))],
        'notes': v.get('notes', []),
    }


def info_lines(info):
    """The panel text for project_info()."""
    yes = {True: 'OK', False: 'FAILED', None: 'not confirmed'}
    lines = ['Integrity check: %s' % yes[info['integrity']],
             'Compiled on: %s' % (info['compiled'] or 'unknown'),
             'Firmware: %s' % (info['firmware'] or 'unknown (not in the input)'),
             'Expert needed: %s%s' % (info['expert'] or 'unknown',
                                      '' if info['expert_verified'] or not info['expert'] else ' (not verified here)'),
             '']
    lines += ['%s%s: %s' % ('   ' if label.islower() else '', label, n) for label, n in info['counts']]
    return lines


def dependency_report(path, expert=None, supplied=None):
    """(counts per kind and state, text) of what the program download needs from outside, as step 03 checks it:
    logic modules, design, QuadClient templates, plug-ins and symbols. Only reads; writes nothing."""
    _step03()
    import dependencies
    import prg_to_hs3
    records, files, _ = prg_to_hs3.load_source(path)
    items = dependencies.inventory(records, files, expert or None,
                                   supplied if supplied and pathlib.Path(supplied).is_dir() else None)
    counts = {}
    for it in items:
        counts.setdefault(it['kind'], {}).setdefault(it['state'], 0)
        counts[it['kind']][it['state']] += 1
    open_items = [it for it in items if it['state'] in dependencies.OPEN_STATES]
    text = ['%-24s %s' % (k.replace('_', ' '), ', '.join('%s %d' % kv for kv in sorted(st.items())))
            for k, st in sorted(counts.items())] or ['Nothing needed from outside.']
    if open_items:
        text += ['', 'Missing or different (%d):' % len(open_items), '']
        text += [dependencies.describe(it) + '\n' for it in open_items]
    else:
        text += ['', 'Nothing is missing.']
    found = [it for it in items if it not in open_items]
    if found:
        text += ['', 'Found (%d):' % len(found)]
        text += ['  %s %s%s: %s' % (it['kind'].replace('_', ' '), it['id'], ' "%s"' % it['name'] if it['name'] else '',
                                    it['state']) for it in found]
    return counts, '\n'.join(text)


GIRA_DOWNLOADS = 'https://download.gira.de/en'

# The text behind each (i) button of the window, by field.
INFO = {
    'host': 'The IP address of your HomeServer on your own network, for example 192.168.x.y. Only private addresses '
            '(10.x, 172.16-31.x, 192.168.x) are accepted; host names and internet addresses are refused.',
    'port': 'The port Expert uses to transfer projects to the HomeServer. 8000 unless it was changed in the project. '
            'This is not necessarily the port of the visualisation web page.',
    'user': 'An Expert user of the HomeServer with the right to transfer projects (administrator).',
    'password': 'The password of that user. It is shown as dots, taken when the run starts and then cleared from '
                'the field. It is not saved, logged or written to the report.',
    'e_folder': 'Where the download is saved. A new folder HS-Recovery-<date-time> is made here with prg\\prg.dat, '
                'version.dat and a report. Nothing is overwritten.',
    'd_prg': 'The PRG.DAT of your HomeServer: the compiled program that tab 1 downloads (in the folder '
             'HS-Recovery-<date-time>\\prg). It is only read, never changed.',
    'd_folder': 'Where the decoded program is saved. A new folder PRG-Decode-<date-time> is made here with '
                'projection.json (readable summary), records.txt (all runtime records) and files\\ (the files inside '
                'the PRG.DAT: designs, logic modules, QuadClient). Tab 3 reads this folder. Nothing is overwritten.',
    'r_source': 'The projection.json that tab 2 made (it is filled in automatically after Convert). As soon as it '
                'is chosen, the panel on the right shows what the project contains and which Expert version it '
                'needs. A PRG.DAT or an HST exported by Expert also works.',
    'r_expert': 'The program folder of HS+FS Experte, any version, for example C:\\Program Files (x86)\\Gira\\HS+FS '
                'Experte 4.4. Use the version the panel on the right names under "Expert needed". Expert can be '
                'downloaded from the Gira website. The template project (Gira\'s sample project) and the logic '
                'modules, designs and QuadClient parts that come with Expert are taken from this folder. Only Expert '
                '4.4 is fully verified.',
    'r_supplied': 'Optional. One folder for the files you supply yourself, so you do not have to pick them one by one: '
                  'hsl\\ (logic modules), designs\\ and quadclient\\templates, plugins, symbols. The subfolders are '
                  'made on the first run. Below: what the project needs from outside, where it was found, and what is '
                  'still missing. Put missing files in the matching subfolder; they are found on the next check.',
    'r_out': 'Where the new project is saved: a file <name>.hs3 (or .hs4) and a folder <name>. By default this is '
             'Expert\'s own Projekte folder, so Expert lists the project at once. Nothing is overwritten.',
    'r_name': 'The name of the new project in Expert: letters, digits, - and _ only.',
    'r_rebuild': 'What to do when the project needs something that is neither in Expert nor in your supplied files '
                 'folder, for example a custom logic module. "Rebuild" reconstructs it from the program where '
                 'possible and lists it in the report. "Stop" ends the run so you can supply the files first.',
    'k_export': 'The HST you saved in Expert with Transfer -> Save in file (Übertragen -> In Datei speichern).',
    'k_reference': 'What to compare with: the original PRG.DAT of the HomeServer, or another HST. When the two come '
                   'from different Expert versions, objects are compared by their source ID.',
    'u_hst': 'The HST to upload, saved by Expert 4.4 with Transfer -> Save in file. It is checked before anything '
             'is sent.',
    'u_expert': 'Optional; may stay empty. The Expert program folder; with it the HST\'s signature is checked too.',
    'u_folder': 'Where the backup of the project now on the HomeServer is saved, before the upload. A new folder '
                'HS-Upload-<date-time> is made here. Nothing is overwritten.',
    'c_hs3': 'The project of an older Expert 4.x (.hs3). Its project folder (same name, without .hs3) must be '
             'next to it. The conversion rules were measured on Expert 4.4 projects; projects of other 4.x versions '
             'are converted with the same rules and a note in the report. An .hs4 project (Expert 4.12) is opened '
             'in Expert 4.13 directly.',
    'c_blank': 'A new, empty project saved by Expert 4.13 (File -> New, then save). Its settings are the base of '
               'the converted project.',
    'c_out': 'Where the converted .hs4 project is saved. Nothing is overwritten.',
    'c_import': 'Expert 4.13 does not open a project whose QuadClient templates are not installed. With this option '
                'the templates and plug-ins the project uses and Expert 4.13 lacks are added to Expert 4.13\'s '
                'QuadClient folder. Existing ones are never replaced.',
}


MEANING = {
    'extract': {0: ('ok', 'PRG.DAT downloaded and verified. It is filled in on tab 2 (Decode).'),
                1: ('error', 'Stopped. See the messages above; nothing was written to the HomeServer.')},
    'check': {0: ('ok', 'HST check passed. Nothing was sent.'),
              1: ('error', 'The HST was refused. See the messages above. Nothing was sent.')},
    'upload': {0: ('ok', 'Upload accepted. The HomeServer restarts now; wait until it answers again.'),
               1: ('error', 'Stopped or not confirmed by the HomeServer. See the messages above; the backup and the '
                            'report are in the backup folder.')},
    'decode': {0: ('ok', 'Decoded. The JSON is filled in on tab 3 (Reconstruct). Problems in the data, if any, are '
                         'listed under "problems" in the JSON.'),
               1: ('error', 'Error: not a readable PRG.DAT, or the folder cannot be written. Nothing was written.')},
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
        exe44 = t / 'pf' / 'Gira' / 'HS+FS Experte 4.4'
        exe44.mkdir(parents=True)
        (exe44 / 'experte.exe').write_bytes(b'')
        (t / 'pf' / 'Gira' / 'HS+FS Experte 4.9').mkdir()      # no experte.exe: not an installation
        checks.append(('Expert versions: from the folder name when experte.exe is there; the newest is suggested, '
                       'or the version the project needs',
                       expert_version(exe) == '4.13' and expert_version(t / 'pf' / 'Gira' / 'HS+FS Experte 4.9') is None
                       and expert_version('') is None and set(installed_experts(env)) == {'4.4', '4.13'}
                       and default_expert(env) == exe and default_expert(env, '4.4') == exe44
                       and default_expert({}) is None))
        sys.path.insert(0, str(ROOT / '02-decoding'))
        import prg_decode
        records = ['1005|"20151001"', '4000|' + '|'.join(['1'] * 21)]
        (t / 'syn.dat').write_bytes(prg_decode.build_prg(records))
        info = project_info(t / 'syn.dat')
        lines = info_lines(info)
        checks.append(('project summary of a synthetic PRG.DAT: versions and counts only',
                       info['integrity'] is True and info['compiled'] == '2015-10-01'
                       and dict(info['counts'])['Records'] == 2 and any(l.startswith('Expert needed') for l in lines)))
        counts, text = dependency_report(t / 'syn.dat')
        checks.append(('dependency list of a program that needs nothing from outside; nothing written',
                       counts == {} and 'Nothing' in text and sorted(p.name for p in t.iterdir()) ==
                       sorted(['a44.hst', 'b413.hst', 'prg.dat', 'r.json', 'r-2.json', 'pf', 'syn.dat'])))
        checks.append(('projects in Documents, the QuadClient folder in Public Documents',
                       documents_folder('4.4', 'Projekte', env, t) == t / 'Documents/Gira/HS+FS Experte 4.4/Projekte'
                       and documents_folder('4.13', 'quad', env) == t / 'pub/Documents/Gira/HS+FS Experte 4.13/quad'))
    n = len(python('x'))                                # index of the tool's first own argument
    cmd = reconstruct_command('in.json', 'P', 'Recovered', 'W', expert='E', supplied='S', rebuild=False)
    checks.append(('reconstruction command: isolated, unbuffered Python, the given folders, no console question, '
                   'no template (step 03 takes the sample project from the Expert folder)',
                   cmd[1:6] == ['-I', '-B', '-u', '-X', 'utf8'] and cmd[n - 1] == str(RECONSTRUCT)
                   and cmd[n:] == ['in.json', '--out', 'P', '--name', 'Recovered', '--work', 'W',
                                   '--deps-policy', 'stop', '--expert', 'E', '--deps', 'S']
                   and reconstruct_command('i', 'P', 'N', 'W', template='T.hs3')[-2:] == ['--base', 'T.hs3']))
    checks.append(('resume, convert and compare commands',
                   resume_command('W', 'x.hst', True)[n:] == ['--resume', '--work', 'W', '--hst', 'x.hst', '--checked']
                   and convert_command('p.hs3', 'b.hs4', 'O')[n:] == ['p.hs3', '--blank', 'b.hs4', '--out', 'O']
                   and convert_command('p', 'b', 'O', 'Q', True)[-3:] == ['--quad', 'Q', '--quad-import']
                   and '--quad-import' not in convert_command('p', 'b', 'O', None, True)
                   and compare_command('e', 'r', 'o.json', True)[n:] == ['--strict', '--migration', 'e', 'r', '-o',
                                                                          'o.json']
                   and compare_command('e', 'r', 'o.json', False)[n:] == ['--strict', 'e', 'r', '-o', 'o.json']))
    checks.append(('decode command writes a decoded folder; its projection.json is found in the output; the work '
                   'folder of a projection.json is next to its decoded folder',
                   decode_command('PRG.DAT', 'F')[n - 1:] == [str(DECODE), 'PRG.DAT', '--auto-in', 'F']
                   and decoded_json(['{', 'Written to /d/PRG-Decode-1']) == str(pathlib.Path('/d/PRG-Decode-1/projection.json'))
                   and decoded_json(['ERROR: x']) is None
                   and work_folder('/d/PRG-Decode-1/projection.json') == pathlib.Path('/d/PRG-Decode-1-reconstruction')
                   and work_folder('/d/prg.dat') == pathlib.Path('/d/prg-reconstruction')
                   and outcome('decode', 0)[0] == 'ok'))
    src = (pathlib.Path(__file__).parent / 'recovery_gui.py').read_text('utf-8')
    used = set(re.findall(r"info='(\w+)'", src)) | set(re.findall(r"info_button\(\w+, '(\w+)'", src)) | set(re.findall(r"core\.INFO\['(\w+)'\]", src))
    checks.append(('every (i) button of the window has its text, and every text is used',
                   used and used == set(INFO) and all(len(t) > 40 for t in INFO.values())))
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
