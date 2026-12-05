#!/usr/bin/env python3
"""Controlled native Expert experiments: change one source property at a time, compile, compare the runtime.

Every experiment starts from a blank project that the user's own Expert creates (expert_env.py new NAME), adds
small synthetic source records written here (no vendor or installation data), and compiles a base and one variant
per property with "In Datei speichern" (offline). The difference between the base runtime and a variant runtime is
the effect of that one property. An experiment that names an expectation compares it with the mapping profile:
  confirmed     the runtime changed exactly as the rule says;
  contradicted  it changed differently (the rule is wrong for this version);
  observed      no expectation given: the difference is recorded as a candidate for a new rule.

Only the differences are stored (experiments/results/<library>-<version>.json): values written here and the
runtime fields they became. learn_mapping.py proposes candidates; this tool decides them.

  python3 experiments.py list
  python3 experiments.py run NAME --blank BLANK.hs3 --home ENV [--version 4.4] [--only VARIANT]
  python3 experiments.py evidence                      which rules the stored results confirm or contradict
  python3 experiments.py --self-test                   offline, with a stand-in compiler
"""
import argparse
import json
import pathlib
import shutil
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hs3_source  # noqa: E402

RESULTS = HERE / 'experiments' / 'results'


def obj(sid, kind='11001', typ='0', init='0', lo='0', hi='1', step='0', ga='', extra=None):
    """A synthetic 11001/11002 source line (23 fields, the Expert 4.4 layout)."""
    f = [kind, str(sid), 'Experiment\\Object %s' % sid, typ, init, lo, hi, step, '', 'X%s' % sid, 'X%s' % sid, '', '',
         '1', ga, '0', '0', '0', '1', '0', '0', '0', '0']
    for k, v in (extra or {}).items():
        f[k] = v
    return '|'.join(f)


# Each library entry: records added to the blank project, variants (operations on the body), the rules they test
# and, per variant, the expected runtime change: [(runtime code, row of that code (0-based), field, value)].
# Operations: ('set', code, nth, field, value) changes field of the nth line of that code;
#             ('add', line) appends a line; ('remove', code, nth) removes one.
LIBRARY = {
    'datatypes': {
        'description': 'one internal object; each variant gives it another source datatype code',
        'rules': ['objects.datatype'],
        'records': [obj(20001)],
        'variants': {('type_%d' % t): {'ops': [('set', '11001', -1, 3, str(t))], 'expect': None}
                     for t in range(0, 16)},
        'expect_from_table': ('object_datatype', '4000', 3),
    },
    'external_object_fields': {
        'description': 'one external object; each variant changes one source field',
        'rules': ['objects.fields', 'objects.remanent_key'],
        'records': [obj(20001, '11002', ga='1/2/3')],
        'variants': dict([('field_%d' % k, {'ops': [('set', '11002', -1, k, v)], 'expect': None})
                          for k, v in ((4, '1'), (5, '0'), (6, '1'), (14, '1/2/4'), (15, '1'), (16, '1'), (17, '1'),
                                       (18, '0'), (19, '1'), (20, '7'), (21, '1'), (22, '1'))]),
    },
    'alias': {
        'description': 'two external objects; the variant adds an alias of the first to the second',
        'rules': ['aliases'],
        'records': [obj(20001, '11002', ga='1/2/3'), obj(20002, '11002', ga='1/2/4')],
        'variants': {'add_alias': {'ops': [('add', '11004|0|20001|20002')], 'expect': [('4002', 0, 2, '"1/2/4"')]}},
    },
    'value_list': {
        'description': 'an internal object; the variant gives it a value list',
        'rules': ['objects.value_list'],
        'records': [obj(20001, typ='4', hi='255')],
        'variants': {'list': {'ops': [('set', '11001', -1, 8, '1,2,3')], 'expect': [('4000', -1, 9, '"1_2_3"')]}},
    },
    'archive': {
        'description': 'an internal object and a data archive with one member; variants change archive fields',
        'rules': ['archives.data'],
        'records': [obj(20001, typ='8', hi='2147483647'), '16200|20100|Experiment archive|100|0|1|0|0',
                    '16201|0|20100|Member|20001|0|0|0'],
        'variants': {'size': {'ops': [('set', '16200', -1, 3, '200')], 'expect': [('4100', -1, 2, '200')]},
                     'decimals': {'ops': [('set', '16201', -1, 5, '2')], 'expect': [('4101', -1, 5, '"%0.2f"')]}},
    },
}


