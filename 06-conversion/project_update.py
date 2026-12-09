#!/usr/bin/env python3
"""What changes for a project when it moves to another Expert version (4.x -> 4.13), with the dependency catalogue
of step 03 as the reference. Read only: it changes nothing; step 06 (hs3_to_hs4.py) puts its findings in the
conversion report.

Per part the project depends on:
- logic modules used by a logic block (source record 20101, module in field 7): the definition the project was made
  with (the project folder's hs_dat/logik.dat and hs_logic/*.hsl, else the catalogue) against the target version's
  (the catalogue, and the target Expert installation when given). A module the target ships unchanged needs nothing.
  For a changed one, logic_update.py plans how every link of every block (20105 connections, 20111 constants)
  carries over: ports matched by name or position, links moved, old defaults kept as constants; a link on an input
  or output that no longer exists is a problem. A module the target does not ship and the project folder does not
  hold is a problem;
- QuadClient templates and plug-ins of the project folder (qc_hst, qc_hsp): the project's package version, the
  Expert versions that shipped it, the target's version, and with the target's quad folder the slots and parameters
  the target version no longer has;
- the visualisation design of the project folder: whether the target version ships it.

The project's own Expert version is taken from these parts, not from the .hs3 header (an .hs3 saved from a sample
project keeps that project's old version): the catalogued version that ships most of them.

  python3 project_update.py --self-test
"""
import pathlib
import re
import sys
import tempfile
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / '03-reconstruction'))
sys.path.insert(0, str(HERE.parent / '03-reconstruction' / 'catalogue'))
import catalogue_lookup  # noqa: E402
import logic_library  # noqa: E402
import logic_update  # noqa: E402

TARGET = '4.13'


def _fields(line):
    return logic_library.split_fields(line)


def logic_usage(body):
    """{module ID: {block ID: {'inputs': set, 'outputs': set}}} from the source records: blocks (20101, module in
    field 7), connections (20105: target block, input, source block, output; indices from 0) and constants (20111:
    block, input). Inputs and outputs are counted from 1, as in the module definition."""
    blocks, usage = {}, {}
    for line in body:
        if line.startswith('20101|'):
            f = _fields(line)
            if len(f) > 7 and f[7]:
                blocks[f[1]] = f[7]
                usage.setdefault(f[7], {})[f[1]] = {'inputs': set(), 'outputs': set(), 'constants': set()}

    def use(block, side, index):
        if block in blocks and index.lstrip('-').isdigit():
            usage[blocks[block]][block][side].add(int(index) + 1)
    for line in body:
        if line.startswith('20105|'):
            f = _fields(line)
            if len(f) > 7:
                use(f[4], 'inputs', f[5])
                use(f[6], 'outputs', f[7])
        elif line.startswith('20111|'):
            f = _fields(line)
            if len(f) > 5:
                use(f[3], 'inputs', f[5])
                use(f[3], 'constants', f[5])
    return usage


def project_definitions(project_dir):
    """{module ID: runtime rows} the project folder holds: hs_dat/logik.dat (the built-in modules of the Expert that
    saved it) and hs_logic/<id>_*.hsl (the project's own modules), with 'source' per module."""
    out = {}
    d = pathlib.Path(project_dir)
    dat = d / 'hs_dat' / 'logik.dat'
    if dat.is_file():
        for mid, m in logic_library.parse_logik_dat(dat.read_bytes().decode('latin-1')).items():
            out[mid] = {'rows': m['rows'], 'source': 'hs_dat/logik.dat'}
    for f in sorted((d / 'hs_logic').glob('*.hsl')) if (d / 'hs_logic').is_dir() else []:
        mid = f.name.split('_', 1)[0]
        if mid.isdigit():
            out[mid] = {'rows': logic_library.parse_hsl(mid, f.read_bytes().decode('latin-1'), f.name)['rows'],
                        'source': 'hs_logic/' + f.name}
    return out


