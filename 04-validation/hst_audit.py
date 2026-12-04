#!/usr/bin/env python3
"""HST audit v0.1.0 (experimental) - offline, read-only.

Compares a Gira Expert HST export with a reference: the program download of the original
device (PRG.DAT, see step 01) or another HST. Implements the method in AUDIT.md:

  * runtime records per type, as multisets, ignoring Expert's comments and trailing spaces
  * communication objects (4000) field by field, by ID and by group address
  * aliases (4002) as (owner group address, alias group address)
  * logic (6001-6005) as a circuit, independent of instance numbering
  * QuadClient functions and connections resolved to group addresses, registers, navigation
  * every archive member by content hash, with Expert's paths normalised
  * QuadClient login users by name, group and flags; passwords are compared, not reported

Usage:
    python3 hst_audit.py --self-test
    python3 hst_audit.py export.hst reference.prg_or_hst [-o audit.json] [--strict]

Requires prg_decode.py from ../02-decoding (or next to this file). Standard library only;
Python 3.8 or newer. The report describes YOUR installation: keep it local.
"""
import argparse
import collections
import hashlib
import importlib.util
import io
import itertools
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib

TOOL = 'hst_audit'
TOOL_VERSION = '0.1.0'
SCHEMA = 'gira-hst-audit'
SCHEMA_VERSION = 1

MAX_INPUT = 256 * 1024 * 1024
MAX_MEMBERS = 20000
MAX_MEMBER = 64 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024
MAX_PERMUTATION_CHECKS = 20000
LIST_LIMIT = 200                       # longest list of differences written per section

GENERATED = {'1005'}                  # export timestamp: always differs
LOGIC = ('6001', '6003', '6004', '6005')
HST_ONLY_EXPECTED = {'STAMM.DAT', 'VERSION.DAT', 'DATA.BEF', 'PUTEMERG.DAT'}
QUAD_PROJECT = 'OPT/QUAD/CLIENT/CLIENT_PROJECT.XML'
QUAD_USERS = 'OPT/QUAD/SYSTEM/USER_STAMM.TXT'


def _load_decoder():
    here = pathlib.Path(__file__).resolve().parent
    for candidate in (here / 'prg_decode.py', here.parent / '02-decoding' / 'prg_decode.py'):
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location('prg_decode', str(candidate))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    sys.exit('prg_decode.py not found next to this file or in ../02-decoding')


prg = _load_decoder()
DecodeError = prg.DecodeError
require = prg.require


# --------------------------------------------------------------------------- sources

def _read_member(zf, info, budget):
    require(not info.flag_bits & 0x1, 'encrypted archive member %r' % info.filename)
    require(info.file_size <= MAX_MEMBER, 'archive member %r is too large' % info.filename)
    out = bytearray()
    with zf.open(info) as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            out += chunk
            require(len(out) <= MAX_MEMBER, 'archive member %r inflates beyond the limit' % info.filename)
            budget[0] -= len(chunk)
            require(budget[0] >= 0, 'archive inflates beyond the total size limit')
    return bytes(out)


def normalise_member(name):
    """HST member path -> the key the program download uses, or None when the name is unsafe.

    dat/ico/D1024V/x and dat/bg/D1024V/x -> D1024V/X, dat/cl/opt/... -> OPT/...,
    dat/isdn/v3.isdn -> V3, top-level files keep their name. Keys are upper case.
    """
    parts = name.replace('\\', '/').split('/')
    if not parts or any(p in ('', '.', '..') for p in parts) or ':' in parts[0]:
        return None
    lower = [p.lower() for p in parts]
    if lower[0] == 'dat' and len(parts) > 2:
        if lower[1] in ('ico', 'bg', 'cl'):
            parts = parts[2:]
        elif lower[1] == 'isdn' and len(parts) == 3 and lower[2].endswith('.isdn'):
            parts = [parts[2][:-5]]
        else:
            parts = parts[1:]
    return '/'.join(parts).upper()


