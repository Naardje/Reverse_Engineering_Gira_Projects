#!/usr/bin/env python3
"""Index of the logic modules of a local Gira Expert installation, and checks of a program download against it.

Expert's logic is a node graph: module instances whose inputs and outputs are linked. The modules themselves are
text definitions: built-in ones in <program>/dat/logik.dat, installed ones as logic/<id>_<name>.hsl in Expert's
documents folders, project-specific ones in <project>/hs_logic. Expert copies the definition (records 5001-5012)
of every module a project uses into the runtime:
  * logik.dat rows unchanged (the module ID is already the second field);
  * HSL rows with the module ID inserted after the record code, comments removed.

The index is built from the user's own installation at run time and may be cached locally (--cache). It holds
vendor content, so it is never part of this repository.

  python3 logic_library.py --expert "<Expert program folder>" [--cache FILE] [--check DECODED_FOLDER_OR_PRG]
"""
import argparse
import json
import pathlib
import re
import sys

ROW = re.compile(r'50(0[1-9]|1[0-2])\|')
TOOL_VERSION = '0.1.0'


def strip_comment(line):
    """The part of an HSL line before a '#' outside double quotes (trailing spaces are kept, as Expert does)."""
    quoted = False
    for i, ch in enumerate(line):
        if ch == '"':
            quoted = not quoted
        elif ch == '#' and not quoted:
            return line[:i]
    return line


def parse_logik_dat(text):
    """logik.dat -> {id: {'name', 'rows'}}: blocks start at 5000 (header) or 5001 (definition)."""
    mods, name, cur = {}, None, None
    for line in text.splitlines():
        code = line.split('|', 1)[0]
        if code == '5000':
            name = line.split('|')[1].strip('"') if '|' in line else None
            cur = None
        elif code == '5001':
            cur = line.split('|')[1]
            mods[cur] = {'name': name, 'source': 'logik.dat', 'rows': [line]}
        elif cur and ROW.match(line):
            mods[cur]['rows'].append(line)
    return mods


def parse_hsl(module_id, text, source):
    """An HSL file -> its definition rows in runtime form (module ID inserted, comments removed)."""
    rows, name = [], None
    for line in text.splitlines():
        if line.startswith('5000|'):
            name = line.split('|')[1].strip('"')
        elif ROW.match(line):
            code, rest = strip_comment(line).split('|', 1)
            rows.append('%s|%s|%s' % (code, module_id, rest))
    return {'name': name, 'source': source, 'rows': rows}


def documents_dirs(program):
    """Expert's documents folders (<drive>/users/*/Documents/Gira/<Expert folder>) for a program folder; for an
    installer unpacked with expert_unpack.py, the documents part it holds ($DOCUMENTS/Gira/HS+FS Experte <version>)."""
    program = pathlib.Path(program).resolve()
    unpacked = program / '$DOCUMENTS' / 'Gira'
    if unpacked.is_dir():                               # its folder is named after the version (4.4)
        same = unpacked / program.name
        found = [same] if same.is_dir() else sorted(p for p in unpacked.iterdir() if p.is_dir())
        if len(found) == 1:
            return found
    drive = next((p for p in program.parents if p.name.lower() == 'drive_c' or p.parent == p), None)
    users = next((d for d in drive.iterdir() if d.name.lower() == 'users'), None) if drive and drive.is_dir() else None
    if users is None:
        return []
    return sorted(p for p in users.glob('*/Documents/Gira/' + program.name) if p.is_dir())


def build(program, documents=None):
    """{id: {'name', 'source', 'rows'}} of every module available to the Expert installation."""
    program = pathlib.Path(program)
    mods = {}
    dat = program / 'dat' / 'logik.dat'
    if dat.exists():
        mods.update(parse_logik_dat(dat.read_bytes().decode('latin-1')))
    for d in ([pathlib.Path(documents)] if documents else documents_dirs(program)):
        for f in sorted(pathlib.Path(d, 'logic').glob('*.hsl')):
            mid = f.name.split('_', 1)[0]
            if mid.isdigit() and mid not in mods:
                mods[mid] = parse_hsl(mid, f.read_bytes().decode('latin-1'), 'logic/' + f.name)
    return mods


def load(program, cache=None):
    """The index, from the cache when it was built for the same program folder, else built (and cached)."""
    program = str(pathlib.Path(program).resolve())
    if cache and pathlib.Path(cache).exists():
        data = json.loads(pathlib.Path(cache).read_text(encoding='utf-8'))
        if data.get('program') == program and data.get('tool_version') == TOOL_VERSION:
            return data['modules']
    mods = build(program)
    if cache:
        pathlib.Path(cache).write_text(json.dumps({'tool_version': TOOL_VERSION, 'program': program,
                                                   'modules': mods}), encoding='utf-8')
    return mods


def runtime_modules(records):
    """Module ID -> its definition rows (5001-5012) as found in a runtime (PRG.DAT / HST records)."""
    mods = {}
    for line in records:
        if ROW.match(line):
            mods.setdefault(line.split('|')[1], []).append(line)
    return mods


# Fields per definition row in the runtime (record code and module ID included), the same in every runtime
# examined: Expert re-emits each row with this many fields, dropping extra ones and a trailing empty field.
RUNTIME_FIELDS = {'5001': 7, '5002': 4, '5003': 5, '5004': 6, '5012': 10}


