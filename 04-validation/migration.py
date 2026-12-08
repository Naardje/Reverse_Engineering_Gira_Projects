#!/usr/bin/env python3
"""Migration comparison (experimental): an HST compiled by one Expert version against the program download or HST
of another, for example Expert 4.4 against the same project converted to Expert 4.13 (step 06).

The strict audit (hst_audit.py) compares runtime IDs and expects the same Expert version on both sides. Between
versions the runtime IDs move: Expert numbers the runtime objects 1, 2, 3, ... in the order of the objects in the project, so
every object that one version adds or drops shifts the numbers after it. This mode compares by a stable key
instead:

  * the source object ID, taken per side from
      - runtime record 4000 field 22, which Expert 4.13 writes (26 fields; field 15 holds the object name and
        fields 14 and 16 its tag) - observed on the vendor sample: 302 of 302 objects;
      - a source project (.hs3 or .hs4) given with --reference-source / --export-source: runtime ID = position of
        the object in the project file (the order of its 11001 records, not the order of the IDs) - observed on a
        project whose objects are not stored in ID order: in Expert 4.4 186 of 186 objects that the QuadClient
        register TRANS_KO maps agree (25 by ID order), in Expert 4.13 302 of 302 agree with field 22;
      - the QuadClient register TRANS_KO (source ID|runtime ID), for objects the QuadClient uses;
      - between two such anchors, the rank rule when the other side's source IDs fit the gap exactly
        (marked "inferred");
  * objects without a key are listed, never matched by runtime ID.

Then it compares, by key: object fields and group addresses, aliases, the logic as a circuit with object
references replaced by keys, the QuadClient (by source tags, as the strict audit), the system objects (source ID
below 1000) and their roles, and the record types. Differences that every compared object shows in the same way
(a field one version always writes differently) and record types that exist on one side only are reported as
version-specific, not as findings.

    python3 hst_audit.py --migration EXPORT REFERENCE [--reference-source P.hs3] [--export-source P.hs4] [-o FILE]
"""
import collections
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))   # also under python -I
import hst_audit as ha  # noqa: E402

SOURCE_ID_FIELD = 22          # Expert 4.13 runtime 4000: field 22 = source object ID
NAME_FIELD = 15               # Expert 4.13 runtime 4000: field 15 = object name
SYSTEM_ID_LIMIT = 1000        # source IDs of system objects
LAYOUT_4_4 = 22               # fields of a 4000 record in Expert 4.4
DEFINITIONS = ('5001', '5002', '5003', '5004', '5005', '5006', '5007', '5008', '5009', '5010', '5011', '5012')
LISTS = ('8115', '8116', '8117')                 # command lists; IDs from GENERATED_MIN are QuadConfig's own
EXPERT_FILES = ('8001',)                         # the web server files of the Expert version itself
STRUCTURAL = ('4000', '4002') + ha.LOGIC + DEFINITIONS + LISTS + EXPERT_FILES   # not judged by count
GENERATED_MIN = 1000000000


def source_ids_of_project(raw):
    """Source object IDs (internal objects 11001 and bus objects 11002) of an .hs3 or .hs4 project file given as
    bytes, in the order of the file: Expert numbers the runtime objects 1, 2, 3, ... in this order, both kinds
    together."""
    ids, seen = [], set()
    for line in raw.decode('cp1252', 'replace').splitlines():
        if line.startswith(('11001|', '11002|')):
            f = line.split('|')
            if len(f) > 1 and f[1].strip().isdigit() and int(f[1]) not in seen:
                seen.add(int(f[1]))
                ids.append(int(f[1]))
    return ids


def _generated(rt):
    """QuadConfig's own objects and logic blocks (IDs from GENERATED_MIN): each QuadConfig version generates them
    from the QuadClient configuration, so their numbers and fields are not comparable across versions."""
    return rt.strip().isdigit() and int(rt) >= GENERATED_MIN


def _objects(rows, generated=False):
    """Runtime objects by ID: the project's own (default) or QuadConfig's (generated=True)."""
    return {r[1].strip(): r for r in rows if r[0] == '4000' and len(r) > 4 and _generated(r[1]) == generated}


def _trans_ko(files):
    data = files.get('OPT/QUAD/SYSTEM/TRANS_KO.TXT') or b''
    out = {}
    for line in data.decode('latin-1').splitlines():
        p = line.strip().split('|')
        if len(p) >= 2 and p[0].isdigit() and p[1].isdigit():
            out[p[1]] = int(p[0])
    return out


def object_keys(rows, files, project_ids=None, other_ids=None):
    """runtime object ID -> (source ID, evidence) for one side. other_ids: the other side's source IDs, used only
    to fill gaps between anchors whose size fits exactly."""
    objs = _objects(rows)
    keys = {}
    for rt, r in objs.items():
        if len(r) > SOURCE_ID_FIELD and r[SOURCE_ID_FIELD].strip().isdigit():
            keys[rt] = (int(r[SOURCE_ID_FIELD]), 'runtime field 22')
    if len(keys) == len(objs):
        return keys
    if project_ids and len(project_ids) == len(objs):
        for rt, sid in zip(sorted(objs, key=int), project_ids):
            keys.setdefault(rt, (sid, 'source project order'))
        return keys
    for rt, sid in _trans_ko(files).items():
        if rt in objs:
            keys.setdefault(rt, (sid, 'QuadClient TRANS_KO'))
    if other_ids:
        universe = sorted(set(other_ids))
        anchors = sorted((int(rt), k[0]) for rt, k in keys.items())
        bounds = [(0, -1)] + anchors + [(max([int(x) for x in objs] + [0]) + 1, 10 ** 12)]
        for (r0, s0), (r1, s1) in zip(bounds, bounds[1:]):
            gap = [str(r) for r in range(r0 + 1, r1) if str(r) in objs and str(r) not in keys]
            cand = [s for s in universe if s0 < s < s1]
            if gap and len(gap) == len(cand) and len(gap) == r1 - r0 - 1:
                for rt, sid in zip(gap, cand):
                    keys[rt] = (sid, 'anchored rank (inferred)')
    return keys