def read_hst(raw):
    """HST (ZIP with a nested hs.dat ZIP) -> (records, files, problems). Nothing is written."""
    problems = []
    budget = [MAX_TOTAL]
    try:
        outer = zipfile.ZipFile(io.BytesIO(raw))
        require(len(outer.infolist()) <= MAX_MEMBERS, 'too many archive members')
        names = {i.filename: i for i in outer.infolist()}
        require('hs.dat' in names, 'no hs.dat in the HST (not an Expert export?)')
        inner = zipfile.ZipFile(io.BytesIO(_read_member(outer, names['hs.dat'], budget)))
        infos = inner.infolist()
        require(len(infos) <= MAX_MEMBERS, 'too many members in hs.dat')
        files = collections.OrderedDict()
        for info in infos:
            if info.is_dir():
                continue
            key = normalise_member(info.filename)
            if key is None:
                problems.append({'kind': 'unsafe_member_name', 'name': info.filename})
                continue
            if key in files:
                problems.append({'kind': 'duplicate_member_after_normalisation', 'key': key})
                continue
            files[key] = _read_member(inner, info, budget)
    except DecodeError:
        raise
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, ValueError, EOFError, RuntimeError, OSError) as exc:
        # Damaged or unusual ZIP data: report, never crash.
        raise DecodeError('not a valid HST archive: %s: %s' % (type(exc).__name__, exc))
    require('STAMM.DAT' in files, 'no stamm.dat in hs.dat')
    # latin-1 maps every byte to one character, like the decoder does for PRG.DAT records.
    text = files['STAMM.DAT'].decode('latin1')
    records = [line for line in text.splitlines() if line[:1].isdigit()]
    return records, files, problems


def load_source(raw):
    """Bytes of a PRG.DAT or an HST -> dict with kind, records and files."""
    require(len(raw) <= MAX_INPUT, 'input too large')
    if raw[:4] == b'PK\x03\x04':
        records, files, problems = read_hst(raw)
        kind = 'hst'
    else:
        container, files, records = prg.read_container(raw)
        problems = []
        if not container['header_md5_ok']:
            problems.append({'kind': 'header_md5_mismatch'})
        if container['embedded_md5_failures']:
            problems.append({'kind': 'embedded_md5_failures', 'count': container['embedded_md5_failures']})
        kind = 'prg'
    return {'kind': kind, 'sha256': prg.sha256(raw), 'bytes': len(raw),
            'records': records, 'files': files, 'problems': problems}


# --------------------------------------------------------------------------- records

def strip_comment(line):
    """Remove an Expert comment (whitespace, then '#' outside quotes) and trailing spaces.

    Expert also comments formula lines (5012); their code is quoted, so a '#' inside it is kept.
    """
    quoted = False
    for pos, ch in enumerate(line):
        if ch == '"':
            quoted = not quoted
        elif ch == '#' and not quoted and pos > 0 and line[pos - 1] in ' \t':
            return line[:pos].rstrip()
    return line.rstrip()


def code_of(line):
    return line.split('|', 1)[0].strip()


def counter_diff(a, b, key=str):
    """Two Counters -> matched count and the elements only in each (bounded, sorted)."""
    only_a = sorted((a - b).elements(), key=key)
    only_b = sorted((b - a).elements(), key=key)
    return {'matched': sum((a & b).values()), 'only_reference': only_a[:LIST_LIMIT], 'only_export': only_b[:LIST_LIMIT],
            'only_reference_count': len(only_a), 'only_export_count': len(only_b)}


def compare_lines(ref, exp):
    by_type_ref, by_type_exp = collections.defaultdict(list), collections.defaultdict(list)
    for line in ref:
        by_type_ref[code_of(line)].append(line)
    for line in exp:
        by_type_exp[code_of(line)].append(line)
    types = sorted(set(by_type_ref) | set(by_type_exp), key=lambda t: (not t.isdigit(), int(t) if t.isdigit() else 0, t))
    counts, lines = {}, {}
    for t in types:
        a, b = by_type_ref.get(t, []), by_type_exp.get(t, [])
        counts[t] = {'reference': len(a), 'export': len(b), 'equal': len(a) == len(b)}
        if t in ('4000', '4002') + LOGIC:
            continue                                   # compared structurally below
        ca = collections.Counter(strip_comment(x) for x in a)
        cb = collections.Counter(strip_comment(x) for x in b)
        entry = {'equal': ca == cb, 'raw_equal': collections.Counter(a) == collections.Counter(b)}
        if t in GENERATED:
            entry['generated'] = True
        if ca != cb:
            entry.update(counter_diff(ca, cb))
        lines[t] = entry
    return counts, lines


def fields_of(lines):
    return [prg.split_record(strip_comment(x))[0] for x in lines]


