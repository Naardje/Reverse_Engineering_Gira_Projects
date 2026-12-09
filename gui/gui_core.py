#!/usr/bin/env python3
"""The part of the Gira Recovery window that needs no screen: default folders, loading steps 01 and 05, the command
lines of steps 02, 03, 04, 05 (offline check) and 06, what their exit codes mean, and the project summary and
dependency list the window shows (read with the tools' own readers). The window (recovery_gui.py) only shows fields
and runs these commands.

  python3 gui_core.py --self-test
"""
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import struct
import sys
import unicodedata
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXTRACT = ROOT / '01-extraction' / 'hs_transfer_readonly.py'
DECODE = ROOT / '02-decoding' / 'prg_decode.py'
UPLOAD = ROOT / '05-transfer' / 'hs_transfer_upload.py'
UNPACK = ROOT / '03-reconstruction' / 'expert_unpack.py'
# Everything the window makes is kept in one folder next to the tools: downloads, decoded programs, projects,
# backups, recovery folders, unpacked Expert installers and the window's settings. Nothing goes to Documents.
DATA = ROOT / 'Data'


def data(*parts, make=False):
    """A folder in the tool's own Data folder (Data/Downloads, Data/Projects, ...); made when make is true."""
    p = DATA.joinpath(*parts)
    if make:
        p.mkdir(parents=True, exist_ok=True)
    return p


def in_data(path):
    """True when path lies in the tool's Data folder."""
    try:
        pathlib.Path(path).resolve().relative_to(DATA.resolve())
        return True
    except (ValueError, OSError):
        return False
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


def exe_version(path):
    """File version of a Windows program ('4.13.0.1044') from its version resource (VS_FIXEDFILEINFO), or None."""
    try:
        p = pathlib.Path(path)
        if not p.is_file() or p.stat().st_size > 256 * 1024 * 1024:
            return None
        data = p.read_bytes()
    except OSError:
        return None
    if data[:2] != b'MZ':
        return None
    i = data.find(b'\xbd\x04\xef\xfe')
    while i >= 0:
        if i + 16 <= len(data) and struct.unpack_from('<I', data, i + 4)[0] in (0x10000, 0x10001):
            ms, ls = struct.unpack_from('<II', data, i + 8)
            return '%d.%d.%d.%d' % (ms >> 16, ms & 0xffff, ls >> 16, ls & 0xffff)
        i = data.find(b'\xbd\x04\xef\xfe', i + 4)
    return None


def expert_version(folder):
    """Expert version of a program folder ('4.4', '4.13') when it holds experte.exe: read from the program's own
    version resource, else from the folder name; None without experte.exe."""
    if not folder:
        return None
    p = pathlib.Path(folder)
    if not (p / 'experte.exe').is_file():
        return None
    v = exe_version(p / 'experte.exe')
    if v and not v.startswith('0.'):
        return '.'.join(v.split('.')[:2])
    m = re.search(r'(\d+\.\d+)\s*$', p.name)
    return m.group(1) if m else None


def installed_experts(env=None):
    """{version: program folder} of every Expert installed in Program Files (any folder under Gira with
    experte.exe; the version is read from the program itself), and of the installers unpacked into Data/Expert
    (an installed one comes first)."""
    env = os.environ if env is None else env
    found = {}
    for var in ('ProgramFiles(x86)', 'ProgramFiles', None):
        gira = data('Expert') if var is None else pathlib.Path(env[var]) / 'Gira' if env.get(var) else None
        if gira and gira.is_dir():
            for d in sorted(gira.iterdir()):
                v = expert_version(d) if d.is_dir() else None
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
    return installed_experts(env).get(version)


FOLDERIDS = {'Documents': '{FDD39AD0-238F-46AF-ADB4-6C85480369C7}',
             'PublicDocuments': '{ED4824AF-DCE4-45A8-81E2-FC7965083634}'}