def translate(rows, keys):
    """Logic and alias rows with every object reference replaced by 'S<source ID>' (or 'R<runtime ID>' when the
    object has no key), so that the circuit can be compared across versions."""
    k = lambda v: 'QuadConfig' if _generated(v) else ('S%d' % keys[v.strip()][0]) if v.strip() in keys \
        else 'R' + v.strip()
    out = []
    for r in rows:
        r = list(r)
        if r[0] == '6003' and len(r) > 5 and r[4].strip() == '2':
            r[5] = k(r[5])
        elif r[0] == '6004' and len(r) > 3:
            r[3] = k(r[3])
        elif r[0] == '6005' and len(r) > 5 and r[3].strip() == '1':
            r[5] = k(r[5])
            if r[4].strip() == '2' and len(r) > 6:
                r[6] = k(r[6])
        elif r[0] == '8117' and len(r) > 5 and r[3].strip() == '1':       # a list command, laid out as in 6005
            r[5] = k(r[5])
            if r[4].strip() == '2' and len(r) > 6:
                r[6] = k(r[6])
        elif r[0] == '4002' and len(r) > 1:
            r[1] = k(r[1])
        out.append(r)
    return out


def compare_objects(ref_rows, exp_rows, kref, kexp):
    ro, eo = _objects(ref_rows), _objects(exp_rows)
    by_ref = {v[0]: rt for rt, v in kref.items()}
    by_exp = {v[0]: rt for rt, v in kexp.items()}
    common = sorted(set(by_ref) & set(by_exp))
    diffs = collections.defaultdict(list)
    n = min(LAYOUT_4_4, *(len(r) for r in list(ro.values()) + list(eo.values()))) if ro and eo else LAYOUT_4_4
    for sid in common:
        a, b = ro[by_ref[sid]], eo[by_exp[sid]]
        for i in range(2, max(len(a), len(b))):
            x = a[i].strip() if i < len(a) else None
            y = b[i].strip() if i < len(b) else None
            if x != y:
                diffs[i].append((sid, x, y))
    layout_wide, findings = {}, {}
    for i, lst in sorted(diffs.items()):
        pairs = collections.Counter((x, y) for _, x, y in lst)
        # a field outside the shorter layout, or one that every compared object changes the same way, is a
        # property of the versions; so is a field that one side leaves empty and the other fills (names, tags)
        empty_one_side = all((x in (None, '""', '')) != (y in (None, '""', '')) for _, x, y in lst)
        if i >= n or (len(pairs) == 1 and len(lst) == len(common)) or (i in (14, 15, 16, 17) and empty_one_side):
            layout_wide[str(i)] = {'objects': len(lst), 'examples': [{'reference': x, 'export': y}
                                                                    for (x, y) in list(pairs)[:3]]}
        else:
            findings[str(i)] = {'objects': len(lst), 'examples': [{'source_id': s, 'reference': x, 'export': y}
                                                                 for s, x, y in lst[:ha.LIST_LIMIT]]}
    ga = lambda objs, keys, sid_rt: collections.Counter(
        (sid, ha.prg.unquote(objs[rt][4])) for sid, rt in sid_rt.items() if ha.prg.unquote(objs[rt][4]))
    return {
        'reference': len(ro), 'export': len(eo), 'compared': len(common),
        'quadconfig_objects': {'reference': len(_objects(ref_rows, True)), 'export': len(_objects(exp_rows, True))},
        'without_key': {'reference': sorted((rt for rt in ro if rt not in kref), key=int)[:ha.LIST_LIMIT],
                        'export': sorted((rt for rt in eo if rt not in kexp), key=int)[:ha.LIST_LIMIT],
                        'reference_count': sum(1 for rt in ro if rt not in kref),
                        'export_count': sum(1 for rt in eo if rt not in kexp)},
        'key_evidence': {'reference': dict(collections.Counter(v[1] for v in kref.values())),
                         'export': dict(collections.Counter(v[1] for v in kexp.values()))},
        'renumbered': sum(1 for s in common if by_ref[s] != by_exp[s]),
        'only_reference': sorted(set(by_ref) - set(by_exp))[:ha.LIST_LIMIT],
        'only_export': sorted(set(by_exp) - set(by_ref))[:ha.LIST_LIMIT],
        'only_reference_count': len(set(by_ref) - set(by_exp)),
        'only_export_count': len(set(by_exp) - set(by_ref)),
        'field_differences': findings,
        'version_specific_fields': layout_wide,
        'group_addresses': ha.counter_diff(ga(ro, kref, {s: by_ref[s] for s in common}),
                                           ga(eo, kexp, {s: by_exp[s] for s in common}), key=repr),
    }