def compare_objects(ref_rows, exp_rows):
    ro = {r[1].strip(): r for r in ref_rows if r[0] == '4000' and len(r) > 4}
    eo = {r[1].strip(): r for r in exp_rows if r[0] == '4000' and len(r) > 4}
    num = lambda k: int(k) if k.lstrip('-').isdigit() else 0
    common = sorted(set(ro) & set(eo), key=num)
    field_diffs = collections.defaultdict(list)
    identical = 0
    for k in common:
        a, b = ro[k], eo[k]
        if a == b:
            identical += 1
            continue
        for i in range(max(len(a), len(b))):
            x = a[i] if i < len(a) else None
            y = b[i] if i < len(b) else None
            if x != y:
                field_diffs[i].append({'id': k, 'group_address': prg.unquote(a[4]), 'reference': x, 'export': y})
    ga = lambda rows: collections.Counter(prg.unquote(r[4]) for r in rows.values() if prg.unquote(r[4]))
    by_ga = counter_diff(ga(ro), ga(eo))
    alias = lambda rows, objs: collections.Counter(
        (prg.unquote(objs[r[1].strip()][4]) if r[1].strip() in objs else '?' + r[1].strip(), prg.unquote(r[2]))
        for r in rows if r[0] == '4002' and len(r) > 2)
    return {
        'by_id': {'reference': len(ro), 'export': len(eo), 'identical': identical,
                  'only_reference': sorted(set(ro) - set(eo), key=num)[:LIST_LIMIT],
                  'only_export': sorted(set(eo) - set(ro), key=num)[:LIST_LIMIT],
                  'field_difference_counts': {str(i): len(v) for i, v in sorted(field_diffs.items())},
                  'field_differences': {str(i): v[:LIST_LIMIT] for i, v in sorted(field_diffs.items())}},
        'by_group_address': by_ga,
        'aliases': counter_diff(alias(ref_rows, ro), alias(exp_rows, eo), key=repr),
    }


# --------------------------------------------------------------------------- logic

def logic_graph(rows):
    module, key, attrs, edges = {}, {}, collections.defaultdict(list), []
    for r in rows:
        if r[0] not in LOGIC or len(r) < 3:
            continue
        i = r[1].strip()
        if r[0] == '6001' and len(r) >= 4:
            module[i], key[i] = r[2].strip(), r[3].strip()
        elif r[0] == '6003' and len(r) >= 7 and r[4].strip() == '3':
            edges.append((r[5].strip(), r[6].strip(), i, r[2].strip(), r[3].strip()))
        else:
            attrs[i].append((r[0],) + tuple(x.strip() for x in r[2:]))
    for i in list(attrs) + [e[0] for e in edges] + [e[2] for e in edges]:
        module.setdefault(i, None)                     # referenced but not declared
    return {'module': module, 'key': key, 'attrs': attrs, 'edges': edges}


def refine(graphs, rounds=None):
    """Colour refinement over several graphs with one shared palette (so colours are comparable)."""
    palette = {}

    def paint(sig):
        return palette.setdefault(sig, len(palette))
    colours = [{i: paint(('init', g['module'][i], tuple(sorted(g['attrs'][i])))) for i in g['module']} for g in graphs]
    rounds = rounds or max([len(g['module']) for g in graphs] + [1])
    for _ in range(rounds):
        new = []
        for g, col in zip(graphs, colours):
            ins, outs = collections.defaultdict(list), collections.defaultdict(list)
            for s, sp, d, dp, f in g['edges']:
                ins[d].append((col.get(s), sp, dp, f))
                outs[s].append((col.get(d), sp, dp, f))
            new.append({i: paint((col[i], tuple(sorted(ins[i])), tuple(sorted(outs[i])))) for i in g['module']})
        if all(len(set(n.values())) == len(set(c.values())) for n, c in zip(new, colours)):
            colours = new
            break
        colours = new
    return colours