# --------------------------------------------------------------------------- body operations

def apply_ops(body, ops):
    body = list(body)
    for op in ops:
        if op[0] == 'add':
            body.insert(insert_at(body, op[1].split('|', 1)[0]), op[1])
        elif op[0] in ('set', 'remove'):
            idx = [i for i, l in enumerate(body) if l.split('|', 1)[0] == op[1]]
            if not idx:
                raise ValueError('no %s line to change' % op[1])
            i = idx[op[2]]
            if op[0] == 'remove':
                del body[i]
            else:
                f = body[i].split('|')
                while len(f) <= op[3]:
                    f.append('')
                f[op[3]] = op[4]
                body[i] = '|'.join(f)
        else:
            raise ValueError('unknown operation %r' % (op,))
    return body


def insert_at(body, code):
    """Index after the last line with a code <= code: Expert keeps records grouped and ordered by code."""
    at = 0
    for i, l in enumerate(body):
        c = l.split('|', 1)[0]
        if c.isdigit() and int(c) <= int(code):
            at = i + 1
    return at


def base_body(blank_body, records):
    body = list(blank_body)
    for line in records:
        body.insert(insert_at(body, line.split('|', 1)[0]), line)
    return body


# --------------------------------------------------------------------------- runtime comparison

def by_code(rows):
    out = {}
    for f in rows:
        out.setdefault(f[0], []).append(f)
    return out


def diff(base_rows, var_rows):
    """Runtime differences: per record code, changed fields of rows at the same position (same row count), or
    rows only in one of the two."""
    a, b = by_code(base_rows), by_code(var_rows)
    out = []
    for code in sorted(set(a) | set(b), key=lambda c: int(c) if c.isdigit() else 0):
        ra, rb = a.get(code, []), b.get(code, [])
        if len(ra) == len(rb):
            for n, (x, y) in enumerate(zip(ra, rb)):
                for k in range(max(len(x), len(y))):
                    vx = x[k] if k < len(x) else None
                    vy = y[k] if k < len(y) else None
                    if vx != vy:
                        out.append({'code': code, 'row': n, 'rows': len(ra), 'field': k, 'base': vx, 'variant': vy})
        else:
            sa, sb = ['|'.join(x) for x in ra], ['|'.join(y) for y in rb]
            out.append({'code': code, 'rows_base': len(ra), 'rows_variant': len(rb),
                        'only_base': [x for x in sa if x not in sb][:20], 'only_variant': [y for y in sb if y not in sa][:20]})
    return out


def judge(var_rows, expect):
    """confirmed / contradicted / observed: the expected values are looked up in the variant's runtime (so an
    expectation that equals the base value is confirmed too)."""
    if expect is None:
        return 'observed', None
    rows = by_code(var_rows)
    misses = []
    for code, row, field, value in expect:
        rr = rows.get(code, [])
        found = rr[row][field] if rr and -len(rr) <= row < len(rr) and len(rr[row]) > field else None
        if found != value:
            misses.append({'code': code, 'row': row, 'field': field, 'expected': value, 'found': found})
    return ('confirmed' if not misses else 'contradicted'), misses


def expectation(entry, name, variant, tables):
    if variant.get('expect') is not None:
        return variant['expect']
    spec = entry.get('expect_from_table')
    if spec and tables:
        table, code, field = spec
        t = int(name.rsplit('_', 1)[1])
        rt = tables[table].get(t)
        return None if rt is None else [(code, -1, field, str(rt))]
    return None


# --------------------------------------------------------------------------- running

