#!/usr/bin/env python3
"""Checks and bookkeeping for a reconstructed Expert project (step 03). Offline; nothing is sent anywhere.

  * source integrity and decoder diagnostics of the input (tools 02 and 04), carried into the report;
  * system-object identity by role (status slots), datatype and value range, not by position alone;
  * source IDs and references of the generated project: collisions, duplicates and unresolved targets;
  * QuadClient object rights (USER_KO read/write user-group masks), independently of function connectivity;
  * structural verification of an HST written by Expert;
  * reconstruction stages: generated, Expert-checked, compiled, structurally audited, functionally verified.

  python3 recon_checks.py stage REPORT.json STAGE passed|failed --evidence TEXT
  python3 recon_checks.py verify-hst FILE.hst
  python3 recon_checks.py rights ORIGINAL(PRG.DAT|HST|decoded folder) EXPORT.hst
  python3 recon_checks.py --self-test
"""
import argparse
import datetime
import hashlib
import io
import json
import pathlib
import sys
import zipfile

STAGES = ('generated', 'expert_checked', 'compiled', 'structurally_audited', 'functionally_verified')
STATUSES = ('passed', 'failed', 'needs_review')
STAGE_MEANING = {
    'generated': 'HS3 project written by prg_to_hs3.py',
    'expert_checked': "Expert's own project check reports no errors (expert_env.py check)",
    'compiled': 'Expert exported an HST that passes the structural check (expert_env.py export, verify-hst)',
    'structurally_audited': 'hst_audit.py compared the HST with the original program download (objects, logic, '
                            'QuadClient, users, members) and every difference was reviewed; not functional proof',
    'functionally_verified': 'the owner tested the functions on the installation (manual; never set by a tool)',
}
INTEGRITY_KINDS = {'header_md5_mismatch', 'embedded_md5_failures'}


# --------------------------------------------------------------------------- stages

def new_stages():
    return {s: {'status': 'not done', 'meaning': STAGE_MEANING[s]} for s in STAGES}


def set_stage(report, stage, status, evidence, when=None):
    """Record a stage result: passed, failed or needs_review (a result that a person must judge, e.g. audit
    differences). A stage passes only when every earlier stage passed; a non-passed stage resets later ones."""
    if stage not in STAGES:
        raise ValueError('unknown stage %r (one of %s)' % (stage, ', '.join(STAGES)))
    if status not in STATUSES:
        raise ValueError('status must be one of %s' % ', '.join(STATUSES))
    if stage == 'functionally_verified' and status == 'passed' and not evidence.strip():
        raise ValueError('functional verification needs evidence of the test on the installation')
    stages = report.setdefault('stages', new_stages())
    earlier = STAGES[:STAGES.index(stage)]
    missing = [s for s in earlier if stages.get(s, {}).get('status') != 'passed']
    if status == 'passed' and missing:
        raise ValueError('stage %s cannot pass before %s' % (stage, ', '.join(missing)))
    stages[stage] = {'status': status, 'meaning': STAGE_MEANING[stage], 'evidence': evidence,
                     'when': when or datetime.datetime.now().isoformat(timespec='seconds')}
    if status != 'passed':                       # later stages no longer hold
        for s in STAGES[STAGES.index(stage) + 1:]:
            if stages.get(s, {}).get('status') == 'passed':
                stages[s] = {'status': 'not done', 'meaning': STAGE_MEANING[s],
                             'note': 'reset: earlier stage %s is %s' % (stage, status)}
    return report


def highest_stage(report):
    best = None
    for s in STAGES:
        if report.get('stages', {}).get(s, {}).get('status') != 'passed':
            break
        best = s
    return best


# --------------------------------------------------------------------------- input integrity

def summarize_source(kind, sha, size, problems):
    """Report section for the input: integrity separated from other decoder diagnostics."""
    integrity = [p for p in problems if p.get('kind') in INTEGRITY_KINDS]
    return {'kind': kind, 'sha256': sha, 'bytes': size, 'integrity_ok': not integrity,
            'integrity_problems': integrity, 'diagnostics': [p for p in problems if p.get('kind') not in INTEGRITY_KINDS]}