def compare_logic(ref_rows, exp_rows):
    a, b = logic_graph(ref_rows), logic_graph(exp_rows)
    ca, cb = refine([a, b])
    classes_a, classes_b = collections.defaultdict(list), collections.defaultdict(list)
    for i, c in ca.items():
        classes_a[c].append(i)
    for i, c in cb.items():
        classes_b[c].append(i)
    out = {'instances': {'reference': len(a['module']), 'export': len(b['module'])},
           'links': {'reference': len(a['edges']), 'export': len(b['edges'])}}
    if {c: len(v) for c, v in classes_a.items()} != {c: len(v) for c, v in classes_b.items()}:
        unmatched = []
        for c in set(classes_a) | set(classes_b):
            if len(classes_a.get(c, [])) != len(classes_b.get(c, [])):
                unmatched.append({'reference_instances': sorted(classes_a.get(c, [])), 'export_instances': sorted(classes_b.get(c, [])),
                                  'module': a['module'].get((classes_a.get(c) or [None])[0]) or b['module'].get((classes_b.get(c) or [None])[0])})
        out['verdict'] = 'different'
        out['unmatched_classes'] = sorted(unmatched, key=repr)[:LIST_LIMIT]
        # Same instance number and module on both sides: show which bindings differ.
        changed = []
        for i in sorted(set(a['module']) & set(b['module'])):
            if a['module'][i] == b['module'][i] and ca[i] != cb[i] and \
                    any(i in u['reference_instances'] for u in unmatched) and any(i in u['export_instances'] for u in unmatched):
                ra, rb = collections.Counter(a['attrs'][i]), collections.Counter(b['attrs'][i])
                changed.append({'instance': i, 'module': a['module'][i],
                                'only_reference': ['|'.join(x) for x in sorted((ra - rb).elements())],
                                'only_export': ['|'.join(x) for x in sorted((rb - ra).elements())]})
        out['same_number_binding_differences'] = changed[:LIST_LIMIT]
        return out

    fixed = {v[0]: classes_b[c][0] for c, v in classes_a.items() if len(v) == 1}
    ambiguous = [(sorted(v), sorted(classes_b[c])) for c, v in classes_a.items() if len(v) > 1]
    edges_b = collections.Counter(b['edges'])

    def exact(mapping):
        for i, j in mapping.items():
            if a['module'][i] != b['module'][j] or sorted(a['attrs'][i]) != sorted(b['attrs'][j]):
                return False
        mapped = collections.Counter((mapping.get(s), sp, mapping.get(d), dp, f) for s, sp, d, dp, f in a['edges'])
        return mapped == edges_b

    checks = [0]

    def search(k, mapping):
        if k == len(ambiguous):
            checks[0] += 1
            return dict(mapping) if exact(mapping) else None
        src, dst = ambiguous[k]
        for perm in itertools.permutations(dst):
            if checks[0] >= MAX_PERMUTATION_CHECKS:
                return None
            trial = dict(mapping)
            trial.update(zip(src, perm))
            found = search(k + 1, trial)
            if found:
                return found
        return None

    mapping = search(0, fixed)
    if mapping is None:
        out['verdict'] = 'undetermined' if checks[0] >= MAX_PERMUTATION_CHECKS else 'different'
        out['symmetric_classes'] = [len(s) for s, _ in ambiguous]
        return out
    key_diffs = [{'reference_instance': i, 'export_instance': j, 'module': a['module'][i],
                  'reference_key': a['key'].get(i), 'export_key': b['key'].get(j)}
                 for i, j in sorted(mapping.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0)
                 if a['key'].get(i) != b['key'].get(j)]
    out.update({
        'verdict': 'isomorphic',
        'renumbered_instances': sum(i != j for i, j in mapping.items()),
        'symmetric_classes': [len(s) for s, _ in ambiguous],
        # 6001 field 3 does not follow the renumbering for imported modules (see AUDIT.md); reported, not judged.
        'instance_key_differences': key_diffs[:LIST_LIMIT],
        'instance_key_difference_count': len(key_diffs),
    })
    return out


# --------------------------------------------------------------------------- QuadClient

def quad_view(src):
    problems = []
    rec = prg.decode_records([strip_comment(x) for x in src['records']], problems)
    try:
        quad = prg.decode_quadclient(src['files'], rec['objects'], problems)
    except DecodeError as exc:
        return {'error': str(exc)}
    return quad


def nav_lines(data, tag):
    root = prg.parse_xml(data)
    el = root.find(tag)
    if el is None:
        return []
    return [e.tag + ' ' + ' '.join('%s=%s' % kv for kv in sorted(e.attrib.items())) for e in el.iter() if e is not el]


def compare_quad(ref, exp):
    qa, qb = quad_view(ref), quad_view(exp)
    if not qa or not qb or 'error' in qa or 'error' in qb:
        return {'reference_present': bool(qa), 'export_present': bool(qb),
                'error': (qa or {}).get('error') or (qb or {}).get('error')}

    def target(link):
        if link.get('quad_id') is None:
            return 'unconnected'
        if link['group_address']:
            return link['group_address']
        return 'internal:%s' % link['object_id'] if link['object_id'] is not None else 'unresolved'

    def links(q):
        return collections.Counter((f['name'], f['template'], l['slot'], target(l)) for f in q['functions'] for l in f['connections'])

    def funcs(q):
        return collections.Counter((f['name'], f['template']) for f in q['functions'])

    def params(q):
        return collections.Counter((f['name'], f['template'], p['parameter'], p['value']) for f in q['functions'] for p in f['parameters'])

    nav = {}
    for tag in ('menu', 'rooms', 'device_groups', 'header'):
        la, lb = nav_lines(ref['files'][QUAD_PROJECT], tag), nav_lines(exp['files'][QUAD_PROJECT], tag)
        entry = counter_diff(collections.Counter(la), collections.Counter(lb))
        entry.update({'reference': len(la), 'export': len(lb), 'same_order': la == lb})
        nav[tag] = entry
    return {
        'functions': dict(counter_diff(funcs(qa), funcs(qb), key=repr), reference=len(qa['functions']), export=len(qb['functions'])),
        'connections': dict(counter_diff(links(qa), links(qb), key=repr),
                            reference=sum(links(qa).values()), export=sum(links(qb).values())),
        'parameters': counter_diff(params(qa), params(qb), key=repr),
        'registers': {k: {'reference': qa['registers'][k], 'export': qb['registers'][k]}
                      for k in ('tags', 'translations', 'rights', 'sets_equal')},
        'unmapped_connections': {'reference': qa['summary']['unmapped_connections'], 'export': qb['summary']['unmapped_connections']},
        'users': compare_users(qa.get('users', []), qb.get('users', [])),
        'navigation': nav,
    }