class ExpertCompiler:
    """Compiles a body with the local Expert (expert_env.py), offline."""

    def __init__(self, home, blank_hs3):
        import expert_env
        import prg_to_hs3
        self.env, self.p2h = expert_env, prg_to_hs3
        self.home = pathlib.Path(home).expanduser().resolve()
        expert_env.load_folder(self.home)
        self.blank = pathlib.Path(blank_hs3)
        self.header = hs3_source.read(self.blank.read_bytes())[0]
        self.projects = self.blank.parent.parent

    def __call__(self, name, body):
        d, t = self.projects / name, self.projects / (name + '.hs3')
        if t.exists():
            t.unlink()
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(self.blank.with_suffix(''), d,
                        ignore=shutil.ignore_patterns('hsupload', 'backup', 'transfer.log', 'project-transfer.xml'))
        t.write_bytes(hs3_source.write(self.header, hs3_source.rename_body(body, name + '.hs3'), name + '.hs3'))
        out = d.parent / (name + '.hst')
        if out.exists():
            out.unlink()
        try:
            self.env.export_hst(self.home, str(t), str(out))
        except Exception as exc:
            return {'ok': False, 'error': str(exc)[:1500]}
        records = self.p2h.load_input(out)[0]
        out.unlink()
        return {'ok': True, 'rows': [self.p2h.prg_decode.split_record(l)[0] for l in records]}


def run(name, compiler, blank_body, version='4.4', only=None, tables=None, log=print):
    entry = LIBRARY[name]
    body = base_body(blank_body, entry['records'])
    t0 = time.time()
    base = compiler('exp_%s_base' % name, body)
    result = {'experiment': name, 'description': entry['description'], 'expert_version': version,
              'rules': entry['rules'], 'records': entry['records'], 'base_ok': base['ok'], 'variants': {}}
    if not base['ok']:
        result['base_error'] = base['error']
        log('base FAILED: %s' % base['error'][:200])
        return result
    for vname, v in entry['variants'].items():
        if only and vname != only:
            continue
        r = compiler('exp_%s_%s' % (name, vname), apply_ops(body, v['ops']))
        e = {'ops': [list(o) for o in v['ops']]}
        if not r['ok']:
            e.update({'verdict': 'not compiled', 'error': r['error'][:500]})
        else:
            changes = diff(base['rows'], r['rows'])
            verdict, misses = judge(r['rows'], expectation(entry, vname, v, tables))
            e.update({'verdict': verdict, 'changes': changes})
            if misses:
                e['misses'] = misses
        result['variants'][vname] = e
        log('%-28s %s' % (vname, e['verdict']))
    result['seconds'] = round(time.time() - t0)
    return result


def store(result):
    RESULTS.mkdir(parents=True, exist_ok=True)
    p = RESULTS / ('%s-%s.json' % (result['experiment'], result['expert_version']))
    old = json.loads(p.read_text('utf-8')) if p.exists() else None
    if old and set(result['variants']) != set(LIBRARY[result['experiment']]['variants']):
        old['variants'].update(result['variants'])          # a partial run (--only) updates its variants
        result = old
    p.write_text(json.dumps(result, indent=1, ensure_ascii=False) + '\n', 'utf-8')
    return p


def evidence():
    """rule id -> {confirmed, contradicted, observed, not compiled} counts over the stored results."""
    out = {}
    for p in sorted(RESULTS.glob('*.json')) if RESULTS.is_dir() else []:
        r = json.loads(p.read_text('utf-8'))
        for rule in r['rules']:
            c = out.setdefault(rule, {'confirmed': 0, 'contradicted': 0, 'observed': 0, 'not compiled': 0,
                                      'results': []})
            for v in r['variants'].values():
                c[v['verdict']] = c.get(v['verdict'], 0) + 1
            c['results'].append(p.name)
    return out


# --------------------------------------------------------------------------- self-test

class FakeCompiler:
    """Stand-in compiler for the self-test: objects -> 4000 (type mapped with the 4.4 table), aliases -> 4002,
    archives -> 4100/4101; datatype codes without a table entry fail like an Expert error."""

    def __init__(self, table):
        self.table = table

    def __call__(self, name, body):
        rows, ga = [], {}
        n = 0
        for l in body:
            f = l.split('|')
            if f[0] in ('11001', '11002'):
                n += 1
                if int(f[3]) not in self.table:
                    return {'ok': False, 'error': 'invalid datatype'}
                ga[f[1]] = f[14]
                rows.append(['4000', str(n), '1' if f[0] == '11002' else '2', str(self.table[int(f[3])]),
                             '"%s"' % f[14], '"%s"' % f[4], '"%s"' % f[5], '"%s"' % f[6], '"%s"' % f[7],
                             '"%s"' % f[8].replace(',', '_')])
            elif f[0] == '11004':
                rows.append(['4002', f[2], '"%s"' % ga[f[3]]])
            elif f[0] == '16200':
                rows.append(['4100', '1', f[3], f[4], f[6], f[7]])
            elif f[0] == '16201':
                rows.append(['4101', '1', '"%s"' % f[3], '"0"', '1', '"%%0.%sf"' % f[5], '0'])
        return {'ok': True, 'rows': rows}