def known_folder(name):
    """A Windows known folder ('Documents', 'PublicDocuments') where it really is, also when it was moved, for
    example to OneDrive: asked from Windows (SHGetKnownFolderPath), else from the registry; None elsewhere."""
    if os.name != 'nt':
        return None
    try:
        import ctypes
        import uuid
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [('d1', wintypes.DWORD), ('d2', wintypes.WORD), ('d3', wintypes.WORD),
                        ('d4', ctypes.c_ubyte * 8)]
        u = uuid.UUID(FOLDERIDS[name])
        g = GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) == 0:
            path = out.value
            ctypes.windll.ole32.CoTaskMemFree(out)
            if path:
                return pathlib.Path(path)
    except (OSError, AttributeError, ValueError, KeyError):
        pass
    try:
        import winreg
        key, value = ((winreg.HKEY_CURRENT_USER, 'Personal') if name == 'Documents' else
                      (winreg.HKEY_LOCAL_MACHINE, 'Common Documents'))
        with winreg.OpenKey(key, r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as k:
            return pathlib.Path(os.path.expandvars(winreg.QueryValueEx(k, value)[0]))
    except (OSError, ImportError):
        return None


def user_documents(env=None, known=None):
    """The user's own Documents folder, where Windows says it is (also when moved to OneDrive)."""
    env = os.environ if env is None else env
    docs = (known or known_folder)('Documents')
    if docs:
        return docs
    return pathlib.Path(env['USERPROFILE'] if env.get('USERPROFILE') else pathlib.Path.home()) / 'Documents'


def documents_folder(version, sub, env=None, home=None, known=None):
    """Expert's folder <sub> ('Projekte', 'quad', 'logic' ...) in the user's own Documents, where the window copies
    an unpacked Expert's library. For the 'quad' folder, Public Documents is used when only that one exists (an
    Expert installed there). home, when given, is used as is (tests)."""
    env = os.environ if env is None else env
    known = known or known_folder
    tail = pathlib.Path('Gira') / ('HS+FS Experte ' + version) / sub
    own = (pathlib.Path(home) / 'Documents' if home else user_documents(env, known)) / tail
    if sub == 'quad' and not home and not own.is_dir():
        public = known('PublicDocuments') or (pathlib.Path(env['PUBLIC']) / 'Documents' if env.get('PUBLIC') else None)
        if public and (public / tail).is_dir():
            return public / tail
    return own


def _hst_firmware(p):
    with zipfile.ZipFile(str(p)) as z:
        names = {n.lower(): n for n in z.namelist()}
        if 'project/version.dat' in names:
            return z.read(names['project/version.dat']).decode('latin-1').strip() or None
        if 'info.dat' in names:
            for line in z.read(names['info.dat']).decode('latin-1').splitlines():
                if line.startswith('FW='):
                    return line[3:].strip() or None
    return None


_FIRMWARE = {}


def firmware(path):
    """Firmware build of an HST ('145' for Expert 4.4, '207' for 4.13) or of a PRG.DAT (its VERSION.DAT, saved
    next to it by step 01, else the Expert version whose record layout it matches); None when unknown."""
    try:
        p = pathlib.Path(path)
        if not p.is_file() or p.stat().st_size > HST_LIMIT:
            return None
        key = (str(p.resolve()), p.stat().st_size, p.stat().st_mtime_ns)
        if key in _FIRMWARE:
            return _FIRMWARE[key]
        if zipfile.is_zipfile(str(p)):
            fw = _hst_firmware(p)
        else:
            fw = _program_firmware(p)
        _FIRMWARE[key] = fw
        return fw
    except (OSError, zipfile.BadZipFile, KeyError, ValueError):
        return None


def _program_firmware(p):
    _step03()
    import prg_to_hs3
    import versions
    try:
        records, files, _ = prg_to_hs3.load_source(p)
    except Exception:                                   # not a program download
        return None
    files = dict(files)
    raw = files.get('VERSION.DAT') or _version_dat(p)
    if raw:
        return raw.decode('latin-1').strip() or None
    v = versions.detect(records, files)
    matching = [ver for ver, d in v['layout'].items() if not d]
    return versions.PROFILES.get(matching[0], {}).get('firmware') if len(matching) == 1 else None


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


def sha256(path):
    h = hashlib.sha256()
    with open(str(path), 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def original_download(source):
    """The PRG.DAT a decoded folder was made from: its SHA-256 is in projection.json; looked for next to the decoded
    folder and one level up (where tabs 1 and 2 save). The input itself for a PRG.DAT or HST; None when not found."""
    s = pathlib.Path(source)
    if not s.name.lower().endswith('.json'):
        return s if s.is_file() else None
    try:
        want = json.loads(s.read_text('utf-8')).get('source', {}).get('sha256')
    except (OSError, ValueError):
        return None
    if not want:
        return None
    decoded = s.parent
    seen = set()
    for folder in (decoded.parent, decoded.parent / 'prg', decoded.parent.parent, decoded.parent.parent / 'prg'):
        if not folder.is_dir():
            continue
        for f in sorted(folder.iterdir()):
            if f.is_file() and f.suffix.lower() in ('.dat', '.hst') and f not in seen:
                seen.add(f)
                try:
                    if f.stat().st_size <= HST_LIMIT and sha256(f) == want:
                        return f
                except OSError:
                    continue
    return None


def unpack_command(installer, dest=None):
    """Unpack the Expert installer downloaded from Gira (ZIP or setup .exe) with 7-Zip; it is never run."""
    return python(UNPACK, installer, '--dest', dest or expert_store())


def expert_store():
    """Where unpacked Expert installers are kept: Data/Expert next to the tools, one folder per version."""
    return data('Expert')


def expert_library(expert, env=None, known=None):
    """For an Expert unpacked from Gira's installer: [(folder in the unpacked installer, where Expert looks for it)].
    Gira's installer puts Expert's library outside the program folder, and Expert looks for it there: $DOCUMENTS
    (logic modules, QuadClient templates and plug-ins, help, templates) in the user's own Documents, $APPDATA (its
    settings) in the user's AppData. Empty for an installed Expert."""
    env = os.environ if env is None else env
    program = pathlib.Path(expert) if expert else None
    if not program or not program.is_dir():
        return []
    roots = (('$DOCUMENTS', user_documents(env, known)),
             ('$APPDATA', pathlib.Path(env['APPDATA']) if env.get('APPDATA') else None))
    pairs = []
    for part, root in roots:
        base = program / part / 'Gira'
        if root and base.is_dir():
            pairs += [(d, root / 'Gira' / d.name) for d in sorted(base.iterdir()) if d.is_dir()]
    return pairs


def library_missing(expert, **kw):
    """The files of an unpacked Expert's library that are not yet where Expert looks for them."""
    return [(f, dst / f.relative_to(src)) for src, dst in expert_library(expert, **kw)
            for f in sorted(src.rglob('*')) if f.is_file() and not (dst / f.relative_to(src)).exists()]


def install_library(expert, **kw):
    """Copy the missing library files to where Expert looks for them, as Gira's installer does. Only adds: a file
    that is already there is never replaced. Returns the number of files copied."""
    missing = library_missing(expert, **kw)
    for src, dst in missing:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(src), str(dst))
    return len(missing)


def unpacked_folder(lines):
    """The Expert folder expert_unpack.py made (its last line), or None."""
    for line in reversed(lines):
        if line.startswith('Expert folder: '):
            return line[len('Expert folder: '):].strip()
    return None


NAME_MAX = 40                                            # step 03 accepts letters, digits, - and _, at most 40


def typed_project_name(text):
    """What the Project name field keeps while the user types: accents dropped (é -> e), every other character
    that is not a letter, digit, - or _ (a space, a dot, a slash ...) replaced by _, at most 40 characters."""
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^A-Za-z0-9_-]', '_', text)[:NAME_MAX]


def project_name(text):
    """The project name step 03 is given: the typed name cleaned the same way, without - or _ at either end.
    Empty when nothing usable is left."""
    return typed_project_name(text.strip()).strip('_-')


def project_kind(expert):
    """'HS4' when step 03 makes an .hs4 with this Expert (4.12 and later), else 'HS3'."""
    v = expert_version(expert) if expert else None
    try:
        return 'HS4' if v and tuple(int(x) for x in v.split('.')[:2]) >= (4, 12) else 'HS3'
    except ValueError:
        return 'HS3'


def project_folder(out, name, kind):
    """The project's own folder in the chosen folder: '<name> HS3' for step 03, '<name> HS4' for step 06, so that
    the .hs3 and the converted .hs4 of one project, and their project folders, never meet."""
    return pathlib.Path(out) / ('%s %s' % (name, kind))


