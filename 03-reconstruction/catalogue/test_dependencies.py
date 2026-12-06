#!/usr/bin/env python3
"""Regression tests of the dependency catalogue and its integration in tool 03 (synthetic data only).

  python3 test_dependencies.py --self-test

Covers: inventory and import (identical definitions stored once, different definitions under one ID, runtime
fingerprint propagation, idempotent re-import, no paths in the catalogue, uploaded v1/v2 formats), classification
through prg_to_hs3.requirements() (missing, modified, external, generated, uncatalogued, unknown Expert version,
missing design, incompatible QuadClient template), the interactive step (supply, rescan without decoding again,
accept/reject a differing supplied file, cancel, experimental), and that neither the catalogue nor a newly imported
version changes what is generated or the non-interactive --needs output and exit codes.
"""
import contextlib
import hashlib
import io
import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import catalogue_lookup as cl  # noqa: E402
import import_catalogue  # noqa: E402
import expert_catalogue  # noqa: E402
import prg_to_hs3  # noqa: E402

A = ['5001|90001|2|1|0|0|0', '5002|90001|1|0', '5002|90001|2|0', '5003|90001|1|0|0', '5012|90001|0|"EN[1]"|"EN[1]+EN[2]"|""|1|0|0|0']
B = [r.replace('EN[1]+EN[2]', 'EN[1]*EN[2]') for r in A]


def hsl(rows, comment='# synthetic'):
    """An HSL file for definition rows in runtime form (ID removed), with a header and a comment."""
    body = [r.split('|', 2)[0] + '|' + r.split('|', 2)[2] for r in rows]
    return ('\r\n'.join(['5000|"Test\\Sum"|0|2|"E1"|"E2"|1|"A1"|""', comment] + body) + '\r\n').encode('latin-1')


def fake_expert(root, version, rows_by_id, design=b'1|DX|Test design|1\r\n', template_slots=('s1',)):
    """A synthetic installer layout: dat/logik.dat (module 90009), Documents/Gira/<Expert>/logic/*.hsl, a design
    and a QuadClient template (unpacked and as .hst)."""
    import zipfile
    prog = pathlib.Path(root, 'prog')
    (prog / 'dat').mkdir(parents=True)
    (prog / 'dat' / 'logik.dat').write_bytes(('5000|"Builtin\\Gate"|0|1|"E1"|1|"A1"\r\n5001|90009|1|1|0|0|0\r\n'
                                              '5002|90009|1|0|0\r\n').encode('latin-1'))
    docs = pathlib.Path(root, '$DOCUMENTS', 'Gira', 'HS+FS Experte %s' % version)
    (docs / 'logic').mkdir(parents=True)
    for mid, rows in rows_by_id.items():
        (docs / 'logic' / ('%s_Mod.hsl' % mid)).write_bytes(hsl([r.replace('90001', mid) for r in rows]))
    (prog / 'designs' / 'en' / 'DX' / 'ico').mkdir(parents=True)
    (prog / 'designs' / 'en' / 'DX' / 'client.hsc').write_bytes(design)
    (prog / 'designs' / 'en' / 'DX' / 'ico' / 'a.png').write_bytes(b'png')
    data = docs / 'quad' / 'templates' / 'data' / '1-8'
    data.mkdir(parents=True)
    (data / 'version.xml').write_text('<template><header><id>1-8</id><version>%s</version></header></template>'
                                      % version)
    (data / 'interface.xml').write_text('<t>%s<parameter id="p1"/></t>' % ''.join('<slot id="%s"/>' % s
                                                                                   for s in template_slots))
    src = docs / 'quad' / 'templates' / 'src'
    src.mkdir(parents=True)
    with zipfile.ZipFile(src / '1-8.hst', 'w') as zf:
        for f in sorted(data.iterdir()):
            zf.write(f, f.name)
    return prog, docs


def inventory_doc(root, version):
    """expert_catalogue.py output (schema gira-expert-catalogue v1) for one synthetic installer folder."""
    inv = expert_catalogue.inventory(pathlib.Path(root))
    return {'schema': 'gira-expert-catalogue', 'schema_version': 1, 'archives': [dict(
        inv, archive='Gira_Experte_Setup_v%s.zip' % version, archive_sha256='00' * 32, version_hint=version,
        status='inventory_found_not_completeness_verified', extraction_notes=[])]}


