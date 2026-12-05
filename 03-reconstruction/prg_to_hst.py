#!/usr/bin/env python3
"""Write an HST (Expert's transfer file) from decoded runtime records: PRG.DAT -> JSON -> HST.

A second route next to prg_to_hs3.py: the runtime records of a PRG.DAT (or of a prg_decode output folder, or of
another HST) are packed in the container Expert itself writes on "Projekt exportieren", so that
  * hst_audit.py can compare the result with the PRG.DAT it came from (0 differences expected),
  * prg_to_hs3.py can take the HST as input (PRG -> JSON -> HST -> HS3),
  * the same HST tools work on PRG.DAT and on Expert exports.
Nothing is uploaded: this only writes a local file. The PRG.DAT is read, never changed.

Container (measured on HSTs exported by Expert 4.4, see FORMAT-NOTES.md "HST container"):
  HST = ZIP { info.dat, hs.dat }
  hs.dat = ZIP { stamm.dat (records, CRLF, latin-1), version.dat (firmware), data.bef, putemerg.dat
                 (the records of PUTEMERG_TYPES, in stamm order), dat/ico|bg/<dir>/<file>, dat/cl/<path>,
                 dat/isdn/<v>.isdn }
  info.dat = KEY=value lines (CRLF): FW DEV ID VERID CREATED SAVED VER1 VER2 IP PORT TT FM HS1 HS2 CODE
    HS1 = HS2 = md5(hs.dat); IP/PORT = record 8007 fields 2 and 7; ID/VERID belong to the HS3 project (a PRG.DAT
    has none: fresh values are generated); CODE = md5(<salt> + <info.dat text before "CODE=">) with the salt that
    the local experte.exe holds (read at run time, never stored in this repository). Without an experte.exe the
    HST is written without CODE (--unsigned): our tools read it, Expert's transfer may refuse it.

Usage: prg_to_hst.py <prg_decode folder | PRG.DAT | HST> [-o OUT.hst] [--expert experte.exe | Expert home]
                     [--unsigned] [--version 4.4]
       prg_to_hst.py --self-test
"""
import argparse
import datetime
import hashlib
import io
import pathlib
import re
import secrets
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import prg_to_hs3  # noqa: E402
import versions  # noqa: E402

# Record types Expert 4.4 copies to putemerg.dat (all records of these types, in stamm.dat order). Measured on three
# exports; record types not present in those projects may belong here too.
PUTEMERG_TYPES = frozenset(
    '1005 8301 4000 4005 8043 8005 8006 4048 8054 4120 8055 8061 8068 8081 8080 8122 8053 4044 8023 8007 4047 4110 '
    '4111 4070 8059 8062 4049 8120 8160 8180'.split())
CONTAINER = ('STAMM.DAT', 'VERSION.DAT', 'DATA.BEF', 'PUTEMERG.DAT')
STORED = ('.gif', '.png', '.zip', '.bef')                   # Expert stores these, deflates the rest
SALT = re.compile(rb'EXP_V24:[\x20-\x7e]+')
INFO_KEYS = ('FW', 'DEV', 'ID', 'VERID', 'CREATED', 'SAVED', 'VER1', 'VER2', 'IP', 'PORT', 'TT', 'FM', 'HS1', 'HS2')


class HstError(Exception):
    pass


def load(path):
    """(records, files, meta): files keep the member names of an HST input; meta holds the source info.dat."""
    path = pathlib.Path(path)
    if path.is_file() and path.read_bytes()[:4] == b'PK\x03\x04':
        raw = path.read_bytes()
        records, _, _ = prg_to_hs3.hst_audit().read_hst(raw)
        outer = zipfile.ZipFile(io.BytesIO(raw))
        inner = zipfile.ZipFile(io.BytesIO(outer.read('hs.dat')))
        files = {i.filename: inner.read(i) for i in inner.infolist() if not i.is_dir()}
        meta = dict(l.split('=', 1) for l in outer.read('info.dat').decode('latin-1').splitlines() if '=' in l)
        return records, files, meta
    records, files = prg_to_hs3.load_input(path)
    return records, files, {}


def backgrounds(records):
    """Image names used as QuadClient page backgrounds (8035 field 3, <dir>/<name>): Expert files them under dat/bg."""
    out = set()
    for line in records:
        if line.startswith('8035|'):
            f, _ = prg_to_hs3.prg_decode.split_record(line)
            if len(f) > 3 and f[3].strip('"'):
                out.add(f[3].strip('"').replace('\\', '/').split('/')[-1].upper())
    return out