def reconstruct_command(source, out, name, work, expert=None, supplied=None, blank=None, rebuild=False, template=None,
                        reference=None):
    """Step 03, up to the generated project (the Expert check and export are done in Expert afterwards). Without a
    template, step 03 unpacks Gira's sample project from the Expert folder. The reference is the original PRG.DAT
    the saved HST is audited against later (needed for a decoded folder). Missing dependencies stop the run unless
    the experimental rebuild was chosen."""
    args = [source, '--out', out, '--name', name, '--work', work, '--deps-policy', 'rebuild' if rebuild else 'stop']
    if reference:
        args += ['--reference', reference]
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


def convert_command(hs3, blank, out, quad=None, quad_import=False, expert=None):
    """Step 06: .hs3 of Expert 4.x to .hs4 of Expert 4.13. With quad, Expert 4.13's QuadClient folder is compared;
    with quad_import too, the project's missing templates and plug-ins are added there (never replaced). With expert
    (the Expert 4.13 program folder), the logic modules the project uses are compared link by link."""
    return python(CONVERT, hs3, *(['--blank', blank] if blank else []), '--out', out, *(['--quad', quad] if quad else []),
                  *(['--quad-import'] if quad and quad_import else []), *(['--expert', expert] if expert else []))


def compare_command(export, reference, report, migration):
    """Step 04: audit an export against a PRG.DAT or HST; across Expert versions by source object ID."""
    return python(AUDIT, '--strict', *(['--migration'] if migration else []), export, reference, '-o', report)


def _step03():
    for d in (ROOT / '03-reconstruction', ROOT / '02-decoding', ROOT / '03-reconstruction' / 'catalogue'):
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
    later = later_versions(records, rec_v, files)
    return {
        'input': source.get('kind') if isinstance(source, dict) else None,
        'integrity': source.get('integrity_ok') if isinstance(source, dict) else None,
        'compiled': v.get('compiled'), 'firmware': v.get('firmware'),
        'expert': rec_v, 'expert_verified': bool(prof.get('verified')), 'download_page': prof.get('download_page'),
        'recommended': later['recommended'], 'recommended_or_newer': later['or_newer'],
        'later_modules': len(later['later']), 'covered': later.get('covered', 0), 'total': later.get('total', 0),
        'additional': additional_lines(later.get('additional')),
        'counts': [('Objects', len(objects)),
                   ('with a group address', sum(o.get('group_address') is not None for o in objects)),
                   ('Logic modules', len(rec['modules'])), ('Logic blocks', len(rec['instances'])),
                   ('HomeServer users', len(prg_decode.homeserver_users(records))),
                   ('QuadClient functions', q.get('functions', 0)), ('QuadClient rooms', q.get('rooms', 0)),
                   ('Embedded files', len(files)), ('Records', len(records))],
        'notes': v.get('notes', []),
    }


def later_versions(records, expected, files=None):
    """The best Expert version for the project (most of its logic modules and QuadClient templates), what it lacks
    per other Expert version, and the logic modules of a later version than the one the project was made with
    (catalogue_lookup.later_versions); advice only."""
    _step03()
    import catalogue_lookup
    try:
        return catalogue_lookup.later_versions(catalogue_lookup.load(), records, expected, files)
    except (OSError, ValueError):                       # no catalogue: no advice
        return {'modules': {}, 'later': [], 'recommended': None, 'or_newer': False, 'additional': []}


def additional_lines(additional):
    """'from Expert 4.13: logic module 12345' per other Expert version (catalogue_lookup.additional_text)."""
    if not additional:
        return []
    _step03()
    import catalogue_lookup
    return catalogue_lookup.additional_text(additional)


def recommended_text(info):
    """'Expert 4.5 (best match: 90 of 91 logic modules and QuadClient templates)', or None."""
    if not info.get('recommended'):
        return None
    v = info['recommended'] + (' or newer' if info.get('recommended_or_newer') else '')
    if info.get('total'):
        return 'Expert %s (best match: %d of %d logic modules and QuadClient templates)' % (
            v, info['covered'], info['total'])
    return 'Expert %s (%d logic module(s) of Expert %s)' % (v, info.get('later_modules', 0), v)


def expert_note(found, info):
    """The line under an Expert folder field: which version is there, and which one the project needs or is
    recommended (info: project_info(), or the same keys)."""
    info = info or {}
    needed, rec = info.get('expert'), info.get('recommended')
    if found is None:
        return None
    extra = len(info.get('additional') or [])
    plus = (' Some parts are of %s other Expert version(s): see "Additional" in the project panel.' % extra
            if extra else '')
    if rec and found == rec:
        return 'Expert %s found; recommended for this project.%s' % (found, plus)
    if rec:
        return 'Expert %s found; recommended use: %s.%s' % (found, recommended_text(info), plus)
    if needed and found != needed:
        return 'Expert %s found; this project was made with Expert %s. Use Expert %s if you can.' % (
            found, needed, needed)
    return 'Expert %s found.' % found


def info_lines(info):
    """The panel text for project_info()."""
    yes = {True: 'OK', False: 'FAILED', None: 'not confirmed'}
    lines = ['Integrity check: %s' % yes[info['integrity']],
             'Compiled on: %s' % (info['compiled'] or 'unknown'),
             'Firmware: %s' % (info['firmware'] or 'unknown (not in the input)'),
             'Expert needed: %s%s' % (info['expert'] or 'unknown',
                                      '' if info['expert_verified'] or not info['expert'] else ' (not verified here)')]
    if recommended_text(info):
        lines.append('Recommended use: %s' % recommended_text(info))
        lines += ['   Additional %s' % t for t in info.get('additional') or []]
    lines.append('')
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


CANCELLED = 5                  # exit status of step 03 when it stops at the dependency step

STOP_ADVICE = (
    'Step 03 stopped before generating, because the project uses these parts and the Expert you chose has them '
    'in another version (DIFFERS) or not at all (MISSING). Nothing was generated.\n\n'
    'What you can do:\n'
    '  1. Check the Expert version: the line under the Expert field says which version the PRG.DAT was made '
    'with. A project from an Expert 4.4 HomeServer is rebuilt with Expert 4.4 and converted to 4.13 in tab 6.\n'
    '  2. If you have the original file (for example from the qc_hst folder of an old project), put it in the '
    'supplied files folder (button Open) and generate again.\n'
    '  3. Otherwise choose "experimental rebuild…" at "If something is missing" and generate again: a different '
    'part is then used in the version this Expert has, and the report names each one. Check those functions in '
    'Expert and QC Config afterwards.')