def project(tmp, records, client=None, name='in.dat'):
    files = {}
    if client:
        files['OPT/QUAD/CLIENT/CLIENT_PROJECT.XML'] = client
    p = pathlib.Path(tmp, name)
    p.write_bytes(prg_to_hs3.prg_decode.build_prg(records, files))
    return p


def installed(tmp, rows_by_id, slots=('s1',)):
    """An Expert installation as logic_library and find_templates expect it (drive_c layout)."""
    prog = pathlib.Path(tmp, 'drive_c', 'Program Files', 'Gira', 'HS+FS Experte 4.4')
    (prog / 'dat').mkdir(parents=True)
    (prog / 'dat' / 'logik.dat').write_bytes(b'5000|"Builtin\\Gate"|0|1|"E1"|1|"A1"\r\n5001|90009|1|1|0|0|0\r\n'
                                             b'5002|90009|1|0|0\r\n')
    docs = pathlib.Path(tmp, 'drive_c', 'users', 'Public', 'Documents', 'Gira', 'HS+FS Experte 4.4')
    (docs / 'logic').mkdir(parents=True)
    for mid, rows in rows_by_id.items():
        (docs / 'logic' / ('%s_Mod.hsl' % mid)).write_bytes(hsl([r.replace('90001', mid) for r in rows]))
    data = docs / 'quad' / 'templates' / 'data' / '1-8'
    data.mkdir(parents=True)
    (data / 'version.xml').write_text('<template><header><id>1-8</id><version>4.4</version></header></template>')
    (data / 'interface.xml').write_text('<t>%s<parameter id="p1"/></t>' % ''.join('<slot id="%s"/>' % s for s in slots))
    return prog