def member_name(key, bg):
    """PRG file key (D1024V/X.GIF, OPT/..., V0, VPIN) -> hs.dat member name in Expert's layout.

    A PRG.DAT keeps upper-case names only; the original case cannot be recovered, so the name part is written in
    lower case like most of Expert's members (the HomeServer receives the upper-case PRG names in any case).
    """
    parts = key.split('/')
    if len(parts) == 1:
        if re.fullmatch(r'V[0-9]|VPIN', key.upper()):
            return 'dat/isdn/%s.isdn' % key.lower()
        return 'dat/cl/' + key.lower()
    if re.fullmatch(r'D\d+V', parts[0].upper()) and len(parts) == 2:
        return 'dat/%s/%s/%s' % ('bg' if parts[1].upper() in bg else 'ico', parts[0].upper(), parts[1].lower())
    return 'dat/cl/' + key.lower()


def find_salt(expert):
    """Salt string from experte.exe (a path to the exe, or an Expert home made by expert_env.py)."""
    cands = []
    if expert:
        p = pathlib.Path(expert)
        cands = [p] if p.is_file() else list(p.glob('**/experte.exe'))
    else:
        import expert_env
        home = expert_env.DEFAULT_HOME
        cands = list((home / 'prefix' / 'drive_c' / 'Program Files' / 'Gira').glob('*/experte.exe'))
    for exe in cands:
        m = SALT.search(exe.read_bytes())
        if m:
            return m.group(0)
    return None


def record_fields(records, code):
    line = next((l for l in records if l.startswith(code + '|')), None)
    return prg_to_hs3.prg_decode.split_record(line)[0] if line else []


def zip_bytes(members):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for name, data in members:
            info = zipfile.ZipInfo(name, date_time=NOW.timetuple()[:6])
            info.compress_type = zipfile.ZIP_STORED if name.lower().endswith(STORED) else zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return out.getvalue()


NOW = datetime.datetime.now()