def run_self_test():
    import mapping_profiles
    tables = mapping_profiles.get('4.4')['tables']
    blank = ['1001|x', '10002|0|5', '11001|5|System\\Start|0|0|0|1|0||A|A|||1||0|0|0|0|0|0|0|0', '99999|x.hs3']
    comp = FakeCompiler(tables['object_datatype'])
    quiet = lambda *a: None
    checks = []
    r = run('datatypes', comp, blank, tables=tables, log=quiet)
    v = r['variants']
    checks += [('known datatype codes confirmed by the table', all(v['type_%d' % t]['verdict'] == 'confirmed'
                                                                  for t in tables['object_datatype'])),
               ('unknown datatype codes do not compile', v['type_2']['verdict'] == 'not compiled')]
    wrong = FakeCompiler(dict(tables['object_datatype'], **{}))
    wrong.table[8] = 15
    r = run('datatypes', wrong, blank, tables=tables, log=quiet, only='type_8')
    checks.append(('a wrong table entry is contradicted', r['variants']['type_8']['verdict'] == 'contradicted'
                   and r['variants']['type_8']['misses'][0]['found'] == '15'))
    r = run('alias', comp, blank, tables=tables, log=quiet)
    checks.append(('added record found as a new runtime row', r['variants']['add_alias']['verdict'] == 'confirmed'))
    r = run('archive', comp, blank, tables=tables, log=quiet)
    checks.append(('field change mapped to the runtime field', r['variants']['size']['verdict'] == 'confirmed'
                   and r['variants']['decimals']['verdict'] == 'confirmed'))
    r = run('external_object_fields', comp, blank, tables=tables, log=quiet, only='field_14')
    ch = r['variants']['field_14']['changes']
    checks.append(('no expectation: the difference is observed', r['variants']['field_14']['verdict'] == 'observed'
                   and ch == [{'code': '4000', 'row': 1, 'rows': 2, 'field': 4, 'base': '"1/2/3"', 'variant': '"1/2/4"'}]))
    body = base_body(blank, ['11001|20001|a', '16200|1|x'])
    checks.append(('records added in code order', [l.split('|')[0] for l in body]
                   == ['1001', '10002', '11001', '11001', '16200', '99999']))
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--self-test', action='store_true')
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('list')
    r = sub.add_parser('run')
    r.add_argument('name', choices=sorted(LIBRARY))
    r.add_argument('--blank', required=True, help='HS3 of a blank project created by this Expert version')
    r.add_argument('--home', required=True, help='expert_env.py environment folder')
    r.add_argument('--version', default='4.4')
    r.add_argument('--only', help='run one variant')
    sub.add_parser('evidence')
    a = ap.parse_args(argv)
    if a.self_test:
        return run_self_test()
    if a.cmd == 'list':
        for k, e in LIBRARY.items():
            print('%-24s %2d variant(s)  rules: %-40s %s' % (k, len(e['variants']), ','.join(e['rules']), e['description']))
        return 0
    if a.cmd == 'run':
        import mapping_profiles
        tables = mapping_profiles.PROFILES.get(a.version, {}).get('tables')
        comp = ExpertCompiler(a.home, a.blank)
        res = run(a.name, comp, hs3_source.read(pathlib.Path(a.blank).read_bytes())[1], a.version, a.only, tables)
        print('stored', store(res))
        return 0
    if a.cmd == 'evidence':
        for rule, c in sorted(evidence().items()):
            print('%-28s confirmed %d, contradicted %d, observed %d, not compiled %d  (%s)'
                  % (rule, c['confirmed'], c['contradicted'], c['observed'], c['not compiled'], ', '.join(c['results'])))
        return 0
    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