def run_self_test():
    checks = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='catalogue_test_'))
    # ---- inventories of two synthetic versions: 90001 changes, 90002 stays the same, 90003 only in 4.13
    v44 = inventory_doc(fake_expert(tmp / 'e44', '4.4', {'90001': A, '90002': A})[0].parent, '4.4.0')
    v413 = inventory_doc(fake_expert(tmp / 'e413', '4.13', {'90001': B, '90002': A, '90003': A},
                                     design=b'1|DX|Test design|2\r\n', template_slots=('s1', 's2'))[0].parent,
                         '4.13.0')
    mods44 = v44['archives'][0]['logic_modules']
    checks.append(('inventory: raw and runtime fingerprints per module, built-in and HSL',
                   len(mods44) == 3 and all(len(m['runtime_sha256']) == 64 for m in mods44)
                   and {m['kind'] for m in mods44} == {'built_in', 'bundled_hsl'}))
    hsl_mod = next(m for m in mods44 if m['id'] == '90001')
    checks.append(('runtime fingerprint of an HSL file equals that of the compiled definition',
                   hsl_mod['runtime_sha256'][:cl.FP] == cl.runtime_fingerprint(A)
                   and hsl_mod['definition_sha256'] != hsl_mod['runtime_sha256']))
    pkg = v44['archives'][0]['quad_packages'][0]
    des = v44['archives'][0]['designs'][0]
    checks.append(('package: file hash, content fingerprint equal to the unpacked folder, version; design tree',
                   pkg['content_sha256'] == cl.local_package(tmp / 'e44' / '$DOCUMENTS' / 'Gira' / 'HS+FS Experte 4.4'
                                                             / 'quad' / 'templates' / 'data', '1-8')['content']
                   and pkg['package_version'] == '4.4' and des['file_count'] == 2
                   and des['tree_sha256'][:cl.FP] == cl.design_tree(tmp / 'e44' / 'prog' / 'designs' / 'en' / 'DX')[0]))
    checks.append(('inventory holds no module rows, formulas or file contents',
                   'EN[1]' not in json.dumps([v44, v413])))
    doc = import_catalogue.build([('a', v44), ('b', v413)])
    cat = cl.Catalogue(doc)
    checks.append(('identical definition in two versions stored once, with both versions',
                   len(doc['logic_modules']['90002']) == 1 and cat.names(doc['logic_modules']['90002'][0]['v'])
                   == ['4.4.0', '4.13.0']))
    checks.append(('different definitions under one ID: two variants, one version each',
                   sorted(cat.names(v['v'])[0] for v in doc['logic_modules']['90001']) == ['4.13.0', '4.4.0']))
    text = import_catalogue.dumps(doc)
    checks.append(('catalogue has no paths or installer names', '"path"' not in text and '$DOCUMENTS' not in text
                   and 'Gira_Experte_Setup_v4.4.0.zip' in text))
    again = import_catalogue.dumps(import_catalogue.build([('b', v413), ('a', v44)], json.loads(text)))
    checks.append(('re-import with the catalogue as base is idempotent and order-independent', again == text))
    # uploaded v1 (raw fingerprints only) for a third version, sharing 90002's raw rows with 4.4
    raw90002 = next(m for m in mods44 if m['id'] == '90002')['definition_sha256'][:cl.FP]
    v1 = {'schema': 'gira-expert-catalogue', 'schema_version': 1, 'archives': [{
        'archive': 'Gira_Experte_Setup_v4.5.0.zip', 'archive_sha256': 'ab' * 32, 'version_hint': '4.5.0',
        'status': 'inventory_found_not_completeness_verified',
        'logic_modules': [{'id': '90002', 'name': 'Test\\Sum', 'kind': 'bundled_hsl', 'definition_sha256': raw90002 + 'f' * 32,
                           'path': 'installer_0/$DOCUMENTS/Gira/HS+FS Experte 4.5/logic/90002_Mod.hsl'},
                          {'id': '90004', 'name': 'Other', 'kind': 'bundled_hsl', 'definition_sha256': 'cd' * 32,
                           'path': 'x/logic/90004_Other.hsl'}],
        'designs': [], 'quad_packages': [{'name': '1-8.hst', 'kind': 'template', 'sha256': 'ef' * 32}]}]}
    doc3 = import_catalogue.build([('a', v44), ('b', v413), ('c', v1)])
    cat3 = cl.Catalogue(doc3)
    checks.append(('raw-only definition gets the runtime fingerprint of the same ID and raw rows',
                   len(doc3['logic_modules']['90002']) == 1
                   and cat3.names(doc3['logic_modules']['90002'][0]['v']) == ['4.4.0', '4.5.0', '4.13.0']))
    checks.append(('a raw-only definition stays raw-only and is not comparable',
                   doc3['logic_modules']['90004'][0].get('runtime') is None
                   and cat3.comparable_mask('90004') == 0))
    v2 = {'schema': 'gira-expert-catalogue', 'schema_version': 2, 'paths': ['x/logic/90004_Other.hsl'],
          'catalogue': {'logic_modules': [{'id': '90004', 'name': 'Other', 'kind': 'bundled_hsl',
                                           'definition_sha256': 'cd' * 32, 'versions': ['4.5.0']}],
                        'designs': [], 'quad_packages': []},
          'archives': [{'archive': 'Gira_Experte_Setup_v4.5.0.zip', 'version_hint': '4.5.0',
                        'inventory': {'logic_modules': [[0, 0]]}}]}
    checks.append(('uploaded v2 (deduplicated) reads like v1',
                   import_catalogue.build([('v2', v2)])['logic_modules'] ==
                   import_catalogue.build([('v1', {'archives': [{'archive': 'Gira_Experte_Setup_v4.5.0.zip',
                                                                 'version_hint': '4.5.0',
                                                                 'logic_modules': [v1['archives'][0]['logic_modules'][1]]}]})])['logic_modules']))
    catfile = tmp / 'catalogue.json'
    catfile.write_text(text, 'utf-8')

    # ---- classification through requirements()
    client = (b'<project><devices><device id="1" template="1-8" txt="a"><connect slot="s1" id="5"/>'
              b'<connect slot="s2" id="6"/></device></devices></project>')
    recs = ['1005|"20151001"', '8012|1|"DX"|"Test design"|1|1|1|1',
            '6001|1|90001|0|0', '6001|2|90002|0|0', '6001|3|90003|0|0', '6001|4|90005|0|0',
            '6001|5|90006|0|0', '6001|1000000001|91000|0|0'] + A + [r.replace('90001', '90002') for r in A] + \
        [r.replace('90001', '90003') for r in B] + [r.replace('90001', '90005') for r in A] + \
        [r.replace('90001', '90006') for r in A] + [r.replace('90001', '91000') for r in A]
    src = project(tmp, recs, client)
    prog = installed(tmp / 'inst', {'90002': A}, slots=('s1',))
    ext = json.loads(text)
    ext['known_external'] = {'90006': [{'name': 'Third', 'source': 'vendor X',
                                        'runtime': cl.runtime_fingerprint([r.replace('90001', '90006') for r in A])}]}
    need = prg_to_hs3.requirements(src, str(prog), catalogue=cl.Catalogue(ext))
    cls = {m['module']: m['class'] for m in need['logic_modules']}
    checks.append(('standard module installed in the expected version: exact', cls['90002'] == cl.STANDARD_EXACT))
    checks.append(('standard module missing locally', cls['90001'] == cl.STANDARD_MISSING_LOCALLY))
    checks.append(('modified standard module: custom or modified', cls['90003'] == cl.CUSTOM_OR_MODIFIED))
    checks.append(('uncatalogued module: unknown, not custom', cls['90005'] == cl.UNKNOWN))
    checks.append(('known external module', cls['90006'] == cl.KNOWN_EXTERNAL))
    checks.append(('generated module listed as generated, not asked for',
                   [g['module'] for g in need['generated_logic_modules']] == ['91000']
                   and not any(i['needed'] for i in need['checklist'] if i['class'] == cl.GENERATED)))
    tpl = need['quadclient_templates'][0]
    checks.append(('QuadClient template lacking a used slot: incompatible, manual review',
                   tpl['class'] == cl.MANUAL_REVIEW and tpl.get('incompatible') == ['s2']))
    checks.append(('missing design: standard, missing locally', need['design']['class'] == cl.STANDARD_MISSING_LOCALLY))
    checks.append(('checklist first lists what is needed, with where to place it',
                   need['checklist'][0]['needed'] and need['checklist'][0]['kind'] == 'design'
                   and all(i.get('where') for i in need['checklist'] if i['needed'])))
    checks.append(('version evidence: supplementary, the detected version is the expected one',
                   need['catalogue']['expected_version'] == '4.4.0'
                   and need['expert_version']['catalogue_evidence']['consistent_with'] == ['4.4.0']))
    only413 = cl.Catalogue(import_catalogue.build([('b', v413)]))
    unk = prg_to_hs3.requirements(src, str(prog), catalogue=only413)
    checks.append(('Expert version not catalogued: no expected version, matches by content still classified',
                   unk['catalogue']['expected_version'] is None
                   and {m['module']: m['class'] for m in unk['logic_modules']}['90002'] == cl.STANDARD_EXACT
                   and unk['expert_version']['catalogue_evidence']['per_version'][0]['contradicts'] >= 1))
    # definitions known only by raw fingerprint (an inventory without runtime_sha256, as the original script wrote)
    rawonly = json.loads(json.dumps(v44))
    for m in rawonly['archives'][0]['logic_modules']:
        m.pop('runtime_sha256')
    rcat = cl.Catalogue(import_catalogue.build([('raw', rawonly)]))
    rneed = prg_to_hs3.requirements(src, str(prog), catalogue=rcat)
    r90002 = next(m for m in rneed['logic_modules'] if m['module'] == '90002')
    checks.append(('raw-only definition recognised through the installed file that matches the input',
                   r90002['class'] == cl.STANDARD_EXACT and 'installed' in r90002.get('recognised_by', '')
                   and rneed['expert_version']['catalogue_evidence']['per_version'][0]['supports'] >= 1))
    r90001 = next(m for m in rneed['logic_modules'] if m['module'] == '90001')
    checks.append(('raw-only definition, nothing local: manual review, never custom', r90001['class'] == cl.MANUAL_REVIEW))
    sup44 = tmp / 'sup44'
    sup44.mkdir()
    (sup44 / '90001_Mod.hsl').write_bytes(hsl(A))
    sneed = prg_to_hs3.requirements(src, str(prog), hsl_dirs=[sup44], catalogue=rcat)
    s90001 = next(m for m in sneed['logic_modules'] if m['module'] == '90001')
    checks.append(('raw-only definition recognised through the supplied file', s90001['class'] == cl.STANDARD_EXACT
                   and 'supplied' in s90001.get('recognised_by', '')))
    edited = tmp / 'des_edit' / 'DX'
    (edited / 'ico').mkdir(parents=True)
    (edited / 'client.hsc').write_bytes(b'1|DX|Test design|1\r\n')
    (edited / 'ico' / 'a.png').write_bytes(b'other image')
    same = tmp / 'des_same' / 'DX'
    (same / 'ico').mkdir(parents=True)
    (same / 'client.hsc').write_bytes(b'1|DX|Test design|1\r\n')
    (same / 'ico' / 'a.png').write_bytes(b'png')
    checks.append(('design compared by client.hsc and whole folder: same folder exact, other images manual review',
                   cl.classify_design('DX', cat, same / 'client.hsc', True, 0)['class'] == cl.STANDARD_EXACT
                   and cl.classify_design('DX', cat, edited / 'client.hsc', True, 0)['class'] == cl.MANUAL_REVIEW))
    unc = prg_to_hs3.requirements(src, str(prog), catalogue=None)
    checks.append(('without a catalogue nothing is called custom',
                   not any(m['class'] == cl.CUSTOM_OR_MODIFIED for m in unc['logic_modules'])))
    legacy = lambda n: json.dumps({'asks': n['asks'], 'design': {k: n['design'][k] for k in (
        'name', 'title', 'state', 'client_hsc', 'images_in_input', 'ask')}, 'mods': [{k: m.get(k) for k in (
            'module', 'state', 'inputs', 'outputs', 'defined_in_input', 'supplied', 'supplied_matches_input', 'ask')}
        for m in n['logic_modules']]}, sort_keys=True)
    bigger = import_catalogue.build([('c', v1)], json.loads(text))
    checks.append(('existing --needs keys and asks unchanged by the catalogue or a newly imported version',
                   legacy(need) == legacy(unc) == legacy(prg_to_hs3.requirements(src, str(prog),
                                                                                 catalogue=cl.Catalogue(bigger)))))
    # non-interactive CLI: exit codes as before
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = prg_to_hs3.main([str(src), '--needs', '--expert', str(prog), '--catalogue', str(catfile)])
    checks.append(('--needs prints the checklist first and still exits 2 when something can be supplied',
                   code == 2 and out.getvalue().startswith('source files to supply')))
    clean = project(tmp, ['1005|"20151001"', '6001|2|90002|0|0'] + [r.replace('90001', '90002') for r in A],
                    name='clean.dat')
    with contextlib.redirect_stdout(io.StringIO()):
        code = prg_to_hs3.main([str(clean), '--needs', '--expert', str(prog), '--catalogue', 'none'])
    checks.append(('--needs exits 0 when nothing is asked', code == 0))

    # ---- interactive step
    supply = tmp / 'supply'
    supply.mkdir()
    (supply / '90001_Sum.hsl').write_bytes(hsl(A))
    calls = []
    real = prg_to_hs3.load_source

    def counting(path):
        calls.append(path)
        return real(path)
    answers = iter(['1', str(supply), '3'])
    prg_to_hs3.load_source = counting
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            dec = prg_to_hs3.resolve_dependencies(src, str(prog), catalogue=catfile, decisions=tmp / 'dec.json',
                                                  ask=lambda prompt: next(answers))
    finally:
        prg_to_hs3.load_source = real
    checks.append(('interactive: a supplied folder is recognised and rescanned without decoding again',
                   dec['decision'] == 'continue' and dec['hsl_dirs'] == [str(supply)] and len(calls) == 1
                   and 'logic module files' in out.getvalue()))
    checks.append(('interactive: decisions saved, open items documented as limitations',
                   json.loads((tmp / 'dec.json').read_text('utf-8'))['decision'] == 'continue'
                   and dec['limitations'] and not any('logic module 90001' in l for l in dec['limitations'])))
    other = tmp / 'other'
    other.mkdir()
    (other / '90001_Sum.hsl').write_bytes(hsl(B))
    answers = iter(['r', '5'])
    with contextlib.redirect_stdout(io.StringIO()):
        dec = prg_to_hs3.resolve_dependencies(src, str(prog), hsl_dirs=[other], catalogue=catfile,
                                              ask=lambda prompt: next(answers))
    checks.append(('interactive: a supplied file that differs is rejected explicitly; cancel',
                   dec['decision'] == 'cancel' and dec['rejected_supplied'] == ['90001']))
    # experimental: the installation holds another version of 90001 -> the input's definition is used
    prog_b = installed(tmp / 'inst_b', {'90001': B, '90002': A}, slots=('s1', 's2'))
    answers = iter(['4'])
    with contextlib.redirect_stdout(io.StringIO()):
        dec = prg_to_hs3.resolve_dependencies(src, str(prog_b), catalogue=catfile, ask=lambda prompt: next(answers))
    checks.append(('interactive: another version installed is never replaced silently; experimental uses the input',
                   dec['decision'] == 'experimental' and dec['use_input_definitions'] == ['90001']
                   and any(i['id'] == '90001' and i['class'] == cl.STANDARD_OTHER_VERSION for i in dec['checklist'])))

    # ---- the inventory script, as someone with an uncatalogued Expert version runs it
    import zipfile
    order = tmp / 'order'
    (order / 'ico').mkdir(parents=True)
    for n in ('B.png', 'a.png', 'ico/c.png'):
        (order / n).write_bytes(n.encode())
    man = [{'path': n, 'sha256': hashlib.sha256(n.encode()).hexdigest()} for n in ('a.png', 'B.png', 'ico/c.png')]
    checks.append(('design tree in Windows path order, as the original script on Windows',
                   cl.design_tree(order, full=True)[0] == hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest()))
    zdir = tmp / 'zips'
    zdir.mkdir()
    root = fake_expert(tmp / 'e99', '4.99', {'90001': B})[0].parent
    with zipfile.ZipFile(zdir / 'Gira_Experte_Setup_v4.99.0.zip', 'w') as zf:
        for f in sorted(root.rglob('*')):
            if f.is_file():
                zf.write(f, f.relative_to(root).as_posix())
    newcat = tmp / 'new-catalogue.json'
    newcat.write_text(text, 'utf-8')
    with contextlib.redirect_stdout(io.StringIO()):
        code = expert_catalogue.main([str(zdir), '--catalogue', str(newcat)])
    grown = cl.Catalogue(json.loads(newcat.read_text('utf-8')))
    checks.append(('expert_catalogue.py: ZIP inventoried, JSON written next to it, version added to the catalogue',
                   code == 0 and grown.versions == ['4.4.0', '4.13.0', '4.99.0'] and len(list(zdir.glob('expert-catalogue-*.json'))) == 1
                   and grown.names(grown.module_match('90001', cl.runtime_fingerprint(B))['v']) == ['4.13.0', '4.99.0']))

    # ---- what is generated does not depend on the catalogue
    base, records = prg_to_hs3.synthetic_fixture(tmp / 'gen')
    gsrc = project(tmp, records + ['6001|77|90001|0|0'] + A, name='gen.dat')

    def digest(out):
        h = hashlib.sha256()
        for f in sorted(pathlib.Path(out).rglob('*')):
            if f.is_file():
                h.update(f.relative_to(out).as_posix().encode())
                h.update(f.read_bytes())
        return h.hexdigest()
    outs = []
    for n, catalogue in enumerate((None, catfile, None)):
        if catalogue is not None:
            prg_to_hs3.requirements(gsrc, catalogue=catalogue)
        prg_to_hs3.generate(gsrc, base, tmp / ('g%d' % n), 'x')
        outs.append(digest(tmp / ('g%d' % n)))
    big = tmp / 'bigger.json'
    big.write_text(import_catalogue.dumps(bigger), 'utf-8')
    prg_to_hs3.requirements(gsrc, catalogue=big)
    prg_to_hs3.generate(gsrc, base, tmp / 'g3', 'x')
    outs.append(digest(tmp / 'g3'))
    checks.append(('generated project byte-identical with no catalogue, the catalogue, or a newly imported version',
                   len(set(outs)) == 1))
    rep = prg_to_hs3.generate(gsrc, base, tmp / 'g4', 'x', dependencies={'decision': 'continue', 'limitations': []})
    checks.append(('decision recorded in the report only when given', rep['dependencies']['decision'] == 'continue'
                   and digest(tmp / 'g4') == outs[0]))

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(checks), len(failed)))
    return 1 if failed else 0


if __name__ == '__main__':
    if '--self-test' in sys.argv[1:] or len(sys.argv) == 1:
        sys.exit(run_self_test())
    print(__doc__)