def compare_users(ua, ub):
    """QuadClient login users by name. Passwords are compared, not copied into the report."""
    a = {u['name']: u for u in ua}
    b = {u['name']: u for u in ub}
    fields = ('usergroups', 'superuser', 'rsy', 'rsu', 'rno')
    changed = []
    for name in sorted(set(a) & set(b)):
        diff = {f: {'reference': a[name][f], 'export': b[name][f]} for f in fields if a[name][f] != b[name][f]}
        if a[name]['password'] != b[name]['password']:
            diff['password'] = 'differs'
        if diff:
            changed.append({'name': name, 'differences': diff})
    return {'reference': len(ua), 'export': len(ub), 'only_reference': sorted(set(a) - set(b)),
            'only_export': sorted(set(b) - set(a)), 'changed': changed}


# --------------------------------------------------------------------------- archive

def compare_members(ref, exp):
    fa, fb = ref['files'], exp['files']
    # stamm.dat is compared record by record above; Expert rewrites its comments and numbering.
    shared = sorted((set(fa) & set(fb)) - {'STAMM.DAT'})
    only_exp = sorted(set(fb) - set(fa))
    expected = HST_ONLY_EXPECTED if ref['kind'] == 'prg' and exp['kind'] == 'hst' else set()
    users = None
    if QUAD_USERS in fa or QUAD_USERS in fb:
        # Byte comparison of the whole file; per-user differences are under quadclient.users.
        users = {'reference_present': QUAD_USERS in fa, 'export_present': QUAD_USERS in fb,
                 'equal': fa.get(QUAD_USERS) == fb.get(QUAD_USERS)}
    different = [k for k in shared if fa[k] != fb[k]]
    return {
        'reference': len(fa), 'export': len(fb), 'shared': len(shared),
        'shared_identical': len(shared) - len(different),
        'shared_different': different[:LIST_LIMIT],
        'only_reference': sorted(set(fa) - set(fb))[:LIST_LIMIT],
        'only_export_expected': [k for k in only_exp if k in expected],
        'only_export': [k for k in only_exp if k not in expected][:LIST_LIMIT],
        'quadclient_users_file': users,
    }


# --------------------------------------------------------------------------- report

def audit(export_raw, reference_raw):
    exp, ref = load_source(export_raw), load_source(reference_raw)
    counts, lines = compare_lines(ref['records'], exp['records'])
    rr, er = fields_of(ref['records']), fields_of(exp['records'])
    report = {
        'schema': SCHEMA, 'schema_version': SCHEMA_VERSION, 'tool': TOOL, 'tool_version': TOOL_VERSION,
        'sources': {side: {'kind': s['kind'], 'sha256': s['sha256'], 'bytes': s['bytes'], 'records': len(s['records']),
                           'members': len(s['files']), 'problems': s['problems']}
                    for side, s in (('export', exp), ('reference', ref))},
        'record_type_counts': counts,
        'record_lines': lines,
        'objects': compare_objects(rr, er),
        'logic': compare_logic(rr, er),
        'quadclient': compare_quad(ref, exp),
        'archive_members': compare_members(ref, exp),
    }
    report['findings'] = findings(report)
    report['note'] = ('Read-only structural comparison. Matching structures are not proof of runtime equivalence; '
                      'see AUDIT.md for the confirmation on the device.')
    return report