# --------------------------------------------------------------------------- system objects

def system_object_mismatch(src, obj, src_roles, rt_roles, datatype_to_source):
    """Why a template system object (source 11001 row) is not the model object (project_model.py) at the same
    position, or None. Checked: internal object, datatype, the value fields 4..8 (initial value, minimum, maximum,
    step, value list) and the role: whether the object is assigned to a status slot (source 10002, runtime
    status slots). datatype_to_source maps model datatypes to source codes (mapping profile)."""
    if obj['kind'] != 'internal':
        return 'runtime object %s is not internal' % obj['id']
    if datatype_to_source.get(obj['datatype']) != int(src[3]):
        return 'datatype %s is not the source code of runtime datatype %s' % (src[3], obj['datatype'])
    values = [obj['initial'], obj['minimum'], obj['maximum'], obj['step'], ','.join(obj['value_list'])]
    for k, b in zip(range(4, 9), values):
        a = src[k] if len(src) > k else ''
        if _num(a) != _num(b):
            return 'value field %d (%r) differs from the runtime value (%r)' % (k, a, b)
    # Role: a runtime object in a status slot must be a template object with a slot (10002). The reverse is not
    # required: not every source slot is compiled (observed: the ISDN lock slot is absent from runtime 4005).
    if obj['id'] in rt_roles and src[1] not in src_roles:
        return 'runtime object %s fills a status slot, template object %s has none' % (obj['id'], src[1])
    return None


def _num(v):
    try:
        return float(v.replace(',', '.')) if v not in ('', None) else 0.0
    except ValueError:
        return v


# --------------------------------------------------------------------------- IDs and references

# Record types whose field 1 is the record's own ID (one ID space, as Expert's own projects show).
OWN_ID = ('11001', '11002', '12001', '13001', '16100', '16200', '16300', '16301', '16400', '19001', '20100', '20101',
          '20107', '20109', '20110', '22000', '22500', '22700')
# (record type, field) -> record types the field must refer to. Fields that may hold 0 are allowed to.
REFERENCES = {
    ('11004', 2): ('11001', '11002'), ('11004', 3): ('11001', '11002'),
    ('12101', 1): ('12001',), ('19002', 1): ('19001',), ('19002', 7): ('11001', '11002'),
    ('22701', 2): ('22700',), ('22501', 2): ('22500',), ('22501', 7): ('11001', '11002'),
    ('22004', 2): ('22000',), ('22004', 7): ('11001', '11002'),
    ('16201', 2): ('16200',), ('16201', 4): ('11001', '11002'), ('16301', 2): ('16300',),
    ('16401', 2): ('16400',), ('16401', 4): ('11001', '11002'),
    ('20101', 2): ('20100',), ('20107', 2): ('20100',), ('20109', 2): ('20100',),
    ('20108', 2): ('20100',), ('20108', 3): ('20107',), ('20108', 7): ('11001', '11002'),
    ('20111', 2): ('20100',), ('20111', 3): ('20101',),
    ('20105', 2): ('20100',), ('20105', 4): ('20101', '20109'), ('20105', 6): ('20101', '20107'),
    ('20110', 2): ('20100',), ('20110', 3): ('20109',), ('20110', 7): ('11001', '11002'),
    ('20200', 1): ('20110',),
}