def stop_report(work):
    """The text the window shows when step 03 stopped at the dependency step: each part that differs or is
    missing (from work/dependencies.json), then what to do. None when there is no such report."""
    try:
        man = json.loads((pathlib.Path(work) / 'dependencies.json').read_text('utf-8'))
    except (OSError, ValueError):
        return None
    _step03()
    import dependencies
    open_items = [it for it in man.get('items', []) if it.get('state') in dependencies.OPEN_STATES]
    if not open_items:
        return None
    parts = []
    for it in open_items:
        try:
            parts.append(dependencies.describe(it))
        except (KeyError, TypeError, IndexError):
            parts.append('%s %s: %s' % (it.get('kind', '?').replace('_', ' '), it.get('id', '?'),
                                        str(it.get('state', '?')).upper()))
    return STOP_ADVICE + '\n\n' + '\n\n'.join(parts)


def config_file(env=None):
    """Where the window remembers the last recovery folder and page: Data/window-settings.json."""
    return data('window-settings.json')


def _old_config_file(env=None):
    """Where earlier versions kept it (%APPDATA% or ~/.config); read once when the new file does not exist yet."""
    env = os.environ if env is None else env
    base = pathlib.Path(env['APPDATA']) if os.name == 'nt' and env.get('APPDATA') else pathlib.Path.home() / '.config'
    return base / 'gira-recovery' / 'window.json'


def _window_settings(env=None):
    for f in (config_file(env), _old_config_file(env)):
        try:
            values = json.loads(f.read_text('utf-8'))
            return values if isinstance(values, dict) else {}
        except (OSError, ValueError):
            continue
    return {}


def remember(env=None, **values):
    """Remember window settings (the last recovery folder, the last page); a convenience only."""
    try:
        data = _window_settings(env)
        data.update(values)
        f = config_file(env)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data), 'utf-8')
    except OSError:
        pass


def last_workspace(env=None):
    try:
        p = pathlib.Path(_window_settings(env)['workspace'])
        return p if (p / 'workspace.json').is_file() else None
    except (KeyError, TypeError):
        return None


def remember_workspace(folder, env=None):
    remember(env, workspace=str(folder))


def last_page(env=None):
    """The page used last: 'guided' (the default) or 'advanced' (the six tabs)."""
    return 'advanced' if _window_settings(env).get('page') == 'advanced' else 'guided'


def default_workspace(now=None):
    """A new recovery folder: Data/Recoveries/Recovery-<date-time>, next to the tools."""
    import datetime
    stamp = (now or datetime.datetime.now()).strftime('%Y%m%d-%H%M')
    return new_path(data('Recoveries') / ('Recovery-' + stamp))


def decode_folder(prg):
    """Where tab 2 saves a decoded program: next to a PRG.DAT that is already in Data, else Data/Decoded."""
    return pathlib.Path(prg).parent if in_data(prg) else data('Decoded')


GIRA_DOWNLOADS = 'https://download.gira.de/en'