def _mask(cat, mid, rows):
    """Versions that ship exactly these rows (catalogue), 0 when unknown."""
    if cat is None or not rows:
        return 0
    v = cat.module_match(mid, catalogue_lookup.runtime_fingerprint(rows))
    return v['v'] if v else 0


def _names(cat, mask):
    return [catalogue_lookup._short(k) for k in cat.names(mask)] if cat and mask else []


def package_version(zip_path):
    try:
        with zipfile.ZipFile(zip_path) as z:
            name = next((n for n in z.namelist() if n.lower().endswith('version.xml')), None)
            return catalogue_lookup.package_version(z.read(name))[1] if name else None
    except (zipfile.BadZipFile, OSError, KeyError):
        return None


def package_interface(zip_path=None, folder=None):
    """{'slots', 'params'} of a template package (ZIP or unpacked folder), or None."""
    text = None
    try:
        if zip_path:
            with zipfile.ZipFile(zip_path) as z:
                name = next((n for n in z.namelist() if n.lower().endswith('interface.xml')), None)
                text = z.read(name).decode('utf-8', 'replace') if name else None
        elif folder and (pathlib.Path(folder) / 'interface.xml').is_file():
            text = (pathlib.Path(folder) / 'interface.xml').read_bytes().decode('utf-8', 'replace')
    except (zipfile.BadZipFile, OSError):
        return None
    if text is None:
        return None
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    return {'slots': set(re.findall(r'<(?:slot|internal)\b[^>]*\bid="([^"]*)"', text)),
            'params': set(re.findall(r'<parameter\b[^>]*\bid="([^"]*)"', text))}