def system_objects(ref_rows, exp_rows, kref, kexp):
    """System objects by source ID: in both, only in the reference (dropped by the export's version) or only in
    the export (added). The export's object name is shown where its runtime keeps one (Expert 4.13)."""
    ro, eo = _objects(ref_rows), _objects(exp_rows)
    sref = {v[0] for v in kref.values() if v[0] < SYSTEM_ID_LIMIT}
    sexp = {v[0]: rt for rt, v in kexp.items() if v[0] < SYSTEM_ID_LIMIT}
    name = lambda sid: ha.prg.unquote(eo[sexp[sid]][NAME_FIELD]) if sid in sexp and len(eo[sexp[sid]]) > NAME_FIELD \
        else None
    complete = len(kref) == len(ro) and len(kexp) == len(eo)
    return {'complete': complete, 'both': sorted(sref & set(sexp)), 'only_reference': sorted(sref - set(sexp)),
            'only_export': [{'source_id': s, 'export_name': name(s)} for s in sorted(set(sexp) - sref)],
            'export_names': {str(s): name(s) for s in sorted(sexp) if name(s)},
            'note': 'the role of a system object follows from its source ID; check the uses of IDs whose name '
                    'changed between versions (step 06 README: objects 37 and 38 swap their names in 4.13)'}


def common_layout(ra, rb, code):
    """Rows of one record type on both sides cut to the field count both versions write; returns the cut rows
    and how many rows lost extra trailing fields (a field one version adds, such as a source ID)."""
    la = [r for r in ra if r[0] == code]
    lb = [r for r in rb if r[0] == code]
    if not la or not lb:
        return la, lb, {}
    n = min(max(len(r) for r in la), max(len(r) for r in lb))
    cut = {'reference': sum(1 for r in la if len(r) > n), 'export': sum(1 for r in lb if len(r) > n), 'fields': n}
    return [r[:n] for r in la], [r[:n] for r in lb], cut if cut['reference'] or cut['export'] else {}


def compare_definitions(ra, rb):
    """Logic module definitions (5001-5012) per module. Each Expert version compiles its own definition of a
    built-in module, so a difference is reported for review, not judged."""
    def defs(rows):
        out = collections.defaultdict(list)
        for r in rows:
            if r[0] in DEFINITIONS and len(r) > 1:
                out[r[1].strip()].append('|'.join(x.strip() for x in r))
        return out
    used = lambda rows: {r[2].strip() for r in rows if r[0] == '6001' and len(r) > 2}
    da, db = defs(ra), defs(rb)
    both = used(ra) & used(rb)
    num = lambda x: int(x) if x.isdigit() else 0
    return {'used_equal': sum(1 for m in both if da.get(m) == db.get(m)),
            'used_different': sorted((m for m in both if da.get(m) != db.get(m)), key=num),
            'only_reference_defined': sorted(set(da) - set(db), key=num),
            'only_export_defined': sorted(set(db) - set(da), key=num)}


def compare_lists(ra, rb):
    """Command lists made by the user (ID below GENERATED_MIN), objects by source ID, cut to the common layout.
    Lists that QuadConfig generates are counted only: they exist when the QuadClient part is compiled."""
    out = {'generated': {}, 'layout_cut': {}}
    for code in LISTS:
        user = lambda rows: [r for r in rows if r[0] == code and not (r[1].strip().isdigit()
                                                                     and int(r[1]) >= GENERATED_MIN)]
        out['generated'][code] = {'reference': sum(1 for r in ra if r[0] == code) - len(user(ra)),
                                  'export': sum(1 for r in rb if r[0] == code) - len(user(rb))}
        la, lb, cut = common_layout(user(ra), user(rb), code)
        if cut:
            out['layout_cut'][code] = cut
        out[code] = ha.counter_diff(collections.Counter('|'.join(x.strip() for x in r) for r in la),
                                    collections.Counter('|'.join(x.strip() for x in r) for r in lb))
    return out


def compare_record_types(ref, exp):
    a = collections.Counter(ha.code_of(x) for x in ref['records'])
    b = collections.Counter(ha.code_of(x) for x in exp['records'])
    only_a = sorted(t for t in a if t not in b)
    only_b = sorted(t for t in b if t not in a)
    shared = {t: {'reference': a[t], 'export': b[t]} for t in sorted(set(a) & set(b))
              if a[t] != b[t] and t not in ha.GENERATED and t not in STRUCTURAL}
    return {'version_specific': {'only_reference': {t: a[t] for t in only_a}, 'only_export': {t: b[t] for t in only_b}},
            'count_differences': shared, 'equal_types': sum(1 for t in set(a) & set(b) if a[t] == b[t])}