def findings(r):
    """Short list of every difference category, for a quick read and for --strict."""
    out = []
    for t, c in r['record_type_counts'].items():
        if t in GENERATED:
            continue
        e = r['record_lines'].get(t)
        if e is not None and not e['equal']:
            out.append('record type %s: %d/%d lines; %d only in reference, %d only in export'
                       % (t, c['reference'], c['export'], e['only_reference_count'], e['only_export_count']))
        elif not c['equal']:
            out.append('record type %s: %d in reference, %d in export' % (t, c['reference'], c['export']))
    o = r['objects']
    if o['by_id']['only_reference'] or o['by_id']['only_export'] or o['by_id']['field_difference_counts']:
        out.append('objects (4000): %d only in reference, %d only in export, differing fields %s'
                   % (len(o['by_id']['only_reference']), len(o['by_id']['only_export']), o['by_id']['field_difference_counts']))
    if o['aliases']['only_reference_count'] or o['aliases']['only_export_count']:
        out.append('aliases (4002): %d only in reference, %d only in export'
                   % (o['aliases']['only_reference_count'], o['aliases']['only_export_count']))
    lg = r['logic']
    if lg['verdict'] != 'isomorphic':
        detail = ''
        if lg.get('unmatched_classes'):
            refs = sum(len(u['reference_instances']) for u in lg['unmatched_classes'])
            exps = sum(len(u['export_instances']) for u in lg['unmatched_classes'])
            detail = ' (%d reference and %d export instance(s) without an equivalent; see logic.unmatched_classes)' % (refs, exps)
        out.append('logic: %s%s' % (lg['verdict'], detail))
    q = r['quadclient']
    if 'functions' in q:
        for part in ('functions', 'connections', 'parameters'):
            if q[part]['only_reference_count'] or q[part]['only_export_count']:
                out.append('QuadClient %s: %d only in reference, %d only in export'
                           % (part, q[part]['only_reference_count'], q[part]['only_export_count']))
        us = q['users']
        if us['only_reference'] or us['only_export'] or us['changed']:
            out.append('QuadClient users: %d only in reference, %d only in export, %d changed'
                       % (len(us['only_reference']), len(us['only_export']), len(us['changed'])))
        for k, v in q['registers'].items():
            if v['reference'] != v['export']:
                out.append('QuadClient register %s: %s -> %s' % (k, v['reference'], v['export']))
        for tag, n in q['navigation'].items():
            if n['only_reference_count'] or n['only_export_count']:
                out.append('QuadClient navigation %s: %d element(s) only in reference, %d only in export'
                           % (tag, n['only_reference_count'], n['only_export_count']))
    elif q.get('reference_present') != q.get('export_present') or q.get('error'):
        out.append('QuadClient: %s' % (q.get('error') or 'present on one side only'))
    m = r['archive_members']
    if m['shared_different'] or m['only_reference'] or m['only_export']:
        out.append('archive members: %d differ, %d only in reference, %d unexpected only in export'
                   % (len(m['shared_different']), len(m['only_reference']), len(m['only_export'])))
    if m['quadclient_users_file'] and not m['quadclient_users_file']['equal']:
        out.append('QuadClient users file differs (login users; compare in Expert/QuadConfig)')
    for side in ('export', 'reference'):
        if r['sources'][side]['problems']:
            out.append('%s: %d problem(s) reading the source' % (side, len(r['sources'][side]['problems'])))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description='Offline, read-only audit of an Expert HST export (experimental).')
    parser.add_argument('export', nargs='?', help='HST exported by Gira Expert')
    parser.add_argument('reference', nargs='?', help='PRG.DAT of the original device, or another HST')
    parser.add_argument('-o', '--output', help='write the JSON report to this new file')
    parser.add_argument('--strict', action='store_true', help='exit with status 2 when any difference is found')
    parser.add_argument('--self-test', action='store_true', help='run the offline tests and exit')
    args = parser.parse_args(argv)
    if args.self_test:
        return run_self_test()
    if not (args.export and args.reference):
        parser.error('an export and a reference are required (or --self-test)')
    if args.output:
        out = pathlib.Path(args.output).resolve()
        if out in (pathlib.Path(args.export).resolve(), pathlib.Path(args.reference).resolve()):
            parser.error('refusing to overwrite an input file')
    try:
        report = audit(pathlib.Path(args.export).read_bytes(), pathlib.Path(args.reference).read_bytes())
        if args.output:
            prg.write_new(args.output, json.dumps(report, ensure_ascii=False, indent=1) + '\n')
    except (DecodeError, OSError) as exc:
        print('ERROR: %s' % exc, file=sys.stderr)
        return 1
    print('logic: %s' % report['logic']['verdict'])
    if report['findings']:
        print('%d difference(s):' % len(report['findings']))
        for line in report['findings']:
            print('  - ' + line)
    else:
        print('No differences found (besides the export timestamp).')
    if not args.output:
        print('No report written. Use -o audit.json to save the details.')
    return 2 if args.strict and report['findings'] else 0


# --------------------------------------------------------------------------- self-test

def build_hst(records, files, comments=True, extra=None):
    """Synthetic HST in Expert's layout, from PRG-style records and embedded files (test fixture)."""
    lines = ['# Stammdaten (synthetic)']
    for r in records:
        if comments and r.startswith('5002|'):
            r = r + '      # input'
        lines.append(r)
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('stamm.dat', '\r\n'.join(lines).encode('latin1'))
        z.writestr('version.dat', b'synthetic')
        for name, data in files.items():
            up = name.upper()
            if up.startswith('D1024V/'):
                path = 'dat/ico/' + name.lower()
            elif up.startswith('V') and '/' not in up:
                path = 'dat/isdn/' + name.lower() + '.isdn'
            else:
                path = 'dat/cl/' + name.lower()
            z.writestr(path, data)
        for path, data in (extra or {}).items():
            z.writestr(path, data)
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('info.dat', b'synthetic')
        z.writestr('hs.dat', inner.getvalue())
    return outer.getvalue()


