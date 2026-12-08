#!/usr/bin/env python3
"""HST audit v0.3.0 (experimental) - offline, read-only.

Compares a Gira Expert HST export with a reference: the program download of the original
device (PRG.DAT, see step 01) or another HST. Implements the method in AUDIT.md:

  * runtime records per type, as multisets, ignoring Expert's comments and trailing spaces;
    logic formulas (5012) also in their order within each module
  * communication objects (4000) field by field, by ID and by group address; duplicate IDs reported
  * aliases (4002) as (owner group address, alias group address)
  * logic (6001-6005) as a circuit, independent of instance numbering, with every field; duplicate
    instance IDs make the comparison undetermined
  * QuadClient functions matched by their whole content (connections, parameters), registers,
    navigation (elements and order)
  * every archive member by content hash, with Expert's paths normalised
  * QuadClient login users by name, group and flags; passwords are compared, not reported
  * every decoder diagnostic of both sources
Lines of the record types in prg_decode.SENSITIVE_RECORDS are counted and compared, never copied
into the report.

Usage:
    python3 hst_audit.py --self-test
    python3 hst_audit.py export.hst reference.prg_or_hst [-o audit.json] [--strict [--ignore-unjudged]]
    python3 hst_audit.py --migration export.hst reference.prg_or_hst [--reference-source P.hs3]
                         [--export-source P.hs4] [--export-quad QUAD] [-o audit.json] [--strict]
                                                                             (across Expert versions)

Exit status: 0 done (no differences, or differences without --strict); 1 error (unreadable input,
output exists, ...); 2 with --strict, at least one judged difference (report "findings"); 3 with
--strict, no judged difference but at least one unjudged one (report "unjudged_findings", for
example a 6001 instance key). --ignore-unjudged turns 3 into 0.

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
TOOL_VERSION = '0.3.0'
SCHEMA = 'gira-hst-audit'
SCHEMA_VERSION = 1

MAX_INPUT = 256 * 1024 * 1024
MAX_MEMBERS = 20000
MAX_MEMBER = 64 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024
MAX_PERMUTATION_CHECKS = 20000
LIST_LIMIT = 200                       # longest list of examples written per section; counts are never truncated

GENERATED = {'1005'}                  # export timestamp: always differs
LOGIC = ('6001', '6003', '6004', '6005')
FORMULA = '5012'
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


# Expert 4.13 (firmware 207) writes the program as one flat archive: the members of the former hs.dat lie under
# "project/", each record file has a "<name>.hash" member (SHA-256, hex, then two spaces and the file name), and the
# password records are in their own files (stammpw.dat, putemergpw.dat). Expert 4.4 (firmware 145) nests hs.dat.
FLAT_PREFIX = 'project/'
PASSWORD_FILES = ('STAMMPW.DAT',)


def hst_layout(names):
    """'nested' (outer ZIP with hs.dat), 'flat' (members under project/) or None."""
    if 'hs.dat' in names:
        return 'nested'
    if FLAT_PREFIX + 'stamm.dat' in names:
        return 'flat'
    return None


def read_hst(raw):
    """HST (ZIP with a nested hs.dat ZIP, or the flat layout of Expert 4.13) -> (records, files, problems).
    Nothing is written."""
    problems = []
    budget = [MAX_TOTAL]
    try:
        outer = zipfile.ZipFile(io.BytesIO(raw))
        require(len(outer.infolist()) <= MAX_MEMBERS, 'too many archive members')
        names = {i.filename: i for i in outer.infolist()}
        # Two members with one name: which one a reader uses depends on the reader. Refused, not guessed.
        require(len(names) == len(outer.infolist()), 'duplicate member name in the HST archive')
        layout = hst_layout(names)
        require(layout is not None, 'no hs.dat and no project/stamm.dat in the HST (not an Expert export?)')
        if layout == 'nested':
            inner = zipfile.ZipFile(io.BytesIO(_read_member(outer, names['hs.dat'], budget)))
            infos = inner.infolist()
            require(len(infos) <= MAX_MEMBERS, 'too many members in hs.dat')
            require(len({i.filename for i in infos}) == len(infos), 'duplicate member name in hs.dat')
        else:
            inner = outer
            infos = [i for i in outer.infolist() if i.filename.startswith(FLAT_PREFIX)]
        files = collections.OrderedDict()
        hashes = {}
        for info in infos:
            if info.is_dir():
                continue
            name = info.filename[len(FLAT_PREFIX):] if layout == 'flat' else info.filename
            if layout == 'flat' and name.lower().endswith('.hash'):
                hashes[name[:-5]] = _read_member(inner, info, budget)
                continue
            key = normalise_member(name)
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
    for name, value in sorted(hashes.items()):
        want = value.decode('latin1').split()[:1]
        got = files.get(normalise_member(name) or '')
        if got is None:
            problems.append({'kind': 'hash_without_file', 'name': name})
        elif want != [hashlib.sha256(got).hexdigest()]:
            problems.append({'kind': 'hash_mismatch', 'name': name})
    # latin-1 maps every byte to one character, like the decoder does for PRG.DAT records.
    text = files['STAMM.DAT'].decode('latin1')
    # Expert 4.13 keeps the password records apart; they belong to the same program.
    text += ''.join('\r\n' + files[k].decode('latin1') for k in PASSWORD_FILES if k in files)
    records = []
    for number, line in enumerate(text.splitlines(), 1):
        if line[:1].isdigit():
            records.append(line)
        elif line.strip() and not line.lstrip().startswith('#'):
            # Neither a record nor a comment: reported (by line number only; the content may be private).
            problems.append({'kind': 'stamm_line_not_a_record', 'line': number})
    return records, files, problems


def load_source(raw):
    """Bytes of a PRG.DAT or an HST -> dict with kind, records, files, decoder view and all problems."""
    require(len(raw) <= MAX_INPUT, 'input too large')
    if raw[:4] == b'PK\x03\x04':
        records, files, problems = read_hst(raw)
        prg.check_records(records)
        kind = 'hst'
    else:
        container, files, records = prg.read_container(raw)
        problems = []
        if not container['header_md5_ok']:
            problems.append({'kind': 'header_md5_mismatch'})
        if container['embedded_md5_failures']:
            problems.append({'kind': 'embedded_md5_failures', 'count': container['embedded_md5_failures']})
        kind = 'prg'
    # Every decoder diagnostic (duplicate IDs, dangling references, malformed registers, unparsed lines,
    # an unreadable QuadClient project, ...) becomes a problem of this source and a finding.
    _rec, quad, decoder_problems = prg.diagnostics([strip_comment(x) for x in records], files)
    quad_error = next((x['error'] for x in decoder_problems if x['kind'] == 'quadclient_unreadable'), None)
    problems.extend(dict(x, origin='decoder') for x in decoder_problems)
    return {'kind': kind, 'sha256': prg.sha256(raw), 'bytes': len(raw),
            'records': records, 'files': files, 'problems': problems,
            'quad': quad, 'quad_error': quad_error}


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
            if t in prg.SENSITIVE_RECORDS:
                # Credentials and addresses: counts only, the lines stay out of the report.
                entry.update({'only_reference': [], 'only_export': [], 'lines_withheld': prg.SENSITIVE_RECORDS[t]})
        if t == FORMULA:
            entry.update(compare_formula_order(a, b))
        lines[t] = entry
    return counts, lines


def formula_sequences(lines):
    """5012 lines -> {module ID: [formula lines in file order]} (comments stripped)."""
    out = collections.OrderedDict()
    for line in lines:
        text = strip_comment(line)
        fields = prg.split_record(text)[0]
        out.setdefault(fields[1].strip() if len(fields) > 1 else '', []).append(text)
    return out


def compare_formula_order(ref, exp):
    """Formulas of a module run in their written order, so the same formulas in another order differ."""
    sa, sb = formula_sequences(ref), formula_sequences(exp)
    differences = []
    for m in sorted(set(sa) & set(sb), key=lambda k: (not k.isdigit(), int(k) if k.isdigit() else 0, k)):
        a, b = sa[m], sb[m]
        if a != b and collections.Counter(a) == collections.Counter(b):
            first = next(i for i, (x, y) in enumerate(zip(a, b)) if x != y)
            differences.append({'module': m, 'formulas': len(a), 'first_different_position': first})
    return {'same_order': not differences, 'order_difference_count': len(differences),
            'order_differences': differences[:LIST_LIMIT]}


def fields_of(lines):
    return [prg.split_record(strip_comment(x))[0] for x in lines]


def index_by_id(rows, code, min_fields):
    """Rows of one record type -> ({id: first row}, sorted IDs that occur more than once).

    The first occurrence is kept, as the decoder does; duplicates are reported so that a comparison by
    ID never silently picks one of two different rows.
    """
    first, seen = collections.OrderedDict(), collections.Counter()
    for r in rows:
        if r[0] == code and len(r) > min_fields:
            k = r[1].strip()
            seen[k] += 1
            first.setdefault(k, r)
    num = lambda k: int(k) if k.lstrip('-').isdigit() else 0
    return first, sorted((k for k, n in seen.items() if n > 1), key=num)


def compare_objects(ref_rows, exp_rows):
    ro, dup_ref = index_by_id(ref_rows, '4000', 4)
    eo, dup_exp = index_by_id(exp_rows, '4000', 4)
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
    # All 4000 rows, duplicates included, so that a duplicated object also shows up here.
    ga = lambda rows: collections.Counter(prg.unquote(r[4]) for r in rows
                                          if r[0] == '4000' and len(r) > 4 and prg.unquote(r[4]))
    by_ga = counter_diff(ga(ref_rows), ga(exp_rows))
    only_ref = sorted(set(ro) - set(eo), key=num)
    only_exp = sorted(set(eo) - set(ro), key=num)
    alias = lambda rows, objs: collections.Counter(
        (prg.unquote(objs[r[1].strip()][4]) if r[1].strip() in objs else '?' + r[1].strip(), prg.unquote(r[2]))
        for r in rows if r[0] == '4002' and len(r) > 2)
    return {
        'by_id': {'reference': len(ro), 'export': len(eo), 'identical': identical,
                  'only_reference': only_ref[:LIST_LIMIT], 'only_reference_count': len(only_ref),
                  'only_export': only_exp[:LIST_LIMIT], 'only_export_count': len(only_exp),
                  'duplicate_ids': {'reference': dup_ref[:LIST_LIMIT], 'export': dup_exp[:LIST_LIMIT]},
                  'duplicate_id_counts': {'reference': len(dup_ref), 'export': len(dup_exp)},
                  'field_difference_counts': {str(i): len(v) for i, v in sorted(field_diffs.items())},
                  'field_differences': {str(i): v[:LIST_LIMIT] for i, v in sorted(field_diffs.items())}},
        'by_group_address': by_ga,
        'aliases': counter_diff(alias(ref_rows, ro), alias(exp_rows, eo), key=repr),
    }


# --------------------------------------------------------------------------- logic

def logic_graph(rows):
    """Logic records -> graph. Every field of every record is part of the graph (see AUDIT.md):

    * 6001: module (field 2) and every field after the key; the key (field 3) is kept apart, reported, not judged
    * 6003 type 3: an edge (source instance and output, input, field 3, and any further fields)
    * every other 6003/6004/6005: an attribute of its instance with all fields from field 2
    """
    module, key, attrs, edges = {}, {}, collections.defaultdict(list), []
    declared, records = collections.Counter(), collections.defaultdict(list)
    for r in rows:
        if r[0] not in LOGIC or len(r) < 3:
            continue
        i = r[1].strip()
        records[i].append(tuple(x.strip() for x in r))
        if r[0] == '6001' and len(r) >= 4:
            declared[i] += 1
            if declared[i] > 1:
                continue                               # duplicate: reported, the first one is kept
            module[i], key[i] = r[2].strip(), r[3].strip()
            if len(r) > 4:
                attrs[i].append(('6001',) + tuple(x.strip() for x in r[4:]))
        elif r[0] == '6003' and len(r) >= 7 and r[4].strip() == '3':
            edges.append((r[5].strip(), r[6].strip(), i, r[2].strip(), r[3].strip(), tuple(x.strip() for x in r[7:])))
        else:
            attrs[i].append((r[0],) + tuple(x.strip() for x in r[2:]))
    for i in list(attrs) + [e[0] for e in edges] + [e[2] for e in edges]:
        module.setdefault(i, None)                     # referenced but not declared
    duplicates = sorted((i for i, n in declared.items() if n > 1), key=lambda k: (not k.isdigit(), int(k) if k.isdigit() else 0, k))
    return {'module': module, 'key': key, 'attrs': attrs, 'edges': edges, 'duplicates': duplicates,
            'records': records, 'declared': sum(declared.values())}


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
            for s, sp, d, dp, f, x in g['edges']:
                ins[d].append((col.get(s), sp, dp, f, x))
                outs[s].append((col.get(d), sp, dp, f, x))
            new.append({i: paint((col[i], tuple(sorted(ins[i])), tuple(sorted(outs[i])))) for i in g['module']})
        if all(len(set(n.values())) == len(set(c.values())) for n, c in zip(new, colours)):
            colours = new
            break
        colours = new
    return colours


def _num_key(k):
    return (not str(k).isdigit(), int(k) if str(k).isdigit() else 0, str(k))


def record_field_differences(instance, module, rec_a, rec_b):
    """Records of one instance on both sides -> one entry per differing field.

    Records are paired by type and pin (field 2 of 6003/6004/6005) in file order. A record without a
    counterpart is one entry with field None. 6001 field 3 (instance key) is marked as not judged.
    """
    def grouped(recs):
        out = collections.OrderedDict()
        for r in recs:
            out.setdefault((r[0], r[2] if r[0] != '6001' and len(r) > 2 else ''), []).append(r)
        return out
    ga, gb = grouped(rec_a), grouped(rec_b)
    diffs = []
    for k in list(ga) + [k for k in gb if k not in ga]:
        la, lb = ga.get(k, []), gb.get(k, [])
        for n in range(max(len(la), len(lb))):
            ra = la[n] if n < len(la) else None
            rb = lb[n] if n < len(lb) else None
            base = {'instance': instance, 'module': module, 'record': k[0], 'pin': k[1] or None}
            if ra is None or rb is None:
                diffs.append(dict(base, field=None, reference='|'.join(ra) if ra else None,
                                  export='|'.join(rb) if rb else None))
                continue
            for f in range(2, max(len(ra), len(rb))):
                x = ra[f] if f < len(ra) else None
                y = rb[f] if f < len(rb) else None
                if x != y:
                    entry = dict(base, field=f, reference=x, export=y)
                    if k[0] == '6001' and f == 3:
                        entry['judged'] = False        # instance key, see AUDIT.md
                    diffs.append(entry)
    return diffs


def compare_logic(ref_rows, exp_rows):
    a, b = logic_graph(ref_rows), logic_graph(exp_rows)
    out = {'instances': {'reference': len(a['module']), 'export': len(b['module'])},
           'links': {'reference': len(a['edges']), 'export': len(b['edges'])}}
    if a['duplicates'] or b['duplicates']:
        # Bindings of a duplicated instance number cannot be attributed to one block: no structural verdict.
        out.update({'verdict': 'undetermined', 'reason': 'duplicate logic instance IDs (6001)',
                    'duplicate_instance_ids': {'reference': a['duplicates'][:LIST_LIMIT], 'export': b['duplicates'][:LIST_LIMIT]},
                    'duplicate_instance_id_counts': {'reference': len(a['duplicates']), 'export': len(b['duplicates'])}})
        return out
    ca, cb = refine([a, b])
    classes_a, classes_b = collections.defaultdict(list), collections.defaultdict(list)
    for i, c in ca.items():
        classes_a[c].append(i)
    for i, c in cb.items():
        classes_b[c].append(i)
    if {c: len(v) for c, v in classes_a.items()} != {c: len(v) for c, v in classes_b.items()}:
        unmatched = []
        for c in set(classes_a) | set(classes_b):
            if len(classes_a.get(c, [])) != len(classes_b.get(c, [])):
                unmatched.append({'reference_instances': sorted(classes_a.get(c, [])), 'export_instances': sorted(classes_b.get(c, [])),
                                  'module': a['module'].get((classes_a.get(c) or [None])[0]) or b['module'].get((classes_b.get(c) or [None])[0])})
        unmatched.sort(key=repr)
        out['verdict'] = 'different'
        out['unmatched_classes'] = unmatched[:LIST_LIMIT]
        out['unmatched_class_count'] = len(unmatched)
        out['unmatched_instance_counts'] = {'reference': sum(len(u['reference_instances']) for u in unmatched),
                                            'export': sum(len(u['export_instances']) for u in unmatched)}
        unmatched_ref = {i for u in unmatched for i in u['reference_instances']}
        unmatched_exp = {i for u in unmatched for i in u['export_instances']}
        # Same instance number and module on both sides: show which bindings differ, line by line and
        # field by field (every field, including those whose meaning is not modelled).
        changed, fields = [], []
        for i in sorted(set(a['module']) & set(b['module']), key=_num_key):
            if a['module'][i] == b['module'][i] and ca[i] != cb[i] and i in unmatched_ref and i in unmatched_exp:
                ra = collections.Counter(a['attrs'][i] + [('6003',) + e[3:5] + ('3', e[0], e[1]) + e[5] for e in a['edges'] if e[2] == i])
                rb = collections.Counter(b['attrs'][i] + [('6003',) + e[3:5] + ('3', e[0], e[1]) + e[5] for e in b['edges'] if e[2] == i])
                changed.append({'instance': i, 'module': a['module'][i],
                                'only_reference': ['|'.join(x) for x in sorted((ra - rb).elements())],
                                'only_export': ['|'.join(x) for x in sorted((rb - ra).elements())]})
                fields.extend(record_field_differences(i, a['module'][i], a['records'][i], b['records'][i]))
        out['same_number_binding_differences'] = changed[:LIST_LIMIT]
        out['same_number_binding_difference_count'] = len(changed)
        out['field_differences'] = fields[:LIST_LIMIT]
        out['field_difference_count'] = len(fields)
        return out

    fixed = {v[0]: classes_b[c][0] for c, v in classes_a.items() if len(v) == 1}
    ambiguous = [(sorted(v), sorted(classes_b[c])) for c, v in classes_a.items() if len(v) > 1]
    edges_b = collections.Counter(b['edges'])

    def exact(mapping):
        for i, j in mapping.items():
            if a['module'][i] != b['module'][j] or sorted(a['attrs'][i]) != sorted(b['attrs'][j]):
                return False
        mapped = collections.Counter((mapping.get(s), sp, mapping.get(d), dp, f, x) for s, sp, d, dp, f, x in a['edges'])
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
                 for i, j in sorted(mapping.items(), key=lambda kv: _num_key(kv[0]))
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
    """QuadClient view of a source: None when absent, {'error': ...} when unreadable."""
    if 'quad' in src:                                  # computed once by load_source
        return {'error': src['quad_error']} if src.get('quad_error') else src['quad']
    problems = []
    rec = prg.decode_records([strip_comment(x) for x in src['records']], problems)
    try:
        quad = prg.decode_quadclient(src['files'], rec['objects'], problems)
    except DecodeError as exc:
        return {'error': str(exc)}
    return quad


def link_target(link):
    """A connection -> what it is connected to, independent of QuadClient and object numbering."""
    if link.get('quad_id') is None:
        return 'unconnected'
    if link['group_address']:
        return link['group_address']
    return 'internal:%s' % link['object_id'] if link['object_id'] is not None else 'unresolved'


MAX_NAVIGATION_DEPTH = 32


def navigation_paths(nav):
    """Room or floor uid -> tuple of captions from the top floor down to it (cycles and gaps are marked)."""
    nodes = {}
    for e in nav.get('floors', []) + nav.get('rooms', []):
        if e.get('uid') is not None:
            nodes.setdefault(e['uid'], e)

    def path(uid):
        out, seen = [], set()
        while uid in nodes and uid not in seen and len(out) < MAX_NAVIGATION_DEPTH:
            seen.add(uid)
            out.append(nodes[uid].get('caption') or '')
            uid = nodes[uid].get('parent')
        if uid in seen or len(out) >= MAX_NAVIGATION_DEPTH:
            out.append('<cycle>')
        elif uid not in (None, 0):
            out.append('<missing parent>')
        return tuple(reversed(out))
    return {uid: path(uid) for uid in nodes}


def placements(q):
    """Function ID -> sorted navigation places, without numbering.

    A place is ('room', (floor caption, ..., room caption)) with the complete floor/room hierarchy, so two
    rooms with the same caption on different floors are different places; or ('group', title) for a
    function group that no room uses.
    """
    nav = q.get('navigation') or {}
    paths = navigation_paths(nav)
    rooms = collections.defaultdict(list)
    for room in nav.get('rooms', []):
        rooms[room.get('device_group')].append(paths.get(room.get('uid'), (room.get('caption') or '',)))
    titles = {g['id']: g.get('title') or '' for g in nav.get('device_groups', [])}
    out = {}
    for f in q.get('functions', []):
        places = []
        for gid in f.get('groups', []):
            if gid in rooms:
                places.extend(('room', p) for p in rooms[gid])
            else:
                places.append(('group', titles.get(gid, '')))
        out[f['id']] = tuple(sorted(places))
    return out


def function_signature(f, places=None):
    """Everything that identifies a function: name, template, connections, parameters and navigation places."""
    return (f['name'], f['template'],
            tuple(sorted((l['slot'] or '', link_target(l)) for l in f['connections'])),
            tuple(sorted((p['parameter'] or '', p['value'] or '') for p in f['parameters'])),
            (places or {}).get(f['id'], ()))


def compare_functions(fa, fb, places_a=None, places_b=None):
    """Match QuadClient functions by their whole signature, then pair the rest and show what changed.

    Name and template alone do not identify a function: two functions called "Lamp" with the same
    template can swap their connections without any change in the per-connection multiset. Function IDs
    are not used for the match because Expert/QuadConfig may renumber them; they only help to pair
    functions that changed (first by a unique name and template, then by ID and template).
    """
    sig_a = lambda f: function_signature(f, places_a)
    sig_b = lambda f: function_signature(f, places_b)
    ca = collections.Counter(sig_a(f) for f in fa)
    cb = collections.Counter(sig_b(f) for f in fb)
    rest_a, rest_b = ca - cb, cb - ca
    ua, ub = [], []
    for f in fa:
        sig = sig_a(f)
        if rest_a[sig] > 0:
            rest_a[sig] -= 1
            ua.append(f)
    for f in fb:
        sig = sig_b(f)
        if rest_b[sig] > 0:
            rest_b[sig] -= 1
            ub.append(f)
    pairs = []
    for how, keyf in (('name_and_template', lambda f: (f['name'], f['template'])),
                      ('id_and_template', lambda f: (f['id'], f['template']))):
        ka, kb = collections.defaultdict(list), collections.defaultdict(list)
        for f in ua:
            ka[keyf(f)].append(f)
        for f in ub:
            kb[keyf(f)].append(f)
        for k in ka:
            if len(ka[k]) == 1 and len(kb.get(k, [])) == 1:
                x, y = ka[k][0], kb[k][0]
                pairs.append((x, y, how))
                ua.remove(x)
                ub.remove(y)
    changed = []
    for x, y, how in pairs:
        sx, sy = sig_a(x), sig_b(y)
        entry = {'reference_id': x['id'], 'export_id': y['id'], 'name': x['name'], 'template': x['template'],
                 'matched_by': how}
        if x['name'] != y['name']:
            entry['export_name'] = y['name']
        for part, n in (('connections', 2), ('parameters', 3), ('navigation_places', 4)):
            d = counter_diff(collections.Counter(sx[n]), collections.Counter(sy[n]), key=repr)
            if d['only_reference_count'] or d['only_export_count']:
                entry[part] = {'only_reference': d['only_reference'], 'only_export': d['only_export']}
        changed.append(entry)
    describe = lambda f: {'id': f['id'], 'name': f['name'], 'template': f['template']}
    names_a = collections.Counter((f['name'], f['template']) for f in fa)
    names_b = collections.Counter((f['name'], f['template']) for f in fb)
    shared_names = [{'name': k[0], 'template': k[1], 'reference': names_a[k], 'export': names_b[k]}
                    for k in sorted(set(names_a) | set(names_b), key=repr) if names_a[k] > 1 or names_b[k] > 1]
    return {'matched': sum((ca & cb).values()),
            'changed': changed[:LIST_LIMIT], 'changed_count': len(changed),
            'only_reference': [describe(f) for f in ua][:LIST_LIMIT], 'only_reference_count': len(ua),
            'only_export': [describe(f) for f in ub][:LIST_LIMIT], 'only_export_count': len(ub),
            'shared_names': shared_names[:LIST_LIMIT], 'shared_name_count': len(shared_names)}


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

    target = link_target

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
        'function_identity': compare_functions(qa['functions'], qb['functions'], placements(qa), placements(qb)),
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
    fields = ('usergroups', 'superuser', 'rsu', 'rsy', 'rno')
    changed = []
    for name in sorted(set(a) & set(b)):
        diff = {f: {'reference': a[name][f], 'export': b[name][f]} for f in fields if a[name][f] != b[name][f]}
        if a[name]['password'] != b[name]['password']:
            diff['password'] = 'differs'
        if diff:
            changed.append({'name': name, 'differences': diff})
    dup = lambda us: sorted(n for n, c in collections.Counter(u['name'] for u in us).items() if c > 1)
    return {'reference': len(ua), 'export': len(ub), 'only_reference': sorted(set(a) - set(b)),
            'only_export': sorted(set(b) - set(a)), 'changed': changed,
            'duplicate_names': {'reference': dup(ua), 'export': dup(ub)}}


# --------------------------------------------------------------------------- archive

QUAD_REGISTER = re.compile(r'^OPT/QUAD/SYSTEM/(TRANS|USER)_[A-Z]+\.TXT$')


def member_equal(name, a, b):
    """Byte equality, except where the order or a compile time stamp carries no meaning: QuadClient registers
    (TRANS_*, USER_*: one 'ID|...' line per item) are compared as sets of lines; in PUTEMERG.DAT the compile time
    stamp (record 1005) is left out, its other records are compared line by line."""
    if a == b:
        return True
    if QUAD_REGISTER.match(name):
        return sorted(l.strip() for l in a.splitlines() if l.strip()) == sorted(l.strip() for l in b.splitlines()
                                                                                  if l.strip())
    if name == 'PUTEMERG.DAT':
        return ([l for l in a.splitlines() if not l.startswith(b'1005|')]
                == [l for l in b.splitlines() if not l.startswith(b'1005|')])
    return False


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
    different = [k for k in shared if not member_equal(k, fa[k], fb[k])]
    only_ref = sorted(set(fa) - set(fb))
    unexpected = [k for k in only_exp if k not in expected]
    return {
        'reference': len(fa), 'export': len(fb), 'shared': len(shared),
        'shared_identical': len(shared) - len(different),
        'shared_different': different[:LIST_LIMIT], 'shared_different_count': len(different),
        'only_reference': only_ref[:LIST_LIMIT], 'only_reference_count': len(only_ref),
        'only_export_expected': [k for k in only_exp if k in expected],
        'only_export': unexpected[:LIST_LIMIT], 'only_export_count': len(unexpected),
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
                           'members': len(s['files']), 'problems': s['problems'][:LIST_LIMIT],
                           'problem_count': len(s['problems']),
                           'problem_kinds': dict(sorted(collections.Counter(x['kind'] for x in s['problems']).items()))}
                    for side, s in (('export', exp), ('reference', ref))},
        'record_type_counts': counts,
        'record_lines': lines,
        'objects': compare_objects(rr, er),
        'logic': compare_logic(rr, er),
        'quadclient': compare_quad(ref, exp),
        'archive_members': compare_members(ref, exp),
    }
    report['findings'] = findings(report)
    report['unjudged_findings'] = unjudged_findings(report)
    report['note'] = ('Read-only structural comparison. Matching structures are not proof of runtime equivalence; '
                      'see AUDIT.md for the confirmation on the device.')
    return report


def describe_field_difference(d):
    return ('logic instance %s (module %s) record %s%s field %s: %s -> %s'
            % (d['instance'], d['module'], d['record'], '' if d['pin'] is None else ' pin %s' % d['pin'],
               'all' if d['field'] is None else d['field'], d['reference'], d['export']))


def unjudged_findings(r):
    """Differences that are reported but deliberately not judged, because their effect is not known.

    At present: 6001 field 3 (instance key, see AUDIT.md). They are kept out of "findings" so that the
    judged result stays comparable, and they set exit status 3 under --strict (see main).
    """
    out = []
    lg = r['logic']
    n = lg.get('instance_key_difference_count', 0)
    if n:
        out.append('logic: %d instance key difference(s) (6001 field 3) under the matching; reported, not judged; '
                   'see logic.instance_key_differences' % n)
    for d in lg.get('field_differences', []):
        if d.get('judged') is False:
            out.append(describe_field_difference(d) + ' (not judged)')
    return out


def findings(r):
    """One line per difference category, for a quick read and for --strict. Counts are the real totals,
    independent of how many examples the report lists."""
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
        if e is not None and e.get('order_difference_count'):
            out.append('record type %s: formula order differs in %d module(s); see record_lines.%s.order_differences'
                       % (t, e['order_difference_count'], t))
    o = r['objects']
    b = o['by_id']
    if b['only_reference_count'] or b['only_export_count'] or b['field_difference_counts']:
        out.append('objects (4000): %d only in reference, %d only in export, differing fields %s'
                   % (b['only_reference_count'], b['only_export_count'], b['field_difference_counts']))
    for side in ('reference', 'export'):
        if b['duplicate_id_counts'][side]:
            out.append('objects (4000): %d duplicate object ID(s) in %s; compared by first occurrence'
                       % (b['duplicate_id_counts'][side], side))
    if o['aliases']['only_reference_count'] or o['aliases']['only_export_count']:
        out.append('aliases (4002): %d only in reference, %d only in export'
                   % (o['aliases']['only_reference_count'], o['aliases']['only_export_count']))
    lg = r['logic']
    if lg['verdict'] != 'isomorphic':
        detail = ''
        if lg.get('reason'):
            counts = lg.get('duplicate_instance_id_counts', {})
            detail = ' (%s: %d in reference, %d in export)' % (lg['reason'], counts.get('reference', 0), counts.get('export', 0))
        elif lg.get('unmatched_instance_counts'):
            detail = (' (%d reference and %d export instance(s) without an equivalent; see logic.unmatched_classes)'
                      % (lg['unmatched_instance_counts']['reference'], lg['unmatched_instance_counts']['export']))
        out.append('logic: %s%s' % (lg['verdict'], detail))
    for d in lg.get('field_differences', []):
        if d.get('judged') is False:
            continue                                   # listed under unjudged_findings
        out.append(describe_field_difference(d))
    if lg.get('field_difference_count', 0) > len(lg.get('field_differences', [])):
        out.append('logic: %d further field difference(s) not listed (limit %d)'
                   % (lg['field_difference_count'] - len(lg['field_differences']), LIST_LIMIT))
    q = r['quadclient']
    if 'functions' in q:
        for part in ('functions', 'connections', 'parameters'):
            if q[part]['only_reference_count'] or q[part]['only_export_count']:
                out.append('QuadClient %s: %d only in reference, %d only in export'
                           % (part, q[part]['only_reference_count'], q[part]['only_export_count']))
        fi = q.get('function_identity')
        if fi and (fi['changed_count'] or fi['only_reference_count'] or fi['only_export_count']):
            out.append('QuadClient function identity: %d matched, %d changed, %d only in reference, %d only in export'
                       % (fi['matched'], fi['changed_count'], fi['only_reference_count'], fi['only_export_count']))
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
            elif not n['same_order']:
                out.append('QuadClient navigation %s: same elements in a different order' % tag)
    elif q.get('reference_present') != q.get('export_present') or q.get('error'):
        out.append('QuadClient: %s' % (q.get('error') or 'present on one side only'))
    m = r['archive_members']
    if m['shared_different_count'] or m['only_reference_count'] or m['only_export_count']:
        out.append('archive members: %d differ, %d only in reference, %d unexpected only in export'
                   % (m['shared_different_count'], m['only_reference_count'], m['only_export_count']))
    if m['quadclient_users_file'] and not m['quadclient_users_file']['equal']:
        out.append('QuadClient users file differs (login users; compare in Expert/QuadConfig)')
    for side in ('export', 'reference'):
        src = r['sources'][side]
        if src['problem_count']:
            out.append('%s: %d problem(s) reading the source' % (side, src['problem_count']))
            for kind, n in src['problem_kinds'].items():
                out.append('%s: %s (%d)' % (side, kind, n))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description='Offline, read-only audit of an Expert HST export (experimental).')
    parser.add_argument('export', nargs='?', help='HST exported by Gira Expert')
    parser.add_argument('reference', nargs='?', help='PRG.DAT of the original device, or another HST')
    parser.add_argument('-o', '--output', help='write the JSON report to this new file')
    parser.add_argument('--strict', action='store_true',
                        help='exit with status 2 when a judged difference is found, else 3 when an unjudged one is')
    parser.add_argument('--ignore-unjudged', action='store_true',
                        help='with --strict: do not fail on unjudged differences (such as 6001 instance keys)')
    parser.add_argument('--migration', action='store_true',
                        help='compare across Expert versions by source object ID (migration.py), not by runtime ID')
    parser.add_argument('--reference-source', help='with --migration: the .hs3/.hs4 project of the reference')
    parser.add_argument('--export-source', help='with --migration: the .hs3/.hs4 project of the export')
    parser.add_argument('--export-quad', help='with --migration: the quad folder of the export\'s Expert; QuadClient '
                                              'values the function\'s own settings hide in its templates are then '
                                              'reported as unused, not as findings')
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
    if (args.reference_source or args.export_source or args.export_quad) and not args.migration:
        parser.error('--reference-source, --export-source and --export-quad need --migration')
    try:
        if args.migration:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
            import migration
            report = migration.migration_audit(
                prg.read_input(args.export, MAX_INPUT), prg.read_input(args.reference, MAX_INPUT),
                prg.read_input(args.reference_source, MAX_INPUT) if args.reference_source else None,
                prg.read_input(args.export_source, MAX_INPUT) if args.export_source else None,
                args.export_quad)
        else:
            report = audit(prg.read_input(args.export, MAX_INPUT), prg.read_input(args.reference, MAX_INPUT))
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
        print('No judged differences found (besides the export timestamp).')
    if report['unjudged_findings']:
        print('%d unjudged difference(s) (reported, effect unknown):' % len(report['unjudged_findings']))
        for line in report['unjudged_findings']:
            print('  - ' + line)
    if not args.output:
        print('No report written. Use -o audit.json to save the details.')
    if args.strict and report['findings']:
        return 2
    if args.strict and report['unjudged_findings'] and not args.ignore_unjudged:
        return 3
    return 0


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

        def test_register_order_and_time_stamp_not_differences(self):
            reg = 'OPT/QUAD/SYSTEM/TRANS_KO.TXT'
            self.assertTrue(member_equal(reg, b'1|2\r\n3|4\r\n', b'3|4\r\n1|2\r\n'))
            self.assertFalse(member_equal(reg, b'1|2\r\n3|4\r\n', b'3|4\r\n1|5\r\n'))
            self.assertTrue(member_equal('PUTEMERG.DAT', b'1005|"1"\r\n4070|1\r\n', b'1005|"2"\r\n4070|1\r\n'))
            self.assertFalse(member_equal('PUTEMERG.DAT', b'1005|"1"\r\n4070|1\r\n', b'1005|"1"\r\n4070|2\r\n'))
            self.assertFalse(member_equal('OPT/QUAD/CLIENT/CLIENT_PROJECT.XML', b'ab', b'ba'))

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

        # ---- regressions for the v0.2.0 corrective pass (each failed or passed silently on v0.1.0)

        def test_duplicate_object_ids_are_reported(self):
            hst = base + ['4000|2|1|1|"1/5/5"|0|0|1|0|""|0|0|0|1|""|""|""|""|0|0|1|1']
            r = pair(hst_records=hst)
            b = r['objects']['by_id']
            self.assertEqual((b['duplicate_ids'], b['duplicate_id_counts']),
                             ({'reference': [], 'export': ['2']}, {'reference': 0, 'export': 1}))
            self.assertEqual(r['objects']['by_group_address']['only_export'], ['1/5/5'])
            self.assertIn('objects (4000): 1 duplicate object ID(s) in export; compared by first occurrence', r['findings'])
            self.assertIn('export: duplicate_object_id (1)', r['findings'])

        def test_duplicate_logic_instance_ids_block_the_verdict(self):
            # v0.1.0 overwrote the first 6001 and still called the circuit isomorphic.
            for hst in (base + ['6001|2|9001|2|0'], base + ['6001|2|9001|9|0']):
                lg = pair(hst_records=hst)['logic']
                self.assertEqual(lg['verdict'], 'undetermined')
                self.assertEqual(lg['duplicate_instance_ids'], {'reference': [], 'export': ['2']})
            r = pair(hst_records=base + ['6001|2|9001|9|0'])
            self.assertIn('logic: undetermined (duplicate logic instance IDs (6001): 0 in reference, 1 in export)', r['findings'])

        def test_decoder_diagnostics_become_findings(self):
            # Identical sources with a dangling alias: v0.1.0 reported nothing.
            recs = base + ['4002|77|"1/1/3"']
            r = pair(records=recs)
            self.assertIn('reference: alias_owner_missing (1)', r['findings'])
            self.assertIn('export: alias_owner_missing (1)', r['findings'])
            self.assertEqual(r['sources']['export']['problem_kinds'], {'alias_owner_missing': 1})
            bad = dict(files)
            bad[prg.QUAD_FILES['translations']] = b'5001|1\nnot-a-line\n5002|2\n'
            r = pair(hst_files=bad)
            self.assertIn('export: register_line_malformed (1)', r['findings'])
            broken = dict(files)
            broken[prg.QUAD_FILES['project']] = b'<project><open></project>'
            r = pair(hst_files=broken)
            self.assertIn('export: quadclient_unreadable (1)', r['findings'])
            self.assertIn('error', r['quadclient'])

        def test_formula_order_within_module(self):
            recs = base + ['5012|9001|0|""|"EN[1]>5"|""|1|0|0|2']
            i, j = recs.index('5012|9001|0|""|"EN[1]<>0"|""|1|0|0|2'), len(recs) - 1
            hst = list(recs)
            hst[i], hst[j] = hst[j], hst[i]
            r = pair(records=recs, hst_records=hst)
            e = r['record_lines']['5012']
            self.assertTrue(e['equal'])                       # same multiset ...
            self.assertFalse(e['same_order'])                 # ... in another order
            self.assertEqual(e['order_differences'], [{'module': '9001', 'formulas': 2, 'first_different_position': 0}])
            self.assertIn('record type 5012: formula order differs in 1 module(s); see record_lines.5012.order_differences',
                          r['findings'])
            self.assertEqual(pair(records=recs)['findings'], [])

        def test_unmodelled_logic_fields_are_compared_and_listed_separately(self):
            # 6001 field 4 and extra 6003 fields were dropped by v0.1.0: no finding at all.
            r = pair(hst_records=[x.replace('6001|2|9001|2|0', '6001|2|9001|2|1') for x in base])
            self.assertEqual(r['logic']['verdict'], 'different')
            self.assertEqual(r['logic']['field_differences'],
                             [{'instance': '2', 'module': '9001', 'record': '6001', 'pin': None, 'field': 4,
                               'reference': '0', 'export': '1'}])
            self.assertIn('logic instance 2 (module 9001) record 6001 field 4: 0 -> 1', r['findings'])
            r = pair(hst_records=[x.replace('6003|2|1|0|3|1|1', '6003|2|1|0|3|1|1|5') for x in base])
            self.assertEqual(r['logic']['verdict'], 'different')
            self.assertIn('logic instance 2 (module 9001) record 6003 pin 1 field 7: None -> 5', r['findings'])
            # Two fields of one record: two separate entries.
            r = pair(hst_records=[x.replace('6005|1|1|1|1|2|0', '6005|1|1|7|8|2|0') for x in base])
            fd = r['logic']['field_differences']
            self.assertEqual([(d['instance'], d['record'], d['field'], d['reference'], d['export']) for d in fd],
                             [('1', '6005', 3, '1', '7'), ('1', '6005', 4, '1', '8')])
            self.assertEqual(r['logic']['field_difference_count'], 2)

        def quad_files(self, devices, groups=None):
            project = prg.SAMPLE_PROJECT
            start, end = project.index(b'<devices>'), project.index(b'</devices>') + len(b'</devices>')
            project = project[:start] + b'<devices>' + devices + b'</devices>' + project[end:]
            if groups is not None:
                start, end = project.index(b'<device_groups>'), project.index(b'</device_groups>') + len(b'</device_groups>')
                project = project[:start] + b'<device_groups>' + groups + b'</device_groups>' + project[end:]
            out = dict(files)
            out[prg.QUAD_FILES['project']] = project
            return out

        def test_function_identity_detects_swaps_between_same_named_functions(self):
            dev = lambda i, sw, fb: (b'<device id="%d" txt="Lamp" template="1-100"><connect slot="slot_switch" tag="%d"/>'
                                     b'<connect slot="slot_feedback" tag="%d"/></device>' % (i, sw, fb))
            ref = self.quad_files(dev(100, 5001, 5001) + dev(102, 5002, 5002))
            exp = self.quad_files(dev(100, 5001, 5002) + dev(102, 5002, 5001))     # feedback swapped
            r = audit(build_hst(base, exp), prg.build_prg(base, ref))
            q = r['quadclient']
            self.assertEqual(q['connections']['only_export_count'], 0)            # per-connection view is blind
            fi = q['function_identity']
            self.assertEqual((fi['matched'], fi['changed_count']), (0, 2))
            self.assertEqual(fi['changed'][0]['matched_by'], 'id_and_template')
            self.assertEqual(fi['shared_names'], [{'name': 'Lamp', 'template': '1-100', 'reference': 2, 'export': 2}])
            self.assertIn('QuadClient function identity: 0 matched, 2 changed, 0 only in reference, 0 only in export',
                          r['findings'])

        def test_function_identity_includes_navigation_place(self):
            dev = lambda i, t: (b'<device id="%d" txt="Lamp" template="1-100"><connect slot="slot_switch" tag="%d"/></device>' % (i, t))
            groups = (b'<device_group id="20" title="Lights"><device id="0" text="x"/><device id="100" text="Lamp"/></device_group>'
                      b'<device_group id="21" title=""><device id="102" text="Lamp"/></device_group>')
            ref = self.quad_files(dev(100, 5001) + dev(102, 5002), groups)
            exp = self.quad_files(dev(100, 5002) + dev(102, 5001), groups)          # whole functions swapped places
            r = audit(build_hst(base, exp), prg.build_prg(base, ref))
            q = r['quadclient']
            self.assertEqual((q['functions']['only_export_count'], q['connections']['only_export_count']), (0, 0))
            self.assertEqual(q['navigation']['device_groups']['only_export_count'], 0)
            self.assertEqual(q['function_identity']['changed_count'], 2)
            renumbered = self.quad_files(dev(200, 5001) + dev(202, 5002), groups.replace(b'"100"', b'"200"').replace(b'"102"', b'"202"'))
            r = audit(build_hst(base, renumbered), prg.build_prg(base, ref))
            self.assertEqual(r['quadclient']['function_identity']['matched'], 2)  # renumbering alone is not a change

        def test_navigation_order_is_a_finding(self):
            reordered = dict(files)
            p = files[prg.QUAD_FILES['project']]
            floor = p[p.index(b'<floor'):p.index(b'<room ')]
            room = p[p.index(b'<room '):p.index(b'</rooms>')]
            reordered[prg.QUAD_FILES['project']] = p.replace(floor + room, room + floor)
            r = pair(hst_files=reordered)
            self.assertFalse(r['quadclient']['navigation']['rooms']['same_order'])
            self.assertIn('QuadClient navigation rooms: same elements in a different order', r['findings'])

        def test_counts_survive_example_truncation(self):
            global LIST_LIMIT
            old, LIST_LIMIT = LIST_LIMIT, 1
            try:
                extra = ['4000|%d|1|1|"3/3/%d"|0|0|1|0|""|0|0|0|1|""|""|""|""|0|0|1|1' % (i, i) for i in (50, 51, 52)]
                r = pair(hst_records=base + extra, extra={'dat/new/a.bin': b'1', 'dat/new/b.bin': b'2', 'dat/new/c.bin': b'3'})
            finally:
                LIST_LIMIT = old
            b = r['objects']['by_id']
            self.assertEqual((len(b['only_export']), b['only_export_count']), (1, 3))
            m = r['archive_members']
            self.assertEqual((len(m['only_export']), m['only_export_count']), (1, 3))
            self.assertIn('objects (4000): 0 only in reference, 3 only in export, differing fields {}', r['findings'])
            self.assertIn('archive members: 0 differ, 0 only in reference, 3 unexpected only in export', r['findings'])

        def test_sensitive_record_lines_are_withheld(self):
            recs = base + ['8220|0|0|1|0|0|"192.168.7.7"|1|2|"gw"|"old-secret"', '8005|7|"name"|"user-pw"|"x"|0|"1234"|1']
            hst = [x.replace('old-secret', 'new-secret').replace('user-pw', 'other-pw') for x in recs]
            r = pair(records=recs, hst_records=hst)
            for code in ('8220', '8005'):
                e = r['record_lines'][code]
                self.assertEqual((e['only_reference'], e['only_export'], e['only_export_count']), ([], [], 1))
                self.assertIn('lines_withheld', e)
            dump = json.dumps(r)
            for secret in ('old-secret', 'new-secret', 'user-pw', 'other-pw', '192.168.7.7'):
                self.assertNotIn(secret, dump)
            self.assertIn('record type 8220: 1/1 lines; 1 only in reference, 1 only in export', r['findings'])

        # ---- regressions for the v0.3.0 corrective pass

        def test_unjudged_instance_keys_and_strict_exit_codes(self):
            # v0.2.0: a 6001 key difference was in the JSON only; --strict exited 0.
            hst = [x.replace('6001|2|9001|2|0', '6001|2|9001|7|0') for x in base]
            r = pair(hst_records=hst)
            self.assertEqual(r['findings'], [])
            self.assertEqual(r['unjudged_findings'],
                             ['logic: 1 instance key difference(s) (6001 field 3) under the matching; reported, not '
                              'judged; see logic.instance_key_differences'])
            self.assertEqual(pair()['unjudged_findings'], [])
            with tempfile.TemporaryDirectory() as tmp:
                ref, keyed, judged = (os.path.join(tmp, n) for n in ('prg.dat', 'k.hst', 'j.hst'))
                with open(ref, 'wb') as fh:
                    fh.write(prg.build_prg(base, files))
                with open(keyed, 'wb') as fh:
                    fh.write(build_hst(hst, files))
                with open(judged, 'wb') as fh:
                    fh.write(build_hst([x.replace('6001|2|9001|2|0', '6001|2|9001|7|1') for x in base], files))
                self.assertEqual(main([keyed, ref]), 0)
                self.assertEqual(main([keyed, ref, '--strict']), 3)
                self.assertEqual(main([keyed, ref, '--strict', '--ignore-unjudged']), 0)
                self.assertEqual(main([judged, ref, '--strict']), 2)
                self.assertEqual(main([judged, ref, '--strict', '--ignore-unjudged']), 2)
            # In the 'different' case, a key difference of a same-number instance is unjudged as well.
            r = pair(hst_records=[x.replace('6001|2|9001|2|0', '6001|2|9001|7|1') for x in base])
            self.assertIn('logic instance 2 (module 9001) record 6001 field 3: 2 -> 7 (not judged)', r['unjudged_findings'])
            self.assertIn('logic instance 2 (module 9001) record 6001 field 4: 0 -> 1', r['findings'])
            self.assertFalse(any('field 3' in x for x in r['findings']))

        def test_function_place_includes_floor(self):
            # v0.2.0 identified a place by the room caption only: two "Kitchen" rooms on different floors were one place.
            p = files[prg.QUAD_FILES['project']]
            rooms = (b'<rooms><floor uid="10" parent="0" txt="Ground" group="1" visible="True"/>'
                     b'<floor uid="12" parent="0" txt="First" group="1" visible="True"/>'
                     b'<room uid="11" parent="10" txt="Kitchen" group="1" device_group="21" visible="True"/>'
                     b'<room uid="13" parent="12" txt="Kitchen" group="1" device_group="22" visible="True"/></rooms>')
            groups = lambda g: (b'<device_groups><device_group id="20" title="Lights"><device id="100" text="Lamp"/></device_group>'
                                b'<device_group id="21" title=""/><device_group id="22" title="">'
                                b'<device id="%d" text="Lamp"/></device_group></device_groups>' % g)
            def project(g):
                q = p[:p.index(b'<rooms>')] + rooms + p[p.index(b'</rooms>') + 8:]
                return q[:q.index(b'<device_groups>')] + groups(g) + q[q.index(b'</device_groups>') + 16:]
            ref, exp = dict(files), dict(files)
            ref[prg.QUAD_FILES['project']] = project(100).replace(b'<device_group id="21" title=""/>',
                                                                  b'<device_group id="21" title=""><device id="101" text="U"/></device_group>')
            exp[prg.QUAD_FILES['project']] = project(101).replace(b'<device_group id="21" title=""/>',
                                                                  b'<device_group id="21" title=""><device id="100" text="Lamp"/></device_group>')
            r = audit(build_hst(base, exp), prg.build_prg(base, ref))
            fi = r['quadclient']['function_identity']
            self.assertEqual(fi['changed_count'], 2)
            places = {x['name']: x.get('navigation_places') for x in fi['changed']}
            self.assertEqual(places['Lamp']['only_export'], [('room', ('Ground', 'Kitchen'))])
            q = audit(build_hst(base, ref), prg.build_prg(base, ref))['quadclient']['function_identity']
            self.assertEqual((q['changed_count'], q['matched']), (0, 2))
            self.assertEqual(navigation_paths({'floors': [{'uid': 1, 'parent': 2, 'caption': 'a'},
                                                          {'uid': 2, 'parent': 1, 'caption': 'b'}]})[1],
                             ('<cycle>', 'b', 'a'))
            self.assertEqual(navigation_paths({'rooms': [{'uid': 5, 'parent': 9, 'caption': 'r'}]})[5],
                             ('<missing parent>', 'r'))

        def test_duplicate_archive_members_refused(self):
            # v0.2.0 silently used the last of two outer hs.dat members.
            inner = zipfile.ZipFile(io.BytesIO(build_hst(base, files))).read('hs.dat')
            other = zipfile.ZipFile(io.BytesIO(build_hst(base[:-1], files))).read('hs.dat')
            out = io.BytesIO()
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')                 # zipfile warns about the duplicate name
                with zipfile.ZipFile(out, 'w') as z:
                    z.writestr('hs.dat', inner)
                    z.writestr('hs.dat', other)
                with self.assertRaisesRegex(DecodeError, 'duplicate member name in the HST'):
                    audit(out.getvalue(), prg.build_prg(base, files))
                dup = io.BytesIO()
                with zipfile.ZipFile(dup, 'w') as z:
                    z.writestr('stamm.dat', '\r\n'.join(base))
                    z.writestr('stamm.dat', 'x')
                out = io.BytesIO()
                with zipfile.ZipFile(out, 'w') as z:
                    z.writestr('hs.dat', dup.getvalue())
                with self.assertRaisesRegex(DecodeError, 'duplicate member name in hs.dat'):
                    audit(out.getvalue(), prg.build_prg(base, files))

        def test_flat_layout_of_expert_413(self):
            # Expert 4.13 writes one flat archive: project/stamm.dat, SHA-256 .hash members, passwords apart.
            stamm = '# comment\r\n1005|"x"\r\n4000|1|2\r\n'.encode('latin1')
            pw = b'8010|1|"synthetic"\r\n'

            def flat(hash_of_stamm):
                out = io.BytesIO()
                with zipfile.ZipFile(out, 'w') as z:
                    z.writestr('project/version.dat', '207\r\n')
                    z.writestr('project/stamm.dat', stamm)
                    z.writestr('project/stamm.dat.hash', hash_of_stamm + '  stamm.dat')
                    z.writestr('project/stammpw.dat', pw)
                    z.writestr('project/dat/ico/D1024V/a.gif', b'GIF')
                return out.getvalue()
            records, files, problems = read_hst(flat(hashlib.sha256(stamm).hexdigest()))
            self.assertEqual(records, ['1005|"x"', '4000|1|2', '8010|1|"synthetic"'])
            self.assertEqual(problems, [])
            self.assertIn('D1024V/A.GIF', files)
            self.assertNotIn('STAMM.DAT.HASH', files)
            _, _, problems = read_hst(flat('0' * 64))
            self.assertEqual(problems, [{'kind': 'hash_mismatch', 'name': 'stamm.dat'}])

        def test_stamm_lines_that_are_not_records_are_reported(self):
            # v0.2.0 dropped every line that did not start with a digit, without a trace.
            inner = io.BytesIO()
            with zipfile.ZipFile(inner, 'w') as z:
                z.writestr('stamm.dat', '\r\n'.join(['# comment', '   # indented comment', ''] + base +
                                                      [' 4000|9|1|1|"1/1/5"', 'x8999|private-text']).encode('latin1'))
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w') as z:
                z.writestr('hs.dat', inner.getvalue())
            records, _, problems = read_hst(out.getvalue())
            self.assertEqual(records, base)
            n = len(base) + 3
            self.assertEqual(problems, [{'kind': 'stamm_line_not_a_record', 'line': n + 1},
                                        {'kind': 'stamm_line_not_a_record', 'line': n + 2}])
            r = audit(out.getvalue(), prg.build_prg(base, {}))
            self.assertIn('export: stamm_line_not_a_record (2)', r['findings'])
            self.assertNotIn('private-text', json.dumps(r))

        def test_cli_input_size_limit(self):
            global MAX_INPUT
            with tempfile.TemporaryDirectory() as tmp:
                ref, exp = os.path.join(tmp, 'prg.dat'), os.path.join(tmp, 'x.hst')
                with open(ref, 'wb') as fh:
                    fh.write(prg.build_prg(base, files))
                with open(exp, 'wb') as fh:
                    fh.write(build_hst(base, files))
                old, MAX_INPUT = MAX_INPUT, 1000
                try:
                    self.assertEqual(main([exp, ref]), 1)
                finally:
                    MAX_INPUT = old
                self.assertEqual(main([exp, ref]), 0)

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

        def test_migration_mode(self):
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
            import migration
            self.assertTrue(migration.run_self_test())
            with tempfile.TemporaryDirectory() as tmp:
                exp = os.path.join(tmp, 'x.hst')
                with open(exp, 'wb') as fh:
                    fh.write(build_hst(base, files))
                # 4.4 layout without a source project: no source IDs, so nothing is matched by key (unjudged)
                self.assertEqual(main([exp, exp, '--migration', '--strict']), 3)
                self.assertEqual(main([exp, exp, '--migration', '--strict', '--ignore-unjudged']), 0)
                with self.assertRaises(SystemExit):
                    main([exp, exp, '--reference-source', exp])        # needs --migration

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