def validate_ids(lines, split):
    """Duplicate own IDs (across all OWN_ID types) and unresolved references in HS3 source lines."""
    rows = [split(l) for l in lines]
    owner = {}
    issues = []
    for f in rows:
        if f[0] in OWN_ID and len(f) > 1:
            if f[1] in owner:
                issues.append({'kind': 'duplicate_id', 'id': f[1], 'types': [owner[f[1]], f[0]]})
            else:
                owner[f[1]] = f[0]
    for f in rows:
        for (code, k), targets in REFERENCES.items():
            if f[0] != code or len(f) <= k or f[k] in ('', '0'):
                continue
            if owner.get(f[k]) not in targets:
                issues.append({'kind': 'unresolved_reference', 'record': code, 'field': k, 'id': f[k],
                               'expected': list(targets), 'found': owner.get(f[k])})
    # 20200: field 3 is the target class. 0 object (operation 1 copies the value of the object in field 6),
    # 2 camera, 3 data archive ('|0|0') or message archive ('|1|<message>'), 7 list (field 4), 11 IP telegram
    # (field 5). A 19002 list entry of type 11 names the IP telegram in field 8.
    objs = ('11001', '11002')
    for f in rows:
        if f[0] == '19002' and len(f) > 3 and f[3] == '11' and (len(f) <= 8 or owner.get(f[8]) != '22500'):
            issues.append({'kind': 'unresolved_reference', 'record': '19002', 'field': 8,
                           'id': f[8] if len(f) > 8 else '', 'expected': ['22500'],
                           'found': owner.get(f[8]) if len(f) > 8 else None})
    for f in rows:
        if f[0] != '20200' or len(f) < 5:
            continue
        cls = f[3]
        if cls == '0':
            wanted = [(4, objs)] + ([(6, objs)] if len(f) > 6 and f[5] == '1' else [])
        elif cls == '2':
            wanted = [(4, ('16100',))]
        elif cls == '7':
            wanted = [(4, ('19001',))]
        elif cls == '11':
            wanted = [(5, ('22500',))]
        elif cls == '3':
            wanted = [(4, ('16200',) if len(f) < 6 or f[5] != '1' else ('16300',))]
            if len(f) > 6 and f[5] == '1':
                wanted.append((6, ('16301',)))
        else:
            issues.append({'kind': 'unknown_command_target', 'record': '20200', 'field': 3, 'id': f[1], 'class': cls})
            continue
        for k, targets in wanted:
            if len(f) <= k or owner.get(f[k]) not in targets:
                issues.append({'kind': 'unresolved_reference', 'record': '20200', 'field': k,
                               'id': f[k] if len(f) > k else '', 'expected': list(targets),
                               'found': owner.get(f[k]) if len(f) > k else None})
    return issues


# --------------------------------------------------------------------------- QuadClient rights

RIGHTS_FILE = 'OPT/QUAD/SYSTEM/USER_KO.TXT'
ALL = (1 << 60) - 1


def object_rights(files):
    """USER_KO register -> {QuadClient object: (read groups, write groups)}, or None without a register."""
    data = next((v for k, v in files.items() if k.upper().replace('\\', '/').endswith('QUAD/SYSTEM/USER_KO.TXT')), None)
    if data is None:
        return None
    out = {}
    for line in data.decode('ascii', 'replace').splitlines():
        f = line.strip().split('|')
        if len(f) == 3 and all(x.isdigit() for x in f):
            out[f[0]] = (int(f[1]), int(f[2]))
    return out


def rights_summary(rights):
    if rights is None:
        return None
    restricted = {k: v for k, v in rights.items() if v != (ALL, ALL)}
    return {'objects': len(rights), 'all_groups': len(rights) - len(restricted), 'restricted': len(restricted)}


def compare_rights(ref, exp):
    """Differences in object rights between the original and an export (keys are QuadClient object IDs)."""
    if ref is None or exp is None:
        return {'comparable': False}
    changed = sorted((k for k in set(ref) & set(exp) if ref[k] != exp[k]), key=int)
    return {'comparable': True, 'reference': rights_summary(ref), 'export': rights_summary(exp),
            'only_reference': sorted(set(ref) - set(exp), key=int), 'only_export': sorted(set(exp) - set(ref), key=int),
            'changed': [{'object': k, 'reference': ref[k], 'export': exp[k]} for k in changed],
            'widened': [k for k in changed if (ref[k][0] | exp[k][0]) != ref[k][0] or (ref[k][1] | exp[k][1]) != ref[k][1]]}


# --------------------------------------------------------------------------- HST structure