def build(records, files, meta=None, salt=None, version=None, project_id=None):
    """Bytes of an HST and a summary (counts only, no project values)."""
    meta = meta or {}
    records = [prg_to_hs3.hst_audit().strip_comment(l) for l in records if l[:1].isdigit()]
    prof = versions.PROFILES.get(version or '', None)
    if prof is None:
        found = versions.detect(records, {k.upper(): v for k, v in files.items()})
        version = found['recommended']
        prof = versions.PROFILES.get(version, {})
    firmware = meta.get('FW') or prof.get('firmware')
    if not firmware:
        raise HstError('firmware build of Expert %s unknown; pass --version of a verified profile' % version)
    bg = backgrounds(records)
    members = {}
    keep = {}
    for name, data in files.items():
        if '/' not in name and name.upper() in CONTAINER:
            keep[name.upper()] = data
            continue
        member = name if name.startswith('dat/') else member_name(name, bg)
        if member in members:
            raise HstError('two files map to the same member name')
        members[member] = data
    crlf = lambda lines: ''.join(l + '\r\n' for l in lines).encode('latin-1')
    members['stamm.dat'] = crlf(['# stamm-datei: runtime records (prg_to_hst.py)'] + records)
    members['version.dat'] = (firmware + '\r\n').encode('latin-1')
    members['data.bef'] = keep.get('DATA.BEF', b'\r\n')
    members['putemerg.dat'] = crlf(l for l in records if l.split('|', 1)[0] in PUTEMERG_TYPES)
    hs = zip_bytes(sorted(members.items()))

    f8007 = record_fields(records, '8007')
    md5 = hashlib.md5(hs).hexdigest()
    info = {
        'FW': firmware, 'DEV': meta.get('DEV', 'HS'),
        'ID': project_id or meta.get('ID') or secrets.token_hex(16),
        'VERID': meta.get('VERID') or NOW.strftime('%d%m%Y%H%M%S') + '%03d' % (NOW.microsecond // 1000),
        'CREATED': meta.get('CREATED') or NOW.strftime('%d.%m.%y'), 'SAVED': NOW.strftime('%d.%m.%y %H:%M'),
        'VER1': meta.get('VER1') or (version or ''), 'VER2': meta.get('VER2') or prof.get('build', ''),
        'IP': f8007[2].strip('"') if len(f8007) > 2 else meta.get('IP', ''),
        'PORT': f8007[7].strip('"') if len(f8007) > 7 else meta.get('PORT', ''),
        'TT': meta.get('TT', 'ALL'), 'FM': meta.get('FM', '0'), 'HS1': md5, 'HS2': md5,
    }
    text = ''.join('%s=%s\r\n' % (k, info[k]) for k in INFO_KEYS)
    if salt:
        text += 'CODE=%s\r\n' % hashlib.md5(salt + text.encode('latin-1')).hexdigest().upper()
    hst = zip_bytes([('info.dat', text.encode('latin-1')), ('hs.dat', hs)])
    summary = {'records': len(records), 'files': len(members) - 4, 'backgrounds': len(bg),
               'putemerg_records': members['putemerg.dat'].count(b'\r\n'), 'version': version,
               'firmware': firmware, 'signed': bool(salt)}
    return hst, summary


def verify_code(raw, salt):
    """True when the CODE line of an HST matches its info.dat (checks this module against Expert's exports)."""
    text = zipfile.ZipFile(io.BytesIO(raw)).read('info.dat').decode('latin-1')
    pre, _, code = text.partition('CODE=')
    return hashlib.md5(salt + pre.encode('latin-1')).hexdigest().upper() == code.strip().upper()


def run_self_test():
    """Synthetic records and files only: build, read back with hst_audit, audit against the same records."""
    audit = prg_to_hs3.hst_audit()
    records = ['1005|"20000101000000000"', '8301|0', '4000|1|2|1|"Synthetic object"|0',
               '8007|"Synth"|"192.0.2.1"|1|2|3|4|8080', '8035|1|"page"|"D1024V/BG1.PNG"|0', '9999|x']
    files = {'D1024V/BG1.PNG': b'bg', 'D1024V/ICON.GIF': b'ico', 'OPT/APP/INDEX.HTM': b'<html>', 'V0': b'isdn',
             'VPIN': b'pin'}
    salt = b'EXP_V24:synthetic-salt'
    raw, summary = build(records, files, salt=salt, version='4.4', project_id='0' * 32)
    got, got_files, problems = audit.read_hst(raw)
    names = zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(io.BytesIO(raw)).read('hs.dat'))).namelist()
    info = zipfile.ZipFile(io.BytesIO(raw)).read('info.dat').decode('latin-1')
    checks = [
        ('records survive', got == records),
        ('files survive', all(got_files.get(k) == v for k, v in files.items())),
        ('no problems', not problems),
        ('background under dat/bg', 'dat/bg/D1024V/bg1.png' in names),
        ('icon under dat/ico', 'dat/ico/D1024V/icon.gif' in names),
        ('isdn members', {'dat/isdn/v0.isdn', 'dat/isdn/vpin.isdn'} <= set(names)),
        ('putemerg holds its record types', got_files['PUTEMERG.DAT'].decode().split('\r\n')[:3]
         == records[:3]),
        ('version.dat', got_files['VERSION.DAT'] == b'145\r\n'),
        ('IP and port from 8007', 'IP=192.0.2.1\r\n' in info and 'PORT=8080\r\n' in info),
        ('HS1 is md5 of hs.dat', hashlib.md5(zipfile.ZipFile(io.BytesIO(raw)).read('hs.dat')).hexdigest()
         in info),
        ('CODE verifies', verify_code(raw, salt)),
        ('CODE depends on salt', not verify_code(raw, b'EXP_V24:other')),
        ('audit: no differences', not audit.findings(audit.audit(raw, raw))),
        ('unsigned has no CODE', 'CODE=' not in zipfile.ZipFile(io.BytesIO(build(records, files, version='4.4')[0]))
         .read('info.dat').decode()),
    ]
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    if argv is None and sys.argv[1:] == ['--self-test'] or argv == ['--self-test']:
        return run_self_test()
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('input')
    ap.add_argument('-o', '--output')
    ap.add_argument('--expert', help='experte.exe or an Expert home (expert_env.py); default: the expert_env home')
    ap.add_argument('--unsigned', action='store_true', help='write without CODE when no experte.exe is available')
    ap.add_argument('--version', help='Expert profile (default: detected from the records)')
    args = ap.parse_args(argv)
    src = pathlib.Path(args.input)
    out = pathlib.Path(args.output) if args.output else src.with_suffix('.hst') if src.is_file() \
        else src / 'project.hst'
    if out.exists() and out.resolve() == src.resolve():
        print('refusing to overwrite the input', file=sys.stderr)
        return 2
    salt = find_salt(args.expert)
    if not salt and not args.unsigned:
        print('no experte.exe found for the HST signature (CODE); pass --expert or --unsigned', file=sys.stderr)
        return 2
    records, files, meta = load(src)
    try:
        raw, summary = build(records, files, meta, salt, args.version)
    except HstError as exc:
        print('error:', exc, file=sys.stderr)
        return 1
    out.write_bytes(raw)
    print('written:', out)
    for k, v in summary.items():
        print('  %s: %s' % (k, v))
    return 0


if __name__ == '__main__':
    sys.exit(main())