def analyse(body, project_dir, cat=None, target=TARGET, expert=None, quad=None, source_hint=None):
    """The update analysis: {'target', 'source_expert', 'logic_modules', 'packages', 'design', 'problems',
    'needs_review'}. cat: catalogue_lookup.load() (None: local comparison only); expert: the target Expert program
    folder (its logik.dat and logic folder); quad: the target's quad folder; source_hint: the version the .hs3 header
    names, used only when the parts do not tell."""
    project_dir = pathlib.Path(project_dir)
    t = cat.index(target) if cat else None
    if cat is not None and t is None:
        raise ValueError('Expert %s is not in the catalogue' % target)
    out = {'target': target, 'catalogue': cat is not None, 'source_expert': None, 'logic_modules': [],
           'packages': [], 'design': [], 'problems': [], 'needs_review': []}
    have = project_definitions(project_dir)
    target_defs = logic_library.build(expert) if expert else {}
    old_names = logic_update.project_names(project_dir)
    new_names = logic_update.expert_names(expert, old_names) if expert else {}
    usage = sorted(logic_usage(body).items(), key=lambda kv: (len(kv[0]), kv[0]))
    items = []

    # QuadClient packages of the project folder
    other = []
    for sub, kind in (('qc_hst', 'template'), ('qc_hsp', 'plugin')):
        folder = project_dir / sub
        for p in sorted(folder.iterdir()) if folder.is_dir() else []:
            if not p.is_file():
                continue
            pid, ver = p.stem, package_version(p)
            variants = cat.package_variants(kind, pid) if cat else []
            mask = 0
            for v in variants:
                if ver and v.get('version') == ver:
                    mask |= v['v']
            entry = {'kind': kind, 'id': pid, 'version': ver, 'shipped_with': _names(cat, mask),
                     'target_versions': sorted({v.get('version') for v in variants if v['v'] >> t & 1 and
                                                v.get('version')}) if cat else []}
            if mask:
                items.append((kind, pid, ver, mask))
            data = pathlib.Path(quad) / (kind + 's') / 'data' / pid if quad else None
            installed = None
            if data is not None and data.is_dir():
                vx = data / 'version.xml'
                installed = entry['installed_version'] = catalogue_lookup.package_version(vx.read_bytes())[1] \
                    if vx.is_file() else None
                if kind == 'template':
                    a, b = package_interface(zip_path=p), package_interface(folder=data)
                    if a and b:
                        gone = sorted((a['slots'] - b['slots']) | (a['params'] - b['params']))
                        entry['gone_in_target'] = gone
                        if gone:
                            out['needs_review'].append({'what': 'QuadClient template %s: the version installed in '
                                                                'Expert %s lacks slot(s)/parameter(s) of the project\'s '
                                                                'version; check the devices that use them'
                                                                % (pid, target), 'objects': gone})
            uses = installed or (entry['target_versions'][-1] if entry['target_versions'] else None)
            entry['state'] = ('same' if ver and uses == ver or not installed and ver in entry['target_versions'] else
                              'other_version' if uses else
                              'not_in_target' if variants else 'not_catalogued')
            entry['target_uses'] = uses
            if entry['state'] == 'other_version':
                other.append('%s %s %s%s -> %s' % (kind, pid, ver or '?', ' (Expert %s)' % _span(
                    entry['shipped_with']) if entry['shipped_with'] else '', uses))
            out['packages'].append(entry)
    if other:
        out['needs_review'].append({'what': '%d QuadClient template(s)/plug-in(s): Expert %s uses another version '
                                            'than the project\'s; open the QuadClient in QuadConfig and check the '
                                            'devices of these packages' % (len(other), target), 'objects': other})

    # the project's own Expert version, from its logic definitions and packages
    masks = {}
    for mid, _ in usage:
        mine = have.get(mid)
        masks[mid] = _mask(cat, mid, mine['rows'] if mine else None)
        if masks[mid]:
            items.append(('logic module', mid, None, masks[mid]))
    s = None
    if cat is not None:
        best = catalogue_lookup.best_version(cat, items)
        if best:
            out['source_expert'] = {k: best[k] for k in ('best', 'covered', 'total', 'additional')}
            out['source_expert']['from'] = 'catalogue'
            s = best['index']
        elif source_hint and cat.index(source_hint) is not None:
            s = cat.index(source_hint)
            out['source_expert'] = {'best': catalogue_lookup._short(cat.versions[s]), 'from': 'project header'}

    # logic modules used by blocks
    for mid, blocks in usage:
        mine = have.get(mid)
        rows = mine['rows'] if mine else None
        mask = masks[mid]
        how = 'project definition'
        if not mask and rows is None and s is not None:      # the definition of the project's version, by catalogue
            mask = next((v['v'] for v in cat.modules.get(mid, []) if v['v'] >> s & 1), 0)
            how = 'catalogue (Expert %s)' % catalogue_lookup._short(cat.versions[s])
        entry = {'module': mid, 'blocks': len(blocks), 'project_definition': mine['source'] if mine else None,
                 'shipped_with': _names(cat, mask), 'compared_by': how}
        variants = cat.modules.get(mid, []) if cat else []
        if variants:
            entry['name'] = variants[0].get('name')
        new_rows = (target_defs.get(mid) or {}).get('rows')
        in_target = bool(new_rows) or bool(cat is not None and cat.module_mask(mid) >> t & 1)
        own = bool(mine and mine['source'].startswith('hs_logic/'))
        if mask and mask >> t & 1 or rows and new_rows and \
                [logic_library.norm(r) for r in rows] == [logic_library.norm(r) for r in new_rows]:
            entry['state'] = 'unchanged'
        elif own:
            entry['state'] = 'project_module'          # travels with the project folder
        elif cat is None and not target_defs:
            entry['state'] = 'not_compared'            # nothing to compare with: no catalogue, no target Expert
        elif not in_target:
            entry['state'] = 'missing_in_target'
            out['problems'].append('logic module %s%s (%d block(s)) is not in Expert %s and not in the project '
                                   'folder (hs_logic): Expert %s cannot compile these blocks; supply its HSL file'
                                   % (mid, _label(entry), len(blocks), target, target))
        elif rows is None and not mask:
            entry['state'] = 'not_compared'            # neither the project folder nor the catalogue knows it
            out['needs_review'].append({'what': 'logic module %s%s: its definition is not in the project folder or '
                                                'the catalogue, so it cannot be compared with Expert %s; check its '
                                                '%d block(s)' % (mid, _label(entry), target, len(blocks)),
                                        'objects': sorted(blocks)})
        else:
            entry['state'] = 'changed'
            if rows and new_rows:
                p = logic_update.plan(rows, new_rows, old_names.get(mid), new_names.get(mid))
                acts = {b: logic_update.block_actions(p, used) for b, used in sorted(blocks.items())}
                found = [{'block': b, 'side': side, 'index': i, 'what': 'no longer exists'}
                         for b, a in acts.items() for side, i in a['gone']]
                entry['interface'] = p['summary']
                entry['links'] = found
                entry['plan'] = p
                entry['actions'] = {b: a for b, a in acts.items()
                                    if a['move_inputs'] or a['move_outputs'] or a['constants'] or a['review']}
                if found:
                    out['problems'].append('logic module %s%s changed in Expert %s (%s): %d link(s) of its blocks '
                                           'use an input or output that no longer exists; check blocks %s' % (
                                               mid, _label(entry), target, p['summary'], len(found),
                                               ', '.join(sorted({x['block'] for x in found}))))
                else:
                    done = []
                    moved = sum(len(a['move_inputs']) + len(a['move_outputs']) for a in acts.values())
                    const = sum(len(a['constants']) for a in acts.values())
                    if moved:
                        done.append('%d link(s) moved to the renumbered inputs/outputs' % moved)
                    if const:
                        done.append('%d input(s) keep their old default as a constant' % const)
                    if p['added_inputs']:
                        done.append('new input(s) %s take their default%s' % (
                            ', '.join('%d' % j for j in p['added_inputs']),
                            ' (%s)' % ', '.join('%s' % v for v in p['added_inputs'].values())))
                    rest = list(dict.fromkeys(p['other'] + [r for a in acts.values() for r in a['review']]))
                    out['needs_review'].append({'what': 'logic module %s%s changed in Expert %s (%s): %s%s' % (
                        mid, _label(entry), target, p['summary'],
                        '; '.join(done) if done else 'every link of its %d block(s) carries over unchanged'
                        % len(blocks),
                        '; not convertible, check the behaviour: %s' % ', '.join(rest) if rest else ''),
                        'objects': sorted(blocks)})
            else:
                out['needs_review'].append({'what': 'logic module %s%s has another definition in Expert %s (%s); '
                                                    'give --expert with the Expert %s program folder, and keep the '
                                                    'project folder\'s hs_dat/hs_logic, to check the links of its '
                                                    '%d block(s)' % (mid, _label(entry), target, how, target,
                                                                     len(blocks)),
                                            'objects': sorted(blocks)})
        out['logic_modules'].append(entry)

    # visualisation design
    for d in sorted(p for p in project_dir.iterdir() if p.is_dir()) if project_dir.is_dir() else []:
        variants = cat.design_variants(d.name) if cat else []
        if not variants:
            continue
        mask = 0
        for v in variants:
            mask |= v['v']
        entry = {'design': d.name, 'shipped_with': _names(cat, mask), 'in_target': bool(mask >> t & 1)}
        out['design'].append(entry)
        if not entry['in_target']:
            out['needs_review'].append({'what': 'visualisation design %s is not shipped with Expert %s (last: Expert '
                                                '%s): the HomeServer visualisation keeps its texts and images only if '
                                                'the design is installed' % (d.name, target, entry['shipped_with'][-1]),
                                        'objects': [d.name]})
    return out