HST_INFO_KEYS = ('FW', 'HS1', 'HS2')


def verify_hst(raw):
    """Structural problems of an HST (outer ZIP with info.dat and a nested hs.dat ZIP with stamm.dat), [] if none."""
    problems = []
    try:
        outer = zipfile.ZipFile(io.BytesIO(raw))
        bad = outer.testzip()
    except (zipfile.BadZipFile, EOFError, ValueError) as exc:
        return ['not a complete ZIP archive (%s)' % exc]
    if bad:
        problems.append('damaged member %s' % bad)
    names = outer.namelist()
    if 'hs.dat' not in names and 'project/stamm.dat' in names:
        # Expert 4.13: one flat archive; every record file has a SHA-256 "<file>.hash" member
        for need in ('project/stamm.dat', 'project/version.dat'):
            if names.count(need) != 1:
                problems.append('%s present %d times' % (need, names.count(need)))
        for name in names:
            if name.endswith('.hash'):
                want = outer.read(name).decode('latin-1').split()[:1]
                if name[:-5] not in names:
                    problems.append('%s has no file' % name)
                elif want != [hashlib.sha256(outer.read(name[:-5])).hexdigest()]:
                    problems.append('%s does not match its file' % name)
        if not problems and not any(l[:4].isdigit() for l in outer.read('project/stamm.dat').decode('latin-1').splitlines()):
            problems.append('stamm.dat holds no records')
        return problems
    for need in ('info.dat', 'hs.dat'):
        if names.count(need) != 1:
            problems.append('%s present %d times' % (need, names.count(need)))
    if problems:
        return problems
    hs = outer.read('hs.dat')
    info = outer.read('info.dat').decode('latin-1')
    keys = dict(l.split('=', 1) for l in info.replace('\r', '').split('\n') if '=' in l)
    for k in HST_INFO_KEYS:
        if k not in keys:
            problems.append('info.dat has no %s' % k)
    md5 = hashlib.md5(hs).hexdigest()
    for k in ('HS1', 'HS2'):
        if k in keys and keys[k].lower() != md5:
            problems.append('info.dat %s is not the MD5 of hs.dat' % k)
    try:
        inner = zipfile.ZipFile(io.BytesIO(hs))
        bad = inner.testzip()
        if bad:
            problems.append('hs.dat: damaged member %s' % bad)
        inames = inner.namelist()
        for need in ('stamm.dat', 'version.dat'):
            if need not in inames:
                problems.append('hs.dat has no %s' % need)
        if 'stamm.dat' in inames and not any(l[:4].isdigit() for l in
                                             inner.read('stamm.dat').decode('latin-1').splitlines()):
            problems.append('stamm.dat holds no records')
    except (zipfile.BadZipFile, EOFError, ValueError) as exc:
        problems.append('hs.dat is not a complete ZIP archive (%s)' % exc)
    return problems


# --------------------------------------------------------------------------- self-test