def compare_network(ra, rb):
    """Network settings (8007: access, address, netmask, gateway, DNS 1 and 2, HTTP port, ...) and the device portal
    (4047) by content. The access value is numbered differently by each version (Expert 4.13: 100 + its "Portal"
    setting) and is shown, not compared; "dhcp;" in an address field is Expert 4.13's DHCP."""
    one = lambda rows, c: next((tuple(x.strip().strip('"') for x in r[1:]) for r in rows if r[0] == c), None)
    na, nb = one(ra, '8007'), one(rb, '8007')
    out = {'access': {'reference': na[0] if na else None, 'export': nb[0] if nb else None}, 'differences': []}
    if na and nb:
        for i, what in ((1, 'IP address'), (2, 'netmask'), (3, 'gateway'), (4, 'DNS 1'), (5, 'DNS 2'),
                        (6, 'HTTP port')):
            x, y = (na[i] if i < len(na) else None), (nb[i] if i < len(nb) else None)
            if x != y:
                out['differences'].append('%s differs%s' % (what, ' (DHCP in the export)' if y == 'dhcp;' else ''))
    elif na or nb:
        out['differences'].append('network settings (8007) on one side only')
    pa, pb = one(ra, '4047'), one(rb, '4047')
    if pa != pb:
        out['differences'].append('device portal (4047): %s' % ('only in reference' if pa and not pb else
                                                                'only in export' if pb and not pa else 'differs'))
    return out


def _base(template):
    """'1-118_1' -> '1-118': the template without the variant number."""
    return (template or '').split('_', 1)[0]


def _value(v):
    """A parameter value compared across template versions: yes/no and 0/1 are the same."""
    t = (v or '').strip().lower()
    return {'true': '1', 'false': '0'}.get(t, (v or '').strip())


def export_templates(quad):
    """QuadConfig device templates of the export's Expert (its quad folder): {template id: template}."""
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / '03-reconstruction'))
    import quad_project
    return quad_project, quad_project.load_templates(pathlib.Path(quad) / 'templates' / 'data')


def quad_functionality(ref, exp, kref=None, kexp=None, templates=None):
    """The QuadClient compared for what it does across Expert versions: every connection (function, slot, object
    by group address, else by source object ID through kref / kexp, the runtime ID -> source ID maps of
    object_keys) of the reference must be in the export; parameters are compared by value (yes/no = 1/0), and a
    parameter that only one side's template version has (none of that side's functions of that template set it)
    is version-specific, not a finding. A connection to one of QuadConfig's own objects counts as a connection to
    that kind of object (each QuadConfig version generates and numbers them itself). templates: (quad_project,
    export_templates) of the export's Expert; with them a reference value that the export compiles empty because
    the function's own settings hide the parameter in the newer template is "unused", not a finding."""
    qa, qb = ha.quad_view(ref), ha.quad_view(exp)
    if not qa or not qb or 'error' in qa or 'error' in qb:
        return None

    def target(l, keys):
        t = ha.link_target(l)
        if t.startswith('internal:') and _generated(t[9:]):
            return 'internal:QuadConfig'
        if t.startswith('internal:') and keys and t[9:] in keys:
            return 'source:%d' % keys[t[9:]][0]
        return t

    def conns(q, keys):
        return collections.Counter((f['name'], f['template'], l['slot'] or '', target(l, keys))
                                   for f in q['functions'] for l in f['connections'] if l.get('quad_id') is not None)

    def params(q):
        return collections.Counter((f['name'], _base(f['template']), p['parameter'] or '', _value(p['value']))
                                   for f in q['functions'] for p in f['parameters'])

    def known(q):
        return {(_base(f['template']), p['parameter'] or '') for f in q['functions'] for p in f['parameters']}
    ca, cb = conns(qa, kref), conns(qb, kexp)
    ref_slots = {(_base(t), sl) for _, t, sl, _ in ca}
    # a slot the reference's template version does not use, which QuadConfig links to its own objects: the newer
    # template's addition, generated by QuadConfig itself
    vs_conn = collections.Counter({k: n for k, n in (cb - ca).items()
                                   if k[3] == 'internal:QuadConfig' and (_base(k[1]), k[2]) not in ref_slots})
    pa, pb = params(qa), params(qb)
    ka, kb = known(qa), known(qb)
    only_ref, only_exp = pa - pb, pb - pa
    vs_ref = collections.Counter({k: n for k, n in only_ref.items() if (k[1], k[2]) not in kb})
    vs_exp = collections.Counter({k: n for k, n in only_exp.items() if (k[1], k[2]) not in ka})
    unused_ref, unused_exp = collections.Counter(), collections.Counter()
    if templates:
        qp, tpls = templates
        efn = {f['name']: f for f in qb['functions']}
        for k, n in (only_ref - vs_ref).items():
            f = efn.get(k[0])
            if not f:
                continue
            tpl = tpls.get(f['template']) or tpls.get(_base(f['template']))
            vals = {p['parameter']: p['value'] for p in f['parameters']}
            if tpl and vals.get(k[2]) == '' and k[2] in qp.hidden_parameters(tpl, vals):
                unused_ref[k] += n
                unused_exp[(k[0], k[1], k[2], '')] += n
    return {
        'connections_missing_in_export': ha.counter_diff(ca, cb, key=repr)['only_reference'],
        'connections_missing_in_export_count': sum((ca - cb).values()),
        'connections_only_in_export_count': sum((cb - ca - vs_conn).values()),
        'connections_version_specific': _sum_by(collections.Counter(
            {(None, _base(k[1]), k[2], k[0]): n for k, n in vs_conn.items()})),
        'connections_reference': sum(ca.values()), 'connections_export': sum(cb.values()),
        'parameters': ha.counter_diff(only_ref - vs_ref - unused_ref, only_exp - vs_exp - unused_exp, key=repr),
        'parameters_unused': _sum_by(unused_ref),
        'parameters_version_specific': {
            'only_reference': sorted({'%s %s' % (k[1], k[2]) for k in vs_ref}),
            'only_export': sorted({'%s %s' % (k[1], k[2]) for k in vs_exp})},
    }