def _label(entry):
    return ' "%s"' % entry['name'] if entry.get('name') else ''


def _span(names):
    return names[0] if len(names) == 1 else '%s–%s' % (names[0], names[-1])


# --------------------------------------------------------------------------- self-test

def _def(mid, n_in, n_out, formula='EN[1]', extra=()):
    rows = ['5001|%s|%d|%d|0|0|1' % (mid, n_in, n_out)]
    rows += ['5002|%s|%d|0|0' % (mid, i) for i in range(1, n_in + 1)]
    rows += list(extra)
    rows += ['5004|%s|%d|0|1|0' % (mid, i) for i in range(1, n_out + 1)]
    rows.append('5012|%s|0|""|"%s"|""|1|0|0|0' % (mid, formula))
    return rows


def run_self_test():
    """Synthetic modules, packages and catalogue only."""
    fp = catalogue_lookup.runtime_fingerprint
    same, chg, safe, gone = _def('90001', 2, 1), _def('90002', 2, 1), _def('90003', 2, 1), _def('90004', 1, 1)
    chg13 = _def('90002', 1, 1)                                   # input 2 removed in the target
    safe13 = _def('90003', 3, 1)                                  # input 3 added: inputs 1 and 2 unchanged
    cat = catalogue_lookup.Catalogue({
        'schema': catalogue_lookup.SCHEMA, 'schema_version': catalogue_lookup.SCHEMA_VERSION,
        'versions': [{'key': '4.4.0'}, {'key': '4.13.0'}],
        'logic_modules': {
            '90001': [{'name': 'Same', 'raw': 'r', 'runtime': fp(same), 'v': 3}],
            '90002': [{'name': 'Shrunk', 'raw': 'r', 'runtime': fp(chg), 'v': 1},
                      {'name': 'Shrunk', 'raw': 'r', 'runtime': fp(chg13), 'v': 2}],
            '90003': [{'name': 'Grown', 'raw': 'r', 'runtime': fp(safe), 'v': 1},
                      {'name': 'Grown', 'raw': 'r', 'runtime': fp(safe13), 'v': 2}],
            '90004': [{'name': 'Dropped', 'raw': 'r', 'runtime': fp(gone), 'v': 1}],
            '90006': [{'name': 'Elsewhere', 'raw': 'r', 'runtime': 'x' * 32, 'v': 1},
                      {'name': 'Elsewhere', 'raw': 'r', 'runtime': 'y' * 32, 'v': 2}]},
        'designs': {'D1024V': [{'v': 1}]},
        'quad_packages': {'template:1-9': [{'version': '2.1', 'v': 1}, {'version': '3.1', 'v': 2}],
                          'template:1-8': [{'version': '1.0', 'v': 3}]},
        'known_external': {}})
    body = ['20101|11|1|0|a|500|100|90001|0|0|0|0', '20101|12|1|0|b|500|100|90002|0|0|0|0',
            '20101|13|1|0|c|500|100|90003|0|0|0|0', '20101|14|1|0|d|500|100|90004|0|0|0|0',
            '20101|15|1|0|e|500|100|90005|0|0|0|0', '20101|16|1|0|f|500|100|90006|0|0|0|0',
            '20105|0|1|0|12|1|11|0|0',            # block 12 input 2 <- block 11 output 1
            '20105|0|1|0|13|1|12|0|0',            # block 13 input 2 <- block 12 output 1
            '20111|0|1|13||0|5']                  # block 13 input 1 = 5
    checks = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        proj = tmp / 'P'
        (proj / 'hs_dat').mkdir(parents=True)
        (proj / 'hs_dat' / 'logik.dat').write_bytes(('\n'.join(same + chg + safe + gone) + '\n').encode('latin-1'))
        (proj / 'hs_logic').mkdir()
        (proj / 'hs_logic' / '90005_Own.hsl').write_bytes(b'5000|"Own"|0|1|"E1"|1|"A1"|""\n5001|1|1|0|0|1\n'
                                                          b'5002|1|0|0\n5004|1|0|1|0\n5012|0|""|"EN[1]"|""|1|0|0|0\n')
        (proj / 'D1024V').mkdir()
        (proj / 'qc_hst').mkdir()
        for pid, ver, slots in (('1-9', '2.1', 'ab'), ('1-8', '1.0', 'a')):
            with zipfile.ZipFile(proj / 'qc_hst' / (pid + '.hst'), 'w') as z:
                z.writestr('version.xml', '<header><id>%s</id><version>%s</version></header>' % (pid, ver))
                z.writestr('interface.xml', ''.join('<slot id="%s"/>' % s for s in slots))
        exp = tmp / 'E'
        (exp / 'dat').mkdir(parents=True)
        (exp / 'dat' / 'logik.dat').write_bytes(('\n'.join(same + chg13 + safe13) + '\n').encode('latin-1'))
        quad = tmp / 'quad' / 'templates' / 'data' / '1-9'
        quad.mkdir(parents=True)
        (quad / 'version.xml').write_text('<header><id>1-9</id><version>3.1</version></header>')
        (quad / 'interface.xml').write_text('<slot id="a"/>')

        usage = logic_usage(body)
        r = analyse(body, proj, cat, expert=exp, quad=tmp / 'quad')
        st = {m['module']: m['state'] for m in r['logic_modules']}
        m2 = next(m for m in r['logic_modules'] if m['module'] == '90002')
        m3 = next(m for m in r['logic_modules'] if m['module'] == '90003')
        pk = {p['id']: p for p in r['packages']}
        checks += [
            ('links read per block: inputs from connections and constants, outputs from connections (from 1)',
             usage['90002']['12'] == {'inputs': {2}, 'outputs': {1}, 'constants': set()} and usage['90003']['13']['inputs'] == {1, 2}),
            ('unchanged module: nothing to do; changed module whose link input is gone: a problem naming the block',
             st['90001'] == 'unchanged' and st['90002'] == 'changed'
             and m2['links'] == [{'block': '12', 'side': 'input', 'index': 2, 'what': 'no longer exists'}]
             and any('90002' in p and 'blocks 12' in p for p in r['problems'])),
            ('changed module with an added input: the used links still match, so only a review item',
             st['90003'] == 'changed' and m3['links'] == [] and m3['interface'] == '2 -> 3 inputs, 1 -> 1 outputs'
             and any('90003' in n['what'] for n in r['needs_review'])),
            ('module the target does not ship: a problem; the project\'s own HSL travels with the folder',
             st['90004'] == 'missing_in_target' and any('90004' in p for p in r['problems'])
             and st['90005'] == 'project_module'),
            ('module without a definition in the project folder: judged by the catalogue for the project\'s version '
             '(4.4 variant differs from 4.13: changed, a review item asking for --expert)',
             st['90006'] == 'changed' and any('90006' in n['what'] and 'catalogue (Expert 4.4)' in n['what']
                                              for n in r['needs_review'])),
            ('template: project version and the Expert versions that shipped it, the target\'s version, and the '
             'slots the installed target version lacks',
             pk['1-9']['version'] == '2.1' and pk['1-9']['shipped_with'] == ['4.4']
             and pk['1-9']['target_versions'] == ['3.1'] and pk['1-9']['state'] == 'other_version'
             and pk['1-9']['gone_in_target'] == ['b'] and pk['1-8']['state'] == 'same'
             and any(n['objects'] == ['template 1-9 2.1 (Expert 4.4) -> 3.1'] for n in r['needs_review'])),
            ('design the target does not ship: a review item',
             r['design'] == [{'design': 'D1024V', 'shipped_with': ['4.4'], 'in_target': False}]),
            ('the project\'s own Expert version from its parts, not from the header: 4.4',
             r['source_expert']['best'] == '4.4'),
            ('without a catalogue and an installation: local comparison only, nothing invented',
             analyse(body, proj)['logic_modules'][0]['state'] == 'not_compared'),
        ]
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(checks), len(failed)))
    return not failed


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        sys.exit(0 if run_self_test() else 1)
    print(__doc__)