# The text behind each (i) button of the window, by field.
INFO = {
    'g_folder': 'One folder per recovery. It keeps everything together: the original download (1-download), the '
                'decoded program (2-decoded), the files you supply (3-supplied-files), the work folders of each '
                'rebuild (4-work), the HST files you save in Expert (5-expert-exports) and the reports (6-reports). '
                'Close the window at any time: open the same folder later and the recovery continues where it '
                'was. Nothing in it is ever overwritten.',
    'g_checklist': 'What the project uses from outside the PRG.DAT: logic modules, designs and QuadClient templates, '
                   'plug-ins and symbols. Available: found in Expert or in your supplied files. Missing: found '
                   'nowhere. Different version: found, but not the version the project was made with. Not checked: '
                   'the toolkit cannot tell. Double-click a line for details. Put missing files in the folder '
                   'named in the list (button Open folder, or Add files), then Check again.',
    'g_levels': 'Five separate things. Each says only what it says: an intact download does not mean the project '
                'can be rebuilt, a project Expert accepts is not necessarily the same as the original, and the same '
                'structure is not the same as a tested installation. Only when the first four are green does the '
                'window call the project ready for transfer, with Gira\'s own software.',
    'host': 'The IP address of your HomeServer on your own network, for example 192.168.x.y. Only private addresses '
            '(10.x, 172.16-31.x, 192.168.x) are accepted; host names and internet addresses are refused.',
    'tunnel': 'Off by default; it is off again every time the window starts. Tick it only when you reach the '
              'HomeServer through a tunnel that ends on this computer, for example an SSH port forward '
              '(ssh -L 18000:192.168.x.y:8000 ...): then enter 127.0.0.1 and the local port of the tunnel. '
              'A VPN that routes your home network (WireGuard, OpenVPN, a Tailscale subnet router) needs no tick: '
              'enter the HomeServer\'s own address. Host names and internet addresses are never accepted. A tunnel '
              'is slower and can drop; read (tab 1) through it, but do an upload (tab 5) on site.',
    'port': 'The port Expert uses to transfer projects to the HomeServer. 8000 unless it was changed in the project. '
            'This is not necessarily the port of the visualisation web page.',
    'user': 'An Expert user of the HomeServer with the right to transfer projects (administrator).',
    'password': 'The password of that user. It is shown as dots, taken when the run starts and then cleared from '
                'the field. It is not saved, logged or written to the report.',
    'e_folder': 'Where the download is saved. A new folder HS-Recovery-<date-time> is made here with prg\\prg.dat, '
                'version.dat and a report. By default: Data\\Downloads next to the tools. Nothing is overwritten.',
    'd_prg': 'The PRG.DAT of your HomeServer: the compiled program that tab 1 downloads (in the folder '
             'HS-Recovery-<date-time>\\prg). It is only read, never changed.',
    'd_folder': 'Where the decoded program is saved. A new folder PRG-Decode-<date-time> is made here with '
                'projection.json (readable summary), records.txt (all runtime records) and files\\ (the files inside '
                'the PRG.DAT: designs, logic modules, QuadClient). Tab 3 reads this folder. By default: next to the PRG.DAT '
                'when it is in the Data folder, else Data\\Decoded. Nothing is overwritten.',
    'r_source': 'The projection.json that tab 2 made (it is filled in automatically after Decode). As soon as it '
                'is chosen, the panel on the right shows what the project contains and which Expert version it '
                'needs. A PRG.DAT or an HST exported by Expert also works.',
    'r_expert': 'The program folder of HS+FS Experte, any version, for example C:\\Program Files (x86)\\Gira\\HS+FS '
                'Experte 4.4. Use the version the panel on the right names under "Expert needed". Expert can be '
                'downloaded from the Gira website. The template project (Gira\'s sample project) and the logic '
                'modules, designs and QuadClient parts that come with Expert are taken from this folder. Only Expert '
                '4.4 is fully verified. "From installer…" takes the ZIP (or setup .exe) downloaded from Gira and '
                'unpacks it with 7-Zip into the Data\\Expert folder next to the tools, without running or installing it; that '
                'folder is then filled in. Expert also needs its library (logic modules, QuadClient templates, help) '
                'in your own Documents (Documents\\Gira\\HS+FS Experte <version>): the window offers to copy it there.',
    'r_prg': 'The PRG.DAT the decoded JSON was made from. The HST you save in Expert is compared with it later '
             '(button 2 and tab 4). It is found by itself, by its checksum, when it is next to the decoded folder '
             '(where tabs 1 and 2 save); otherwise choose it here. For a PRG.DAT or HST as input it is that file.',
    'r_supplied': 'Optional. One folder for the files you supply yourself, so you do not have to pick them one by one: '
                  'hsl\\ (logic modules), designs\\ and quadclient\\templates, plugins, symbols. The subfolders are '
                  'made on the first run. Below: what the project needs from outside, where it was found, and what is '
                  'still missing. Put missing files in the matching subfolder; they are found on the next check.',
    'r_out': 'Where the new project is saved: a file <name>.hs3 (or .hs4) and a folder <name>. By default this is '
             'Data\\Projects next to the tools, where everything the tools make is kept; open it in Expert with File '
             '-> Open. Nothing is overwritten.',
    'r_name': 'The name of the new project in Expert: letters, digits, - and _ only, at most 40 characters. '
              'A space, a dot or another character is replaced by _ as you type; accents are dropped.',
    'r_rebuild': 'What to do when the project needs something that is neither in Expert nor in your supplied files '
                 'folder, for example a custom logic module. "Stop" (the default) ends the run before anything is '
                 'written, so you can supply the original files first. "Experimental rebuild" reconstructs what it '
                 'can from the program, which is not the original file, leaves out what it cannot, and lists both '
                 'in the report; you are asked to confirm it.',
    'k_export': 'The HST you saved in Expert with Transfer -> Save in file (Übertragen -> In Datei speichern).',
    'k_reference': 'What to compare with: the original PRG.DAT of the HomeServer, or another HST. When the two come '
                   'from different Expert versions, objects are compared by their source ID.',
    'u_hst': 'The HST to upload, saved by Expert with Transfer -> Save in file. It is checked before anything '
             'is sent.',
    'u_expert': 'Optional; may stay empty. The Expert program folder, or "From installer…" for the download from '
                'Gira; with it the HST\'s signature is checked too.',
    'u_folder': 'Where the backup of the project now on the HomeServer is saved, before the upload. A new folder '
                'HS-Upload-<date-time> is made here. By default: Data\\Backups next to the tools. Nothing is overwritten.',
    'c_hs3': 'The project of an older Expert 4.x (.hs3). Its project folder (same name, without .hs3) must be '
             'next to it. The conversion rules were measured on Expert 4.4 projects; projects of other 4.x versions '
             'are converted with the same rules and a note in the report. An .hs4 project (Expert 4.12) is opened '
             'in Expert 4.13 directly.',
    'c_blank': 'Optional; may stay empty. A new, empty project saved by Expert 4.13 (File -> New, then save): its '
               'settings and system objects are the base of the converted project. Left empty, the built-in Expert '
               '4.13 defaults are used, measured from such a project (the same result for a real project).',
    'c_expert': 'Optional. The program folder of Expert 4.13; an installed or unpacked Expert 4.13 is filled in. '
                '"From installer…" takes the ZIP (or setup .exe) downloaded from Gira and unpacks it into '
                'Data\\Expert, without running it. The project\'s logic blocks are carried over to Expert 4.13\'s logic modules: links follow '
                'renumbered inputs and outputs, and an input whose default changed keeps its old value. When every '
                'block can be carried over, the converted project gets Expert 4.13\'s logic modules '
                '(hs_dat\\logik.dat), as a project made in Expert 4.13 has them. Otherwise the project keeps its own and the report names '
                'the blocks to check. Your original project is never changed.',
    'c_out': 'Where the converted .hs4 project is saved. By default: Data\\Projects next to the tools. Nothing is '
             'overwritten.',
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
    'unpack': {0: ('ok', 'Expert installer unpacked; its folder is filled in as the Expert folder. Nothing was '
                         'installed. To open and check the project in Expert, Expert itself must be installed.'),
               1: ('error', 'The installer was not unpacked. See the messages above.')},
    'decode': {0: ('ok', 'Decoded. The JSON is filled in on tab 3 (Reconstruct). Problems in the data, if any, are '
                         'listed under "problems" in the JSON.'),
               1: ('error', 'Error: not a readable PRG.DAT, or the folder cannot be written. Nothing was written.')},
    'reconstruct': {0: ('ok', 'Passed: the audit found no differences.'),
                    1: ('error', 'Failed. See the messages above and the report in the work folder.'),
                    2: ('warn', 'Done, with differences to review (work folder: report.json, audit.json).'),
                    3: ('error', 'Not supported yet: this input is a research case (work folder: research.json).'),
                    4: ('next', 'Project written. Next, in Expert: open it, click Check (Prüfen), then Transfer '
                                '(Übertragen) → Save in file (In Datei speichern). Then click "Audit saved HST".'),
                    5: ('warn', 'Stopped before anything was written: the project needs a file that is missing. Put '
                                'it in the supplied files folder and run again. Only if the original cannot be found: '
                                'choose the experimental rebuild.')},
    'physical': {0: ('ok', 'Your test on the installation is recorded in the report.'),
                 1: ('error', 'The test could not be recorded. See the explanation below.')},
    'convert': {0: ('ok', 'Converted; nothing to review. Next, in Expert 4.13: open the .hs4, check it and export it.'),
                1: ('error', 'Error; nothing was written. See the messages above.'),
                2: ('warn', 'Converted, with items to review in the report (NAME-conversion.json).')},
    'compare': {0: ('ok', 'No judged differences found.'),
                1: ('error', 'A file could not be read; nothing was compared. See the explanation below.'),
                2: ('warn', 'Differences found: the export is not the same as the reference. Do not transfer it '
                            'before the differences are understood. The report lists them.'),
                3: ('warn', 'Only differences whose effect is unknown were found. Treat them as differences until '
                            'they are understood; the report lists them.')},
}