def _sum_by(counter):
    out = collections.Counter()
    for k, n in counter.items():
        out['%s %s' % (k[1], k[2])] += n
    return dict(sorted(out.items()))


def migration_audit(export_raw, reference_raw, reference_project=None, export_project=None, export_quad=None):
    exp, ref = ha.load_source(export_raw), ha.load_source(reference_raw)
    rr, er = ha.fields_of(ref['records']), ha.fields_of(exp['records'])
    pr = source_ids_of_project(reference_project) if reference_project else None
    pe = source_ids_of_project(export_project) if export_project else None
    kexp = object_keys(er, exp['files'], pe)
    kref = object_keys(rr, ref['files'], pr, [v[0] for v in kexp.values()])
    if len(kexp) < len(_objects(er)):
        kexp = object_keys(er, exp['files'], pe, [v[0] for v in kref.values()])
    tr, te = translate(rr, kref), translate(er, kexp)
    la, lb, logic_cut = common_layout(tr, te, '6001')
    tr = [r for r in tr if r[0] != '6001'] + la
    te = [r for r in te if r[0] != '6001'] + lb
    logic = ha.compare_logic(tr, te)
    logic['layout_cut'] = logic_cut
    aliases = lambda rows: collections.Counter(tuple(x.strip() for x in r[1:]) for r in rows if r[0] == '4002')
    report = {
        'schema': ha.SCHEMA + '-migration', 'schema_version': 1, 'tool': ha.TOOL, 'tool_version': ha.TOOL_VERSION,
        'mode': 'migration',
        'sources': {side: {'kind': s['kind'], 'sha256': s['sha256'], 'bytes': s['bytes'], 'records': len(s['records']),
                           'object_fields': sorted({len(r) for r in rows if r[0] == '4000'}),
                           'problem_count': len(s['problems'])}
                    for side, s, rows in (('export', exp, er), ('reference', ref, rr))},
        'objects': compare_objects(rr, er, kref, kexp),
        'system_objects': system_objects(rr, er, kref, kexp),
        'aliases': ha.counter_diff(aliases(translate(rr, kref)), aliases(translate(er, kexp)), key=repr),
        'logic': logic,
        'module_definitions': compare_definitions(rr, er),
        'command_lists': compare_lists(tr, te),
        'expert_files': {c: {'reference': sum(1 for r in rr if r[0] == c), 'export': sum(1 for r in er if r[0] == c)}
                         for c in EXPERT_FILES},
        'quadclient': ha.compare_quad(ref, exp),
        'quadclient_functionality': quad_functionality(ref, exp, kref, kexp,
                                                       export_templates(export_quad) if export_quad else None),
        'record_types': compare_record_types(ref, exp),
        'network': compare_network(rr, er),
        'export_quad': bool(export_quad),
    }
    report['findings'] = findings(report)
    report['unjudged_findings'] = unjudged(report)
    report['note'] = ('Migration comparison by source object ID. The source ID rules are observed on the vendor '
                      'sample (Expert 4.4 and 4.13), not documented by the vendor. Matching structures are not proof '
                      'that the installation behaves the same.')
    return report


def findings(r):
    out = []
    o = r['objects']
    # with objects that have no source ID on one side, "only on one side" is not determined (unjudged)
    if (o['only_reference_count'] or o['only_export_count']) and r['system_objects']['complete']:
        sysr = len(r['system_objects']['only_reference'])
        syse = len(r['system_objects']['only_export'])
        n_ref, n_exp = o['only_reference_count'] - sysr, o['only_export_count'] - syse
        if n_ref or n_exp:
            out.append('objects: %d only in reference, %d only in export (system objects not counted)' % (n_ref, n_exp))
    for i, d in o['field_differences'].items():
        out.append('objects: field %s differs for %d object(s)' % (i, d['objects']))
    g = o['group_addresses']
    if g['only_reference_count'] or g['only_export_count']:
        out.append('group addresses: %d only in reference, %d only in export' % (g['only_reference_count'],
                                                                                g['only_export_count']))
    if r['aliases']['only_reference_count'] or r['aliases']['only_export_count']:
        out.append('aliases (4002): %d only in reference, %d only in export'
                   % (r['aliases']['only_reference_count'], r['aliases']['only_export_count']))
    if r['logic']['verdict'] != 'isomorphic':
        lg = r['logic']
        out.append('logic: %s%s' % (lg['verdict'], ' (%d reference and %d export instance(s) without an equivalent)'
                                     % (lg['unmatched_instance_counts']['reference'],
                                        lg['unmatched_instance_counts']['export'])
                                     if lg.get('unmatched_instance_counts') else ''))
    for d in r.get('network', {}).get('differences', []):
        out.append('network settings: ' + d)
    q = r['quadclient']
    qf = r.get('quadclient_functionality')
    if 'functions' in q:
        if q['functions']['only_reference_count'] or q['functions']['only_export_count']:
            out.append('QuadClient functions: %d only in reference, %d only in export'
                       % (q['functions']['only_reference_count'], q['functions']['only_export_count']))
        if qf and qf['connections_missing_in_export_count']:
            out.append('QuadClient connections: %d of %d reference connection(s) missing in the export (function, '
                       'slot, object)' % (qf['connections_missing_in_export_count'], qf['connections_reference']))
        if qf and qf['connections_only_in_export_count']:
            out.append('QuadClient connections: %d connection(s) only in the export'
                       % qf['connections_only_in_export_count'])
        pd = qf['parameters'] if qf else q['parameters']
        if pd['only_reference_count'] or pd['only_export_count']:
            out.append('QuadClient parameters: %d value(s) only in reference, %d only in export (parameters both '
                       'template versions have)%s' % (pd['only_reference_count'], pd['only_export_count'],
                                                      '' if r.get('export_quad') else '; give --export-quad to see '
                                                      'which the function\'s own settings hide in the newer template'))
    elif q.get('reference_present') != q.get('export_present') or q.get('error'):
        out.append('QuadClient: %s' % (q.get('error') or 'present on one side only'))
    for code in LISTS:
        d = r['command_lists'][code]
        if d['only_reference_count'] or d['only_export_count']:
            out.append('command lists %s: %d line(s) only in reference, %d only in export (user lists, objects by '
                       'source ID)' % (code, d['only_reference_count'], d['only_export_count']))
    for t, c in r['record_types']['count_differences'].items():
        out.append('record type %s: %d in reference, %d in export' % (t, c['reference'], c['export']))
    return out