def renumber_logic(records, mapping):
    """Renumber logic instances like Expert does on each compilation (test helper)."""
    out = []
    for r in records:
        f = r.split('|')
        if f[0] in LOGIC:
            f[1] = mapping.get(f[1], f[1])
            if f[0] == '6003' and len(f) >= 7 and f[4] == '3':
                f[5] = mapping.get(f[5], f[5])
        out.append('|'.join(f))
    return out


def run_self_test():
    import os
    import tempfile
    import unittest

    base = list(prg.SAMPLE_RECORDS) + [
        '6001|2|9001|2|0', '6003|2|1|0|3|1|1', '6003|2|2|0|1|"7"', '6004|2|1|3',
        '6001|3|9001|3|0', '6003|3|1|0|2|2', '6003|3|2|0|1|"5"', '6004|3|1|3',
    ]
    files = dict(prg.SAMPLE_FILES)
    files.update({'V0': b'voice', 'D1024V/BG.JPEG': b'background'})

    def pair(records=None, hst_records=None, hst_files=None, **kw):
        ref = prg.build_prg(records or base, files)
        exp = build_hst(hst_records if hst_records is not None else (records or base), hst_files or files, **kw)
        return audit(exp, ref)

    class Tests(unittest.TestCase):
        def test_identical_export_has_no_findings(self):
            r = pair()
            self.assertEqual(r['findings'], [])
            self.assertEqual(r['logic']['verdict'], 'isomorphic')
            self.assertTrue(r['record_lines']['1005']['equal'])
            self.assertTrue(r['record_lines']['5002']['equal'])
            self.assertFalse(r['record_lines']['5002']['raw_equal'])     # only Expert's comment differs
            m = r['archive_members']
            self.assertEqual((m['only_reference'], m['only_export'], m['shared_different']), ([], [], []))
            self.assertEqual(m['only_export_expected'], ['STAMM.DAT', 'VERSION.DAT'])
            self.assertTrue(m['quadclient_users_file']['equal'])

        def test_member_normalisation(self):
            self.assertEqual(normalise_member('dat/ico/D1024V/a.gif'), 'D1024V/A.GIF')
            self.assertEqual(normalise_member('dat/bg/D1024V/b.jpeg'), 'D1024V/B.JPEG')
            self.assertEqual(normalise_member('dat/cl/opt/quad/x.txt'), 'OPT/QUAD/X.TXT')
            self.assertEqual(normalise_member('dat/isdn/vPin.isdn'), 'VPIN')
            self.assertEqual(normalise_member('stamm.dat'), 'STAMM.DAT')
            self.assertIsNone(normalise_member('../x'))
            self.assertIsNone(normalise_member('C:/x'))

        def test_renumbered_logic_is_isomorphic(self):
            hst = renumber_logic(base, {'1': '30', '2': '10', '3': '20'})
            r = pair(hst_records=hst)
            self.assertEqual(r['logic']['verdict'], 'isomorphic')
            self.assertEqual(r['logic']['renumbered_instances'], 3)
            self.assertEqual(r['findings'], [])

        def test_changed_logic_is_detected(self):
            hst = [x.replace('6003|2|2|0|1|"7"', '6003|2|2|0|1|"8"') for x in base]
            self.assertEqual(pair(hst_records=hst)['logic']['verdict'], 'different')
            hst = [x for x in base if x != '6003|2|1|0|3|1|1']
            self.assertEqual(pair(hst_records=hst)['logic']['verdict'], 'different')

        def test_changed_binding_on_unlinked_instance(self):
            # Regression for logic_isomorphism_check v0.1: an instance without links and with a changed
            # object binding was dropped from the mapping and the circuit was still called isomorphic.
            hst = [x.replace('6003|3|1|0|2|2', '6003|3|1|0|2|1') for x in base]
            lg = pair(hst_records=hst)['logic']
            self.assertEqual(lg['verdict'], 'different')
            self.assertEqual(lg['same_number_binding_differences'],
                             [{'instance': '3', 'module': '9001', 'only_reference': ['6003|1|0|2|2'], 'only_export': ['6003|1|0|2|1']}])

        def test_symmetric_blocks(self):
            twins = base + ['6001|4|9001|4|0', '6003|4|1|0|1|"9"', '6001|5|9001|5|0', '6003|5|1|0|1|"9"']
            hst = renumber_logic(twins, {'4': '5', '5': '4'})
            r = pair(records=twins, hst_records=hst)
            self.assertEqual(r['logic']['verdict'], 'isomorphic')
            self.assertIn(2, r['logic']['symmetric_classes'])

        def test_instance_key_reported_not_judged(self):
            hst = [x.replace('6001|2|9001|2|0', '6001|2|9001|7|0') for x in base]
            r = pair(hst_records=hst)
            self.assertEqual(r['logic']['verdict'], 'isomorphic')
            self.assertEqual(r['logic']['instance_key_difference_count'], 1)

        def test_object_alias_and_line_differences(self):
            hst = [x.replace('"1/2/1"', '"1/2/2"').replace('4002|1|"1/1/9"', '4002|1|"1/1/8"') for x in base]
            hst = [x for x in hst if not x.startswith('8999')] + ['8999|other|record']
            r = pair(hst_records=hst)
            self.assertEqual(r['objects']['by_id']['field_difference_counts'], {'4': 1})
            self.assertEqual(r['objects']['aliases']['only_export'], [('1/1/1', '1/1/8')])
            self.assertEqual(r['record_lines']['8999']['only_export'], ['8999|other|record'])
            text = ' '.join(r['findings'])
            for word in ('objects (4000)', 'aliases (4002)', 'record type 8999', 'QuadClient connections'):
                self.assertIn(word, text)

        def test_quadclient_and_users(self):
            changed = dict(files)
            changed[prg.QUAD_FILES['users']] = b'"admin"|"other-pw"|5|1|0|0|0\r\n"probe"|"x"|1|0|0|0|0\r\n'
            changed[prg.QUAD_FILES['project']] = files[prg.QUAD_FILES['project']].replace(b'txt="Room A"', b'txt="Room B"')
            r = pair(hst_files=changed)
            self.assertFalse(r['archive_members']['quadclient_users_file']['equal'])
            self.assertEqual(r['quadclient']['navigation']['rooms']['only_export_count'], 1)
            dump = json.dumps(r)
            self.assertNotIn('other-pw', dump)                     # passwords compared, not reported
            self.assertNotIn('secret-pw', dump)
            u = r['quadclient']['users']
            self.assertEqual((u['only_reference'], u['only_export']), (['guest'], ['probe']))
            self.assertEqual(u['changed'], [{'name': 'admin', 'differences': {'password': 'differs'}}])
            self.assertIn('QuadClient users: 1 only in reference, 1 only in export, 1 changed', r['findings'])
            self.assertIn('QuadClient users file differs (login users; compare in Expert/QuadConfig)', r['findings'])

        def test_missing_and_extra_members(self):
            fewer = {k: v for k, v in files.items() if k != 'V0'}
            r = pair(hst_files=fewer, extra={'data.bef': b'x', 'dat/new/file.bin': b'y'})
            m = r['archive_members']
            self.assertEqual(m['only_reference'], ['V0'])
            self.assertEqual(m['only_export'], ['NEW/FILE.BIN'])
            self.assertIn('DATA.BEF', m['only_export_expected'])

        def test_comment_rules(self):
            self.assertEqual(strip_comment('5002|9001|1|0      # Eingang'), '5002|9001|1|0')
            self.assertEqual(strip_comment('8131|1|"a # b"'), '8131|1|"a # b"')
            self.assertEqual(strip_comment('5012|1|"x # y"|1 # Formel'), '5012|1|"x # y"|1')
            self.assertEqual(strip_comment('8131|1|a#b'), '8131|1|a#b')
            self.assertEqual(strip_comment('4000|1|  '), '4000|1|')

        def test_hst_against_hst(self):
            a = build_hst(base, files)
            b = build_hst(renumber_logic(base, {'1': '9'}), files, comments=False)
            r = audit(a, b)
            self.assertEqual(r['findings'], [])
            self.assertEqual(r['archive_members']['only_export_expected'], [])

        def test_bad_inputs(self):
            with self.assertRaises(DecodeError):
                audit(b'PK\x03\x04 not a zip', prg.build_prg(base, files))
            outer = io.BytesIO()
            with zipfile.ZipFile(outer, 'w') as z:
                z.writestr('info.dat', b'x')
            with self.assertRaises(DecodeError):
                audit(outer.getvalue(), prg.build_prg(base, files))

        def test_cli(self):
            with tempfile.TemporaryDirectory() as tmp:
                ref, exp, out = (os.path.join(tmp, n) for n in ('prg.dat', 'x.hst', 'a.json'))
                with open(ref, 'wb') as fh:
                    fh.write(prg.build_prg(base, files))
                with open(exp, 'wb') as fh:
                    fh.write(build_hst([x.replace('"1/2/1"', '"1/2/2"') for x in base], files))
                self.assertEqual(main([exp, ref, '-o', out]), 0)
                with open(out, encoding='utf-8') as fh:
                    self.assertEqual(json.load(fh)['schema'], SCHEMA)
                self.assertEqual(main([exp, ref, '--strict']), 2)
                self.assertEqual(main([exp, ref, '-o', out]), 1)      # never overwrites
                self.assertEqual(main([exp, exp, '--strict']), 0)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