def split_fields(row):
    """'|'-separated fields; a '|' inside double quotes belongs to the field."""
    fields, cur, quoted = [], [], False
    for ch in row:
        if ch == '"':
            quoted = not quoted
        if ch == '|' and not quoted:
            fields.append(''.join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append(''.join(cur))
    return fields


def norm(row):
    """A definition row as Expert compiles it: comment removed, fields stripped, cut to the runtime field count."""
    fields = [f.strip() for f in split_fields(strip_comment(row).rstrip())]
    n = RUNTIME_FIELDS.get(fields[0])
    return fields[:n] if n else fields


GENERATED_MIN = 1000000000   # runtime IDs of logic that QuadConfig generates itself when the project is compiled


def generated_only(records):
    """Modules whose every instance (6001) is logic generated by QuadConfig (runtime ID >= GENERATED_MIN): QuadConfig
    writes these again on every compile, so they are neither installed nor part of the editable project."""
    users = {}
    for line in records:
        if line.startswith('6001|'):
            f = split_fields(line)
            if len(f) > 2 and f[1].isdigit():
                users.setdefault(f[2], set()).add(int(f[1]) >= GENERATED_MIN)
    return {m for m, kinds in users.items() if kinds == {True}}


def check(records, library):
    """Per module defined in the runtime: 'built-in', 'installed', 'differs' (same ID, other definition), 'generated'
    (used only by logic QuadConfig generates) or 'missing'."""
    out = {}
    generated = generated_only(records)
    for mid, rows in runtime_modules(records).items():
        lib = library.get(mid)
        if mid in generated and lib is None:
            out[mid] = 'generated'
        elif lib is None:
            out[mid] = 'missing'
        elif [norm(r) for r in lib['rows']] == [norm(r) for r in rows]:
            out[mid] = 'built-in' if lib['source'] == 'logik.dat' else 'installed'
        else:
            out[mid] = 'differs'
    return out


def hsl_from_runtime(module_id, rows):
    """An HSL file for a module that only exists in the runtime: the ID removed from every row, and a neutral
    5000 header (the editor name and the input/output names are not compiled), with the counts of 5001."""
    body = []
    for line in rows:
        code, mid, rest = line.split('|', 2)
        if mid != module_id:
            raise ValueError('row of module %s in module %s' % (mid, module_id))
        body.append(code + '|' + rest)
    f = body[0].split('|')
    n_in, n_out = int(f[1]), int(f[2])
    header = '|'.join(['5000', '"Recovered\\Module %s"' % module_id, '0', str(n_in)]
                      + ['"E%d"' % (i + 1) for i in range(n_in)] + [str(n_out)]
                      + ['"A%d"' % (i + 1) for i in range(n_out)] + ['""'] * n_out)
    return ('\r\n'.join(['# Recovered from a program download: the module name and the names of its inputs and',
                         '# outputs were not part of it.', header] + body) + '\r\n').encode('latin-1')


def run_self_test():
    """Synthetic modules only."""
    dat = '5000|"Test\\\\And"|0|2|"E1"|"E2"|1|"A1"\n5001|90001|2|1|0|0|1\n5002|90001|1|0   # input\n'
    hsl = '# comment\n5000|"Test\\\\Mine"|0|1|"E1"|1|"A1"|""\n5001|1|1|0|0|1   # c\n5002|1|"a#b"|1 # x\n'
    lib = parse_logik_dat(dat)
    lib['90002'] = parse_hsl('90002', hsl, 'logic/90002_Mine.hsl')
    runtime = ['5001|90001|2|1|0|0|1', '5002|90001|1|0', '5001|90002|1|1|0|0|1   ', '5002|90002|1|"a#b"|1 ',
               '5001|90003|1|1|0|0|0', '5002|90003|1|0|0', '5001|90004|1|1|0|0|1', '5001|90005|1|1|0|0|0',
               '6001|1000000001|90005|0', '6001|7|90003|0', '6001|1000000002|90003|0']
    lib['90004'] = {'name': 'x', 'source': 'logic/90004_x.hsl', 'rows': ['5001|90004|1|1|0|0|0']}
    res = check(runtime, lib)
    rebuilt = parse_hsl('90003', hsl_from_runtime('90003', runtime_modules(runtime)['90003']).decode('latin-1'),
                        'x')['rows']
    checks = [
        ('logik.dat block parsed', lib['90001']['rows'] == ['5001|90001|2|1|0|0|1', '5002|90001|1|0   # input']),
        ('hsl: id inserted, comment removed, # in quotes kept', lib['90002']['rows']
         == ['5001|90002|1|1|0|0|1   ', '5002|90002|1|"a#b"|1 ']),
        ('built-in recognized', res['90001'] == 'built-in'),
        ('installed recognized', res['90002'] == 'installed'),
        ('missing recognized', res['90003'] == 'missing'),
        ('changed definition recognized', res['90004'] == 'differs'),
        ('module of QuadConfig-generated logic only', res['90005'] == 'generated'),
        ('rebuilt hsl compiles back to the runtime rows', rebuilt == runtime_modules(runtime)['90003']),
    ]
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--expert', help='Expert program folder')
    ap.add_argument('--cache', help='local cache file for the index (holds vendor content: keep it out of git)')
    ap.add_argument('--check', help='decoded folder, PRG.DAT or HST whose logic modules to check')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return run_self_test()
    if not a.expert:
        ap.error('--expert is required')
    lib = load(a.expert, a.cache)
    counts = {}
    for m in lib.values():
        counts[m['source'] == 'logik.dat'] = counts.get(m['source'] == 'logik.dat', 0) + 1
    print('modules: %d built-in, %d installed' % (counts.get(True, 0), counts.get(False, 0)))
    if a.check:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import prg_to_hs3
        records = prg_to_hs3.load_input(a.check)[0]
        res = check(records, lib)
        for state in ('built-in', 'installed', 'generated', 'differs', 'missing'):
            ids = sorted((m for m, s in res.items() if s == state), key=int)
            print('%-9s %3d %s' % (state, len(ids), ' '.join(ids) if state in ('generated', 'differs', 'missing') else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