# Known messages of the tools, explained for someone who does not know the file formats: what happened, and what
# to do. The tool's own message stays visible under "Details".
EXPLAIN = [
    (r'7-Zip is needed', 'Install 7-Zip (free, from 7-zip.org) and try "From installer…" again. Or install Expert '
                         'with Gira\'s installer and choose its program folder instead.'),
    (r'not a Gira Expert installer|should hold one setup', 'Choose the Expert download from the Gira website: the '
                         'ZIP named like gira_Experte_Setup_v4.4.0.zip, or the setup .exe inside it.'),
    (r'needs --reference', 'The original PRG.DAT was not found next to the decoded folder. Keep the PRG.DAT and the '
                           'PRG-Decode folder together (as tabs 1 and 2 save them), or use the guided recovery, which '
                           'keeps them together for you.'),
    (r'output exists', 'A project with this name already exists in the folder you chose. Nothing was overwritten. '
                       'Choose another project name or another folder.'),
    (r'no template|sample project .*:', 'Gira\'s sample project was not found in the Expert folder. Choose the program '
                                        'folder of HS+FS Experte (the folder that holds experte.exe), or reinstall '
                                        'Expert from the Gira website.'),
    (r'has no records\.txt', 'This folder is not a decoded program. Decode the PRG.DAT first (step 2).'),
    (r'written with --redact', 'This decoded file was made without users and passwords and cannot be rebuilt. '
                               'Decode the PRG.DAT again, in step 2 of this window.'),
    (r'fails its integrity checks', 'The program download is damaged or incomplete: its own checksums do not match. '
                                    'Read the PRG.DAT from the HomeServer again (step 1) and decode the new file.'),
    (r'RESEARCH CASE|research case', 'This program was compiled by an Expert version whose rules the toolkit has not '
                                     'measured yet. No project was made, so nothing wrong can be transferred. The '
                                     'report research.json in the work folder says which version it is.'),
    (r'CANCELLED: cancelled at the dependency step|policy stop', 'The project needs parts that are not in the '
                                                                 'Expert you chose, or are there in another version. '
                                                                 'Nothing was written. Put the originals in the '
                                                                 'supplied files folder, or see the list for each '
                                                                 'part and what else you can do.'),
    (r'project name: letters', 'The project name may only contain letters, digits, - and _ (no spaces).'),
    (r'confirm with --checked', 'Expert\'s Check (Prüfen) must report "No errors found" before the saved file is '
                                'audited. Correct the errors in Expert first, or ask for help with the report.'),
    (r'no report\.json in|was not generated in', 'The project has not been generated yet in this work folder. '
                                                 'Generate it first.'),
    (r'HST not found', 'The saved HST file was not found. Save it again in Expert (Transfer → Save in file).'),
    (r'not a valid HST archive', 'This file is not an HST saved by Expert. In Expert use Transfer (Übertragen) → '
                                 'Save in file (In Datei speichern), and choose that file.'),
    (r'DecodeError|not valid gzip|pickle|cumulative limit|unexpected extent', 'This file is not a PRG.DAT the toolkit '
                                                                              'can read, or it is damaged. Use the '
                                                                              'prg.dat that step 1 downloaded.'),
    (r'already an \.hs4 project', 'This is already an Expert 4.12/4.13 project (.hs4). Open it in Expert 4.13 '
                                  'directly; it does not need converting.'),
    (r'does not match its own signature', 'The project file was changed outside Expert, so Expert would refuse it. '
                                          'Use a file saved by Expert itself.'),
    (r'project folder .* not found next to', 'The .hs3 file needs its project folder (same name, without .hs3) next '
                                             'to it. Copy both together.'),
    (r'is not an Expert 4\.13 quad folder', 'The QuadClient folder of Expert 4.13 was not found. Start Expert 4.13 '
                                            'once, so that it creates its folders, and try again.'),
    (r'Permission denied|PermissionError|Access is denied', 'Windows refused access to a file or folder. Choose a '
                                                           'folder you can write to (for example in Documents), and '
                                                           'close Expert if the project is open there.'),
    (r'No space left|Errno 28', 'The disk is full. Free some space and try again.'),
    (r'timed out|[Tt]imeout|Connection ?Refused|ConnectionRefused|ConnectionReset|unreachable|No route', 'The HomeServer did not answer. Check its IP address and '
                                                           'port, that it is switched on, and that this computer is '
                                                           'on the same network.'),
    (r'login niet bevestigd|login not confirmed|HTTP Error 401|Antwoordhandtekening ongeldig|HTTP-aanvraag niet aanvaard', 'The HomeServer did not accept the login. Check the '
                                                                 'username and password: use an Expert user with the '
                                                                 'right to transfer projects.'),
    (r'Only RFC 1918 private', 'This address is not on a home or office network (10.x, 172.16-31.x, 192.168.x). '
                               'Nothing was sent. Enter the HomeServer\'s address on its own network. Through an '
                               'SSH tunnel on this computer: tick "through a tunnel" and enter 127.0.0.1 and the '
                               'tunnel\'s port. Through a VPN: enter the HomeServer\'s own address.'),
    (r'valid local IPv4|Explicit local connection', 'Enter the HomeServer\'s address on your own network, for example '
                                                    '192.168.x.y, and its Expert port (normally 8000).'),
]