def unjudged(r):
    out = []
    o = r['objects']
    for side in ('reference', 'export'):
        if o['without_key']['%s_count' % side]:
            out.append('objects: %d %s object(s) without a source ID; not compared (give --%s-source)'
                       % (o['without_key']['%s_count' % side], side, side))
    q = o.get('quadconfig_objects') or {}
    if q.get('reference') or q.get('export'):
        out.append('objects: QuadConfig\'s own objects (IDs from %d): %d in reference, %d in export; each QuadConfig '
                   'version generates them from the QuadClient configuration, so they are not compared one by one '
                   '(in the logic they count as one kind of object)' % (GENERATED_MIN, q.get('reference', 0),
                                                                          q.get('export', 0)))
    inferred = sum(n for s in ('reference', 'export') for e, n in o['key_evidence'][s].items() if 'inferred' in e)
    if inferred:
        out.append('objects: %d source ID(s) inferred by the anchored rank rule' % inferred)
    cut = r['logic'].get('layout_cut')
    if cut:
        out.append('logic: 6001 cut to %d fields; %d export and %d reference block(s) carry an extra field '
                   '(Expert 4.13: the source ID of the logic block)' % (cut['fields'], cut['export'], cut['reference']))
    md = r['module_definitions']
    if md['used_different']:
        out.append('logic modules: %d used module(s) defined differently (each Expert version compiles its own '
                   'definition of a built-in module; check custom ones): %s' % (len(md['used_different']),
                                                                               ', '.join(md['used_different'][:20])))
    for code, g in r['command_lists']['generated'].items():
        if g['reference'] != g['export']:
            out.append('command lists %s generated by QuadConfig: %d in reference, %d in export (they exist once the '
                       'QuadClient part is compiled)' % (code, g['reference'], g['export']))
    for code, c in r['command_lists']['layout_cut'].items():
        out.append('command lists %s cut to %d fields (an extra field on one side)' % (code, c['fields']))
    for code, c in r['expert_files'].items():
        if c['reference'] != c['export']:
            out.append('Expert web server files (%s): %d in reference, %d in export (version-specific)'
                       % (code, c['reference'], c['export']))
    s = r['system_objects']
    if not s['complete']:
        out.append('system objects: not every reference object has a source ID, so added and dropped system '
                   'objects cannot be determined (give --reference-source)')
    elif s['only_reference'] or s['only_export']:
        out.append('system objects: %d only in reference (dropped), %d only in export (added); see system_objects'
                   % (len(s['only_reference']), len(s['only_export'])))
    qf = r.get('quadclient_functionality')
    if qf and (qf['parameters_version_specific']['only_reference'] or qf['parameters_version_specific']['only_export']):
        out.append('QuadClient parameters that only one template version has (version-specific): reference %s; '
                   'export %s' % (', '.join(qf['parameters_version_specific']['only_reference'][:20]) or '-',
                                  ', '.join(qf['parameters_version_specific']['only_export'][:20]) or '-'))
    if qf and qf.get('connections_version_specific'):
        out.append('QuadClient connections only in the export on slots of the newer template that QuadConfig links to '
                   'its own objects (version-specific): %s' % ', '.join('%s (%d)' % kv for kv in
                                                                       qf['connections_version_specific'].items()))
    if qf and qf.get('parameters_unused'):
        out.append('QuadClient parameters: %d reference value(s) compiled empty in the export because the function\'s '
                   'own settings hide them in the newer template (not used): %s'
                   % (sum(qf['parameters_unused'].values()),
                      ', '.join('%s (%d)' % kv for kv in qf['parameters_unused'].items())))
    vs = r['record_types']['version_specific']
    if vs['only_reference'] or vs['only_export']:
        out.append('record types on one side only (version-specific): reference %s; export %s'
                   % (', '.join(vs['only_reference']) or '-', ', '.join(vs['only_export']) or '-'))
    for i, d in o['version_specific_fields'].items():
        out.append('objects: field %s differs the same way for %d object(s) (version-specific)' % (i, d['objects']))
    return out