def run_self_test():
    """Synthetic data only."""
    split = lambda l: l.split('|')
    checks = []
    # stages
    r = {}
    set_stage(r, 'generated', 'passed', 'x')
    try:
        set_stage(r, 'structurally_audited', 'passed', 'y')
        skipped = False
    except ValueError:
        skipped = True
    set_stage(r, 'expert_checked', 'passed', 'z')
    set_stage(r, 'compiled', 'passed', 'z')
    set_stage(r, 'expert_checked', 'failed', 'again')
    checks += [('a stage cannot pass before the earlier ones', skipped),
               ('a failed stage resets later stages', r['stages']['compiled']['status'] == 'not done'),
               ('highest stage', highest_stage(r) == 'generated')]
    # source summary
    s = summarize_source('prg', 'ab', 3, [{'kind': 'header_md5_mismatch'}, {'kind': 'duplicate_object_id'}])
    checks += [('integrity separated from diagnostics', not s['integrity_ok'] and len(s['diagnostics']) == 1)]
    # system objects
    tm = {'bit': 0, 'uint31': 8}
    src = ['11001', '6', 'System\\Size', '8', '0', '0', '2147483647', '0']
    obj = lambda lo, hi: {'id': '6', 'kind': 'internal', 'datatype': 'uint31', 'initial': '0', 'minimum': lo,
                          'maximum': hi, 'step': '0', 'value_list': []}
    rt_ok, rt_bad = obj('0', '2147483647'), obj('5', '9')
    checks += [('system object with same limits and role accepted', system_object_mismatch(src, rt_ok, {'6'}, {'6'}, tm) is None),
               ('system object with other limits refused', 'value field 5' in (system_object_mismatch(src, rt_bad, set(), set(), tm) or '')),
               ('runtime status object without a template slot refused', 'status slot' in (system_object_mismatch(src, rt_ok, set(), {'6'}, tm) or '')),
               ('uncompiled template slot accepted', system_object_mismatch(src, rt_ok, {'6'}, set(), tm) is None)]
    # IDs
    lines = ['11001|5|a', '11002|7|b', '11001|5|c', '11004|0|5|9', '19001|30|L', '19002|30|0|0|0|0|0|7|0|1|1',
             '19002|31|0|0|0|0|0|5|0|1|1', '20100|40|0|0|S', '20101|41|40|0|B', '20200|99|0|0|5|1|8|2',
             '16200|60|A', '16300|61|M', '16301|62|61|x', '20110|70|40|0|C', '20200|70|0|3|60|0|0',
             '20200|70|0|3|61|1|62', '20200|70|0|3|61|1|60', '20200|70|0|3|5|0|0']
    issues = validate_ids(lines, split)
    kinds = [(i['kind'], i.get('record'), i.get('field'), i['id']) for i in issues]
    checks += [('duplicate own ID found', ('duplicate_id', None, None, '5') in kinds),
               ('unresolved alias target found', ('unresolved_reference', '11004', 3, '9') in kinds),
               ('unresolved list parent found', ('unresolved_reference', '19002', 1, '31') in kinds),
               ('unresolved command entry found', ('unresolved_reference', '20200', 1, '99') in kinds),
               ('unresolved copy source found', ('unresolved_reference', '20200', 6, '8') in kinds),
               ('archive command targets checked: data archive and message resolved, wrong kinds found',
                not any(i.get('record') == '20200' and i['id'] in ('62',) for i in issues)
                and ('unresolved_reference', '20200', 6, '60') in kinds and ('unresolved_reference', '20200', 4, '5') in kinds
                and not any(i.get('record') == '20200' and i.get('field') == 4 and i['id'] in ('60', '61') for i in issues)),
               ('resolved references not reported', not any(i.get('record') == '19002' and i['id'] == '30' for i in issues))]
    ip = validate_ids(['11001|5|a', '19001|30|L', '20100|40|0|0|S', '22500|50|0|0|T|0|1|h|1|0', '22501|1|50|0||4|0|5|0', '20110|70|40|0|C',
                       '20200|70|0|11|0|50|0', '20200|70|0|7|30|0', '20200|70|0|11|0|30|0', '20200|70|0|7|50|0',
                       '19002|30|0|11|2|0|0|0|50|0', '19002|30|0|11|2|0|0|0|5|0'], split)
    ipk = [(i.get('record'), i.get('field'), i['id']) for i in ip if i['kind'] == 'unresolved_reference']
    checks.append(('IP telegram and list command targets checked',
                   ipk == [('19002', 8, '5'), ('20200', 5, '30'), ('20200', 4, '50')]))
    # rights
    ref = object_rights({'OPT/QUAD/SYSTEM/USER_KO.TXT': b'1|%d|%d\r\n2|3|3\r\n3|3|1\r\n' % (ALL, ALL)})
    exp = object_rights({'opt/quad/system/user_ko.txt': b'1|%d|%d\r\n2|%d|%d\r\n3|3|1\r\n' % (ALL, ALL, ALL, ALL)})
    cmp_ = compare_rights(ref, exp)
    checks += [('rights summary', rights_summary(ref) == {'objects': 3, 'all_groups': 1, 'restricted': 2}),
               ('widened object rights found', cmp_['widened'] == ['2'] and len(cmp_['changed']) == 1),
               ('no register: not comparable', compare_rights(None, exp) == {'comparable': False})]
    # HST
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, 'w') as z:
        z.writestr('stamm.dat', '1005|"x"\r\n')
        z.writestr('version.dat', '145\r\n')
    hs = inner.getvalue()
    def hst(info_md5, hs_bytes):
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('info.dat', 'FW=145\r\nHS1=%s\r\nHS2=%s\r\n' % (info_md5, info_md5))
            z.writestr('hs.dat', hs_bytes)
        return b.getvalue()
    good = hst(hashlib.md5(hs).hexdigest(), hs)
    nostamm = io.BytesIO()
    with zipfile.ZipFile(nostamm, 'w') as z:
        z.writestr('version.dat', '145\r\n')
    nostamm = nostamm.getvalue()
    checks += [('complete HST accepted', verify_hst(good) == []),
               ('truncated HST refused', bool(verify_hst(good[:len(good) // 2]))),
               ('hash mismatch refused', any('MD5' in p for p in verify_hst(hst('0' * 32, hs)))),
               ('nested archive without stamm.dat refused', any('stamm.dat' in p for p in verify_hst(
                   hst(hashlib.md5(nostamm).hexdigest(), nostamm)))),
               ('nested data that is no archive refused', any('ZIP' in p for p in verify_hst(
                   hst(hashlib.md5(b'x').hexdigest(), b'x'))))]

    def flat(digest):
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('project/stamm.dat', '1005|"x"\r\n')
            z.writestr('project/version.dat', '207\r\n')
            z.writestr('project/stamm.dat.hash', digest + '  stamm.dat')
        return b.getvalue()
    checks += [('flat HST of Expert 4.13 accepted', verify_hst(flat(hashlib.sha256(b'1005|"x"\r\n').hexdigest())) == []),
               ('flat HST with a wrong hash refused', bool(verify_hst(flat('0' * 64))))]
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--self-test', action='store_true')
    sub = ap.add_subparsers(dest='cmd')
    s = sub.add_parser('stage', help='record a reconstruction stage in a report')
    s.add_argument('report'); s.add_argument('stage', choices=STAGES); s.add_argument('status', choices=STATUSES)
    s.add_argument('--evidence', required=True)
    v = sub.add_parser('verify-hst', help='structural check of an HST')
    v.add_argument('hst')
    r = sub.add_parser('rights', help='compare QuadClient object rights of an original and an export')
    r.add_argument('original'); r.add_argument('export')
    a = ap.parse_args(argv)
    if a.self_test:
        return run_self_test()
    if a.cmd == 'stage':
        p = pathlib.Path(a.report)
        report = json.loads(p.read_text('utf-8'))
        try:
            set_stage(report, a.stage, a.status, a.evidence)
        except ValueError as exc:
            print('ERROR:', exc)
            return 2
        tmp = p.with_suffix('.tmp')
        tmp.write_text(json.dumps(report, indent=1), 'utf-8')
        tmp.replace(p)
        print('%s: %s %s; highest stage passed: %s' % (p.name, a.stage, a.status, highest_stage(report)))
        return 0
    if a.cmd == 'verify-hst':
        problems = verify_hst(pathlib.Path(a.hst).read_bytes())
        for x in problems:
            print('PROBLEM', x)
        print('structure ok' if not problems else '%d problem(s)' % len(problems))
        return 0 if not problems else 2
    if a.cmd == 'rights':
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import prg_to_hs3
        res = compare_rights(object_rights(prg_to_hs3.load_input(a.original)[1]),
                             object_rights(prg_to_hs3.load_input(a.export)[1]))
        print(json.dumps(res, indent=1))
        return 0 if res.get('comparable') and not res['changed'] and not res['only_reference'] else 2
    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