def explain(lines):
    """Plain-language explanations of the known messages in a tool's output, most specific first, without repeats."""
    text = '\n'.join(lines)
    found = []
    for pattern, sentence in EXPLAIN:
        if re.search(pattern, text) and sentence not in found:
            found.append(sentence)
    return found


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
        deep_name = 'OPT/HSRV-GIRA_EN/' + '/'.join(['D' * 60] * 4) + '/SCRIPT.JS'
        deep_dir = t / 'deep' / ('Reverse_Engineering_Gira_Projects-main/' * 2) / 'prg'
        os.makedirs(prg_decode.long_path(deep_dir))
        with open(prg_decode.long_path(deep_dir / 'prg.dat'), 'wb') as fh:
            fh.write(prg_decode.build_prg(records, {deep_name: b'x'}))
        import subprocess
        made = subprocess.run(decode_command(deep_dir / 'prg.dat', deep_dir), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT).stdout.decode('utf-8', 'replace').splitlines()
        deep_json = decoded_json(made)
        deep_info = project_info(deep_json) if deep_json else None
        checks.append(('a deep folder with embedded paths over 260 characters (WinError 206 on Windows) is decoded '
                       'and read back by step 03',
                       deep_info is not None and dict(deep_info['counts'])['Embedded files'] == 1
                       and len(str(pathlib.Path(deep_json).parent / 'files' / deep_name)) > 300))
        import shutil
        shutil.rmtree(prg_decode.long_path(t / 'deep'), ignore_errors=True)
        counts, text = dependency_report(t / 'syn.dat')
        checks.append(('dependency list of a program that needs nothing from outside; nothing written',
                       counts == {} and 'Nothing' in text and sorted(p.name for p in t.iterdir()) ==
                       sorted(['a44.hst', 'b413.hst', 'prg.dat', 'r.json', 'r-2.json', 'pf', 'syn.dat'])))
        checks.append(('the panel summary is read again for another file (no stale result)',
                       project_info(t / 'syn.dat')['counts'] == info['counts']))
        env_u = dict(env, USERPROFILE=str(t / 'me'))
        own_quad = t / 'me/Documents/Gira/HS+FS Experte 4.13/quad'
        before = documents_folder('4.13', 'quad', env_u, known=lambda n: None)
        (t / 'pub/Documents/Gira/HS+FS Experte 4.13/quad').mkdir(parents=True)
        only_public = documents_folder('4.13', 'quad', env_u, known=lambda n: None)
        own_quad.mkdir(parents=True)
        both = documents_folder('4.13', 'quad', env_u, known=lambda n: None)
        checks.append(('projects and the QuadClient folder in the user\'s own Documents; Public Documents only when '
                       'only that one exists',
                       documents_folder('4.4', 'Projekte', env, t) == t / 'Documents/Gira/HS+FS Experte 4.4/Projekte'
                       and before == own_quad and both == own_quad
                       and only_public == t / 'pub/Documents/Gira/HS+FS Experte 4.13/quad'))
        pe = t / 'pf' / 'Gira' / 'Expert-renamed'
        pe.mkdir()
        (pe / 'experte.exe').write_bytes(b'MZ' + b'\0' * 64 + b'\xbd\x04\xef\xfe' +
                                         struct.pack('<IIII', 0x10000, (4 << 16) | 13, 1044, 0) + b'\0' * 32)
        checks.append(('Expert version read from experte.exe itself, whatever its folder is called; a folder without '
                       'a version resource falls back to its name',
                       exe_version(pe / 'experte.exe') == '4.13.0.1044' and expert_version(pe) == '4.13'
                       and expert_version(exe44) == '4.4' and exe_version(t / 'prg.dat') is None))
        onedrive = t / 'OneDrive' / 'Documenten'
        known = {'Documents': onedrive, 'PublicDocuments': t / 'Openbaar'}.get
        checks.append(('Documents where Windows says it is, also when moved to OneDrive',
                       documents_folder('4.4', 'Projekte', env, known=known) == onedrive / 'Gira/HS+FS Experte 4.4/Projekte'
                       and documents_folder('4.13', 'quad', env, known=known) == onedrive / 'Gira/HS+FS Experte 4.13/quad'
                       and documents_folder('4.4', 'Projekte', {}, known=lambda n: None, home=None).parts[-4:] ==
                       ('Documents', 'Gira', 'HS+FS Experte 4.4', 'Projekte')))
        dl = t / 'HS-Recovery-1' / 'prg'
        dl.mkdir(parents=True)
        (dl / 'prg.dat').write_bytes((t / 'syn.dat').read_bytes())
        (dl / 'version.dat').write_bytes(b'145\r\n')
        dec = dl / 'PRG-Decode-1'
        dec.mkdir()
        import hashlib as _h
        (dec / 'projection.json').write_text(json.dumps({'source': {'sha256': _h.sha256(
            (t / 'syn.dat').read_bytes()).hexdigest()}}))
        checks.append(('firmware of a PRG.DAT from the VERSION.DAT saved next to it: a 4.13 HST against it compares '
                       'by source ID', firmware(dl / 'prg.dat') == '145' and across_versions(h413, dl / 'prg.dat')))
        checks.append(('the original PRG.DAT of a decoded folder is found by its SHA-256 next to it; none elsewhere',
                       original_download(dec / 'projection.json') == dl / 'prg.dat'
                       and original_download(dl / 'prg.dat') == dl / 'prg.dat'
                       and original_download(t / 'r.json') is None))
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
                   and '--blank' not in convert_command('p', None, 'O')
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
    checks.append(('known messages explained in plain words (what happened, what to do); unknown ones are not',
                   explain(['ERROR: output exists: P/R.hs3'])[0].startswith('A project with this name')
                   and 'PRG.DAT' in explain(['ERROR: a decoded folder as input needs --reference (x)'])[0]
                   and explain(['Stopped: TimeoutError'])[0].startswith('The HomeServer did not answer')
                   and explain(['Stopped: Geen geldig admin-init XML; login niet bevestigd.'])[0].startswith(
                       'The HomeServer did not accept the login')
                   and explain(['all fine']) == []))
    info45 = {'expert': '4.4', 'recommended': '4.5', 'recommended_or_newer': False, 'later_modules': 3}
    checks.append(('modules of a later Expert version: "Recommended use" under "Expert needed", and the Expert '
                   'folder line says which version is there',
                   'Recommended use: Expert 4.5 (3 logic module(s) of Expert 4.5)' in info_lines(dict(
                       info45, integrity=True, compiled=None, firmware='145', expert_verified=True, counts=[]))
                   and expert_note('4.4', info45) == 'Expert 4.4 found; recommended use: Expert 4.5 (3 logic module(s) '
                                                     'of Expert 4.5).'
                   and expert_note('4.5', info45).startswith('Expert 4.5 found; recommended for this project')
                   and expert_note('4.13', info45).startswith('Expert 4.13 found; recommended')
                   and expert_note('4.4', {'expert': '4.4'}) == 'Expert 4.4 found.'
                   and recommended_text(dict(info45, recommended='4.9', recommended_or_newer=True)) ==
                   'Expert 4.9 or newer (3 logic module(s) of Expert 4.9 or newer)'
                   and recommended_text({'expert': '4.4'}) is None))
    best = {'expert': '4.4', 'recommended': '4.4', 'recommended_or_newer': False, 'covered': 90, 'total': 92,
            'additional': ['from Expert 4.8: template 1-120 (2.1.170727)', 'from Expert 4.13: logic module 19999']}
    panel = info_lines(dict(best, integrity=True, compiled=None, firmware='145', expert_verified=True, counts=[]))
    checks.append(('the best Expert version is recommended, with the parts of other versions listed under it',
                   'Recommended use: Expert 4.4 (best match: 90 of 92 logic modules and QuadClient templates)' in panel
                   and panel[panel.index('Recommended use: Expert 4.4 (best match: 90 of 92 logic modules and '
                                         'QuadClient templates)') + 1:][:2] == [
                       '   Additional from Expert 4.8: template 1-120 (2.1.170727)',
                       '   Additional from Expert 4.13: logic module 19999']
                   and expert_note('4.4', best).startswith('Expert 4.4 found; recommended for this project. Some parts '
                                                           'are of 2 other Expert version(s)')))
    global DATA
    saved = DATA
    with tempfile.TemporaryDirectory() as tmp:
        DATA = pathlib.Path(tmp) / 'tool' / 'Data'
        outside = pathlib.Path(tmp) / 'Desktop' / 'prg.dat'
        inside = data('Downloads', 'HS-Recovery-1', 'prg', make=True) / 'prg.dat'
        checks.append(('one folder for everything: Data next to the tools (downloads, decoded, projects, recoveries, '
                       'Expert, settings); a PRG.DAT from elsewhere is decoded into Data/Decoded',
                       ROOT / 'Data' == saved and default_workspace().parent == DATA / 'Recoveries'
                       and expert_store() == DATA / 'Expert' and config_file().parent == DATA
                       and decode_folder(inside) == inside.parent and decode_folder(outside) == DATA / 'Decoded'
                       and not (DATA / 'Recoveries').exists()))
    DATA = saved
    checks.append(('a project name with spaces, dots or accents becomes one step 03 accepts; too long is cut at 40',
                   project_name(' prg 4 december ') == 'prg_4_december' and project_name('Rénovatie.v2') ==
                   'Renovatie_v2' and typed_project_name('a b') == 'a_b' and project_name('...') == ''
                   and len(project_name('x' * 60)) == NAME_MAX and project_name('Recovered') == 'Recovered'
                   and all(re.match(r'^[A-Za-z0-9_-]{1,40}$', project_name(t)) for t in ('a/b\\c', 'ß-1', 'é' * 50 + 'x'))))
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        prog = t / 'Data' / 'Expert' / '4.13'
        (prog / '$DOCUMENTS' / 'Gira' / 'HS+FS Experte 4.13' / 'logic').mkdir(parents=True)
        (prog / '$DOCUMENTS' / 'Gira' / 'HS+FS Experte 4.13' / 'logic' / '1_a.hsl').write_bytes(b'new')
        (prog / '$DOCUMENTS' / 'Gira' / 'HS+FS Experte 4.13' / 'logic' / '2_b.hsl').write_bytes(b'new')
        (prog / '$APPDATA' / 'Gira' / 'HS+FS Experte 4.13').mkdir(parents=True)
        (prog / '$APPDATA' / 'Gira' / 'HS+FS Experte 4.13' / 'experte.dat').write_bytes(b'new')
        env = {'USERPROFILE': str(t / 'me'), 'PUBLIC': str(t / 'Public'), 'APPDATA': str(t / 'AppData')}
        own = t / 'me' / 'Documents' / 'Gira' / 'HS+FS Experte 4.13' / 'logic' / '2_b.hsl'
        own.parent.mkdir(parents=True)
        own.write_bytes(b'own')
        kw = dict(env=env, known=lambda name: None)
        before = len(library_missing(prog, **kw))
        copied = install_library(prog, **kw)
        checks.append(('an unpacked Expert\'s library is copied to the user\'s own Documents and AppData, where Expert '
                       'looks for it, not to Public Documents; a file already there is kept; an installed Expert needs nothing',
                       before == 2 and copied == 2 and own.read_bytes() == b'own' and not (t / 'Public').exists()
                       and (t / 'AppData' / 'Gira' / 'HS+FS Experte 4.13' / 'experte.dat').is_file()
                       and (own.parent / '1_a.hsl').is_file() and library_missing(prog, **kw) == []
                       and expert_library(t / 'none', **kw) == []))
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        item = {'kind': 'quadclient_template', 'id': '1-120', 'name': 'Demo', 'version': '1.0', 'state': 'differs',
                'why': '2 QuadClient device(s) are built from function template 1-120', 'required_by': [],
                'definition_check': 'version 2.0, input 1.0', 'place_in': None, 'without_it': 'not measured',
                'can_continue': True, 'rebuild': {'possible': False}}
        (t / 'dependencies.json').write_text(json.dumps({'items': [item, dict(item, id='1-3', state='available')]}),
                                             'utf-8')
        text = stop_report(t) or ''
        checks.append(('a stop at the dependency step is explained: the part that differs, its versions, what to do; '
                       'nothing without a report',
                       '1-120' in text and 'version 2.0, input 1.0' in text and 'experimental rebuild' in text
                       and '1-3' not in text and stop_report(t / 'none') is None))
    checks.append(('the .hs3 of step 03 and the .hs4 of step 06 each get their own folder in the chosen folder',
                   project_folder('P', 'Villa', 'HS3') == pathlib.Path('P') / 'Villa HS3'
                   and project_folder('P', 'Villa', 'HS4') == pathlib.Path('P') / 'Villa HS4'
                   and project_kind(None) == 'HS3'))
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