# --------------------------------------------------------------------------- self-test

def _obj(rt, sid=None, ga='', name=''):
    f = ['4000', str(rt), '2', '1', '"%s"' % ga, '0', '0', '1', '0', '""', '0', '0', '0', '0', '""', '""', '""', '""',
         '0', '0', '0', '0']
    if sid is not None:                   # 4.13 layout: names, tags, source ID
        f[15] = '"%s"' % name
        f[18] = '1'
        f += [str(sid), '0', '1', '0']
    return '|'.join(f)


def run_self_test():
    # reference (4.4 layout): sources 5, 6, 1000, 1001, 1002 -> runtime 1..5; the QuadClient maps 1000 and 1002
    ref = [_obj(1), _obj(2), _obj(3, ga='1/1/1'), _obj(4), _obj(5),
           '6001|1|9001|0|0', '6003|1|1|0|2|3', '6004|1|1|5', '6001|2|9001|0|0', '6003|2|1|0|3|1|1', '4002|4|"2/2/2"']
    # export (4.13 layout): a new system object 40 shifts every runtime ID after it; logic renumbered too
    exp = [_obj(1, 5, name='System'), _obj(2, 6), _obj(3, 40, name='New'), _obj(4, 1000, '1/1/1'), _obj(5, 1001),
           _obj(6, 1002), '6001|7|9001|0|0', '6003|7|1|0|2|4', '6004|7|1|6', '6001|8|9001|0|0', '6003|8|1|0|3|7|1',
           '4002|5|"2/2/2"']
    trans = {'OPT/QUAD/SYSTEM/TRANS_KO.TXT': b'1000|3\r\n1002|5\r\n'}
    proj = b'1001|x\r\n' + b''.join(b'11001|%d|x\r\n' % s for s in (5, 6, 1000, 1001, 1002))
    checks = []
    strict = ha.audit(ha.build_hst(exp, {}), ha.build_hst(ref, {}))
    checks.append(('strict audit sees the shift as differences', strict['logic']['verdict'] != 'isomorphic'))
    r = migration_audit(ha.build_hst(exp, {}), ha.build_hst(ref, {}), reference_project=proj)
    checks += [
        ('source project order gives every reference object its source ID',
         r['objects']['key_evidence']['reference'] == {'source project order': 5}),
        ('the order of the project file counts, not the order of the IDs',
         source_ids_of_project(b'11001|1002|x\r\n11001|5|x\r\n11001|1000|x\r\n11001|5|y\r\n') == [1002, 5, 1000]),
        ('4.13 runtime field 22 gives every export object its source ID',
         r['objects']['key_evidence']['export'] == {'runtime field 22': 6}),
        ('logic isomorphic once objects are compared by source ID', r['logic']['verdict'] == 'isomorphic'),
        ('aliases equal by source ID', r['aliases']['only_reference_count'] == 0),
        ('objects renumbered, not different', r['objects']['renumbered'] == 3 and not r['objects']['field_differences']),
        ('added system object reported as version-specific, not a finding',
         r['system_objects']['only_export'] == [{'source_id': 40, 'export_name': 'New'}]
         and not any('objects:' in f for f in r['findings'])),
        ('fields the newer version always fills are version-specific',
         '15' in r['objects']['version_specific_fields'] and '18' in r['objects']['version_specific_fields']),
        ('no findings for a faithful migration', r['findings'] == []),
    ]
    # without the project: TRANS_KO anchors, the gap between them inferred from the export's source IDs
    r2 = migration_audit(ha.build_hst(exp, {}), ha.build_hst(ref, trans))
    ev = r2['objects']['key_evidence']['reference']
    checks.append(('TRANS_KO anchors and an exact gap inferred; the rest stays without a key',
                   ev.get('QuadClient TRANS_KO') == 2 and ev.get('anchored rank (inferred)') == 1
                   and r2['objects']['without_key']['reference_count'] == 2
                   and any('without a source ID' in u for u in r2['unjudged_findings'])))
    # a real change is still found: another group address and a changed logic link
    exp_bad = [x.replace('"1/1/1"', '"1/1/9"') for x in exp]
    exp_bad = [x if x != '6003|7|1|0|2|4' else '6003|7|1|0|2|5' for x in exp_bad]
    r3 = migration_audit(ha.build_hst(exp_bad, {}), ha.build_hst(ref, {}), reference_project=proj)
    checks += [('changed group address found', any('group addresses' in f for f in r3['findings'])
                and '4' in r3['objects']['field_differences']),
               ('changed logic link found', r3['logic']['verdict'] == 'different')]
    # QuadClient across template versions: new parameters and yes/no -> 0/1 are not findings, a lost link is
    def fn(name, tpl, links, pars):
        return {'name': name, 'template': tpl, 'parameters': [{'parameter': k, 'value': v} for k, v in pars],
                'connections': [{'slot': sl, 'quad_id': 1, 'group_address': ga, 'object_id': None} for sl, ga in links]}
    qa = {'functions': [fn('Fan', '1-118_1', [('slot_switch', '1/1/1'), ('slot_feedback', '1/1/2')],
                           [('par_use_state', 'true'), ('par_old', '1')])]}
    qb = {'functions': [fn('Fan', '1-118_1', [('slot_switch', '1/1/1'), ('slot_feedback', '1/1/2')],
                           [('par_use_state', '1'), ('par_use_pin', '3')])]}
    qc = {'functions': [fn('Fan', '1-118_1', [('slot_switch', '1/1/1')], [('par_use_state', '0')])]}
    saved = ha.quad_view
    ha.quad_view = lambda src: src
    try:
        good, bad = quad_functionality(qa, qb), quad_functionality(qa, qc)
        # an internal object (no group address) linked by runtime ID, shifted by an added system object
        qi_ref = {'functions': [{'name': 'Lamp', 'template': '0-1_2', 'parameters': [],
                                 'connections': [{'slot': 'dim_s', 'quad_id': 1, 'group_address': '', 'object_id': 7}]}]}
        qi_exp = {'functions': [{'name': 'Lamp', 'template': '0-1_2', 'parameters': [],
                                 'connections': [{'slot': 'dim_s', 'quad_id': 1, 'group_address': '', 'object_id': 8}]}]}
        shifted = quad_functionality(qi_ref, qi_exp, {'7': (20062, '')}, {'8': (20062, '')})
        qg_ref = {'functions': [{'name': 'RGB', 'template': '1-120', 'parameters': [],
                                 'connections': [{'slot': 'slot_color', 'quad_id': 1, 'group_address': '',
                                                  'object_id': 1000001005}]}]}
        qg_exp = {'functions': [{'name': 'RGB', 'template': '1-120', 'parameters': [],
                                 'connections': [{'slot': 'slot_color', 'quad_id': 1, 'group_address': '',
                                                  'object_id': 1000001011}]}]}
        generated = quad_functionality(qg_ref, qg_exp)
        qg_new = {'functions': [dict(qg_exp['functions'][0], connections=qg_exp['functions'][0]['connections'] + [
            {'slot': 'slot_ct2ui', 'quad_id': 2, 'group_address': '', 'object_id': 1000001012}])]}
        added = quad_functionality(qg_ref, qg_new)
        tpl = {'params': {'par_mode': ('SELECT', '1', [('par_on', 'selection', '1')]), 'par_on': ('TEXT', '#ON', [])},
               'slots': []}

        class _QP:
            @staticmethod
            def hidden_parameters(t, v):
                return {'par_on'} if v.get('par_mode') != '1' else set()
        qh_ref = {'functions': [fn('Dim', '1-102', [], [('par_mode', '2'), ('par_on', 'ON')])]}
        qh_exp = {'functions': [fn('Dim', '1-102', [], [('par_mode', '2'), ('par_on', '')])]}
        hidden = quad_functionality(qh_ref, qh_exp, templates=(_QP, {'1-102': tpl}))
        hidden_plain = quad_functionality(qh_ref, qh_exp)
        unkeyed = quad_functionality(qi_ref, qi_exp)
    finally:
        ha.quad_view = saved
    checks.append(('QuadClient: a link to one of QuadConfig\'s own objects counts as a link to that kind of object',
                   generated['connections_missing_in_export_count'] == 0))
    checks.append(('QuadClient: a new slot that QuadConfig links to its own object is version-specific',
                   added['connections_only_in_export_count'] == 0
                   and added['connections_version_specific'] == {'1-120 slot_ct2ui': 1}))
    checks.append(('QuadClient: a value the export compiles empty because the function\'s settings hide it is unused '
                   '(with the export\'s templates), a finding without them',
                   hidden['parameters']['only_reference_count'] == 0 and hidden['parameters_unused'] == {'1-102 par_on': 1}
                   and hidden_plain['parameters']['only_reference_count'] == 1))
    checks.append(('QuadClient: an internal object is compared by its source ID, not its runtime ID',
                   shifted['connections_missing_in_export_count'] == 0
                   and unkeyed['connections_missing_in_export_count'] == 1))
    checks += [
        ('QuadClient: yes/no equals 0/1, and parameters of one template version only are version-specific',
         good['connections_missing_in_export_count'] == 0 and good['parameters']['only_export_count'] == 0
         and good['parameters_version_specific'] == {'only_reference': ['1-118 par_old'],
                                                     'only_export': ['1-118 par_use_pin']}),
        ('QuadClient: a lost connection and a changed value are found',
         bad['connections_missing_in_export_count'] == 1 and bad['parameters']['only_export_count'] == 1)]
    n44 = [['8007', '3', '"192.0.2.10"', '"255.255.255.0"', '"192.0.2.1"', '"192.0.2.53"', '"192.0.2.54"', '80', '500'],
           ['4047', '"portal.example.invalid"', '"my-home-name"']]
    n413 = [['8007', '101'] + n44[0][2:] + ['443', '0'], n44[1]]
    dhcp = [['8007', '106'] + ['"dhcp;"'] * 5 + ['80', '500', '443', '0']]
    checks += [('network: same addresses and portal across versions is no difference',
                compare_network(n44, n413)['differences'] == []),
               ('network: DHCP instead of the fixed address and a lost device portal are found',
                compare_network(n44, dhcp)['differences'][0] == 'IP address differs (DHCP in the export)'
                and 'device portal (4047): only in reference' in compare_network(n44, dhcp)['differences'])]
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return all(ok for _, ok in checks)


if __name__ == '__main__':
    import sys
    sys.exit(0 if run_self_test() else 1)
