#!/usr/bin/env python3
"""Blind offline round-trip benchmark of the reconstruction toolkit on real, independently made projects.

For every project of a local corpus (third-party HS3 projects, kept local, never in Git):

  reference     the original HS3 is compiled by the local Expert (Save in file / In Datei speichern, offline) into
                reference.hst: the program download a HomeServer would hold;
  blind         the generator gets a folder that holds only that reference.hst. The original HS3 is never
                passed to it; the template project (--base) is the vendor sample of the Expert installation;
  workflow      reconstruct.py: generated -> expert_checked -> compiled -> structurally_audited (step 04
                against reference.hst);
  independent   the reconstructed HS3 is compared with the retained original HS3 (record counts per source
                family, objects per datatype, logic, visualisation, QuadClient), which the generator never saw;
  inventory     every record family, datatype, logic module, visualisation element and QuadClient dependency
                that was left out, regenerated, or not supported.

Levels of the test, each implying the ones before:
  L1 reconstructed   generated, Expert check 0 errors, compiled (HST structure verified)
  L2 audited         the workflow's structural audit stage passed: step 04 finds no open difference with
                     reference.hst (accepted findings are weighed there) and the QuadClient rights do not differ.
                     An accepted-findings list never overrides a stage that needs review.
  (functional equivalence is never claimed: only a test on an installation can show it)

Results: <bench>/<id>/result.json (sanitized: counts, record codes, datatype codes, module numbers, stage
statuses, problem categories with numbers and quoted text removed) and <bench>/results.json. `publish` writes
the sanitized table as Markdown. Nothing of a project's content (names, texts, addresses) is in a result.

  python3 benchmark.py add ID ARCHIVE_OR_HS3 --bench DIR [--source URL] [--note TEXT]
  python3 benchmark.py run [ID ...] --bench DIR --base BASE.hs3 --blank BLANK.hs3 --expert "<program>"
                            [--home ENV] [--templates DIR] [--accept FILE]
  python3 benchmark.py publish --bench DIR [--out results.md]
  python3 benchmark.py --self-test
"""
import argparse
import collections
import hashlib
import json
import pathlib
import re
import shutil
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hs3_source  # noqa: E402

LEVELS = ('L1 reconstructed', 'L2 audited')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def sanitize(text):
    """A problem or finding as a category: quoted text, paths and numbers removed."""
    text = re.sub(r'"[^"]*"|\'[^\']*\'|«[^»]*»', 'S', str(text))
    text = re.sub(r'[A-Za-z]:\\\S*|(?<![\w])/(?=[^\s/]*[A-Za-z])\S+', 'P', text)
    # record codes and module numbers are format facts, not project content: kept
    keep = []
    text = re.sub(r'\b(record type|module) (\d+)\b', lambda m: keep.append(m.group(0)) or 'KEEPx%sx' % chr(65 + len(keep) - 1),
                  text)
    text = re.sub(r'\b\d+(?:[./]\d+)*\b', 'N', text)
    text = re.sub(r'KEEPx([A-Z])x', lambda m: keep[ord(m.group(1)) - 65], text)
    text = re.sub(r'\[[^\]]*\]', '[...]', text)
    return re.sub(r'\s+', ' ', text).strip()[:200]


# --------------------------------------------------------------------------- corpus

def manifest_path(bench):
    return pathlib.Path(bench) / 'corpus.json'


def load_manifest(bench):
    p = manifest_path(bench)
    return json.loads(p.read_text('utf-8')) if p.exists() else {}


def safe_extract(archive, dest):
    """Extract a ZIP into dest without leaving it (no absolute paths, no '..')."""
    dest = pathlib.Path(dest).resolve()
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            target = (dest / info.filename).resolve()
            if dest not in target.parents and target != dest:
                raise ValueError('archive member outside the folder: %r' % info.filename)
        z.extractall(dest)
    # nested archives (a ZIP with the project ZIP inside)
    for inner in list(dest.rglob('*.zip')):
        sub = inner.with_suffix('')
        if not sub.exists():
            safe_extract(inner, sub)


def find_projects(folder):
    """HS3 files of an extracted archive, with their asset folder (NAME/ next to NAME.hs3) if present."""
    out = []
    for hs3 in sorted(pathlib.Path(folder).rglob('*')):
        if hs3.is_file() and hs3.suffix.lower() == '.hs3':
            out.append({'hs3': hs3, 'assets': hs3.with_suffix('') if hs3.with_suffix('').is_dir() else None})
    return out


def add(bench, pid, src, source='', note=''):
    bench = pathlib.Path(bench)
    if not re.match(r'^[a-z0-9][a-z0-9_-]{0,40}$', pid):
        raise ValueError('ID: lower-case letters, digits, "-" and "_" only')
    d = bench / pid / 'original'
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    src = pathlib.Path(src)
    if zipfile.is_zipfile(src):
        safe_extract(src, d)
    elif src.suffix.lower() == '.hs3':
        shutil.copy2(src, d / src.name)
        if src.with_suffix('').is_dir():
            shutil.copytree(src.with_suffix(''), d / src.stem)
    else:
        raise ValueError('expected a ZIP archive or an HS3 file')
    projects = find_projects(d)
    m = load_manifest(bench)
    m[pid] = {'source': source, 'note': note, 'input': src.name, 'input_sha256': sha256(src),
              'projects': [{'hs3': str(p['hs3'].relative_to(d)), 'sha256': sha256(p['hs3']),
                            'assets': bool(p['assets'])} for p in projects]}
    manifest_path(bench).write_text(json.dumps(m, indent=1), 'utf-8')
    return m[pid]


# --------------------------------------------------------------------------- source statistics

DESIGN_VISU = ('17', '18')          # 17xxx design, 18xxx visualisation pages and elements


def source_stats(body):
    """Counts of an HS3 body that describe its structure without its content."""
    codes = collections.Counter(l.split('|', 1)[0] for l in body if hs3_source.is_record(l))
    objs = [l.split('|') for l in body if l.startswith(('11001|', '11002|'))]
    modules = collections.Counter(l.split('|')[7] for l in body if l.startswith('20101|') and len(l.split('|')) > 7)
    return {
        'records': dict(sorted(codes.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0)),
        'objects': {'internal': sum(1 for f in objs if f[0] == '11001'), 'external': sum(1 for f in objs if f[0] == '11002')},
        'object_datatypes': dict(sorted(collections.Counter(f[3] for f in objs if len(f) > 3).items(),
                                        key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0)),
        'logic': {'sheets': codes.get('20100', 0), 'blocks': codes.get('20101', 0), 'modules': dict(modules)},
        'visualisation': {c: n for c, n in codes.items() if c[:2] in DESIGN_VISU},
    }


def compare_sources(orig, rec):
    """Original HS3 (never seen by the generator) against the reconstruction."""
    a, b = source_stats(orig), source_stats(rec)
    fam = {}
    for c in sorted(set(a['records']) | set(b['records']), key=lambda c: int(c) if c.isdigit() else 0):
        x, y = a['records'].get(c, 0), b['records'].get(c, 0)
        if x != y:
            fam[c] = {'original': x, 'reconstructed': y}
    return {'original': a, 'reconstructed': b, 'record_count_differences': fam,
            'datatypes_missing': sorted(set(a['object_datatypes']) - set(b['object_datatypes']), key=int),
            'modules_missing': sorted(set(a['logic']['modules']) - set(b['logic']['modules']), key=int)}


# --------------------------------------------------------------------------- inventory from the generator report

def inventory(report):
    cov = report.get('coverage', {})
    states = collections.defaultdict(list)
    for code, c in cov.items():
        if code.startswith('_'):
            continue
        states[c.get('state', '?')].append(code)
    unknown = {code: {'records': u.get('records'), 'meaning': u.get('meaning'), 'impact': u.get('impact')}
               for code, u in report.get('unknown_records', {}).items()}
    lmc = report.get('logic_module_check', {})
    datatypes = sorted({m.group(1) for p in report.get('problems', [])
                        for m in [re.search(r'runtime datatype (\S+) has no known source code', p)] if m})
    return {
        'families': {k: sorted(v, key=lambda c: int(c) if c.isdigit() else 0) for k, v in sorted(states.items())},
        'not_modelled': unknown,
        'unsupported_datatypes': datatypes,
        'logic_modules': {k: (sorted(v, key=lambda x: int(x) if str(x).isdigit() else 0) if isinstance(v, list) else v)
                          for k, v in lmc.items() if k in ('built-in', 'installed', 'generated', 'differs', 'missing')},
        'quadclient': {'present': bool(report.get('quadclient')),
                       'notes': sorted({sanitize(x) for v in (report.get('quadclient') or {}).values()
                                        if isinstance(v, list) for x in v})[:40],
                       'placeholders': len((report.get('placeholders') or {}).get('tags', []))},
        'problems': sorted({sanitize(p) for p in report.get('problems', [])}),
        'assumptions': sorted({sanitize(p) for p in report.get('assumptions', [])}),
        'research_case': bool(report.get('research_case')),
    }


def level(stages):
    """L2 only when the structural audit stage itself passed. That stage already weighs the accepted findings
    and fails on differing QuadClient rights; nothing here can override a stage that needs review."""
    st = {k: (v or {}).get('status') for k, v in (stages or {}).items()}
    l1 = all(st.get(s) == 'passed' for s in ('generated', 'expert_checked', 'compiled'))
    l2 = l1 and st.get('structurally_audited') == 'passed'
    return 'L2 audited' if l2 else ('L1 reconstructed' if l1 else 'not reconstructed')


# --------------------------------------------------------------------------- run

def clear_project(projects, name):
    """Remove a benchmark project (name.hs3 and its folder) that an earlier run left in Projekte."""
    if not name.startswith('bench_'):
        raise ValueError('refusing to remove a project not made by the benchmark: %s' % name)
    for p in (projects / (name + '.hs3'), projects / name):
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()


def run_project(bench, pid, entry, a, env=None, workflow=None):
    """One project: reference compile, blind workflow, independent comparison, inventory -> result dict."""
    bench = pathlib.Path(bench)
    pdir = bench / pid
    res = {'id': pid, 'source': entry.get('source', ''), 'input_sha256': entry['input_sha256'], 'projects': []}
    for k, proj in enumerate(entry['projects']):
        tag = '%s_%d' % (pid.replace('-', '_'), k)
        r = {'hs3_sha256': proj['sha256'][:16]}
        res['projects'].append(r)
        orig = pdir / 'original' / proj['hs3']
        work = pdir / ('p%d' % k)
        if work.exists():
            shutil.rmtree(work)
        (work / 'blind').mkdir(parents=True)
        # 1 reference: the original compiled by Expert
        projects = pathlib.Path(a.base).resolve().parent.parent
        refname = 'bench_%s_ref' % tag
        hdr, body = hs3_source.read(orig.read_bytes())[:2]
        recname = 'bench_%s_rec' % tag
        for name in (refname, recname):        # a run replaces its own earlier output, nothing else
            clear_project(projects, name)
        if orig.with_suffix('').is_dir():
            # upload staging, transfer logs and plug-in assemblies are not part of the project
            shutil.copytree(orig.with_suffix(''), projects / refname,
                            ignore=shutil.ignore_patterns('hsupload', 'backup', 'transfer.log', 'project-transfer.xml'))
        (projects / (refname + '.hs3')).write_bytes(
            hs3_source.write(hdr, hs3_source.rename_body(body, refname + '.hs3'), refname + '.hs3'))
        ref = work / 'blind' / 'reference.hst'
        try:
            env.export_hst(a.home_path, str(projects / (refname + '.hs3')), str(ref))
            r['reference'] = 'compiled'
        except Exception as exc:
            r['reference'] = 'failed'
            r['reference_error'] = sanitize(str(exc).splitlines()[0] if str(exc) else exc)
            r['level'] = 'reference not compiled (research case: the original does not compile here)'
            continue
        # 2 blind workflow: the generator sees reference.hst only
        wargs = argparse.Namespace(
            input=str(ref), reference=str(ref), base=a.base, blank=a.blank, expert=a.expert, templates=a.templates,
            out=str(projects), name=recname, work=str(work / 'workflow'), home=a.home, stop_after=None,
            accept=a.accept, placeholders='create', allow_damaged_input=False, allow_unverified_version=False,
            mode='wine', names='observed', lang='en',
            # non-interactive: the benchmark never prompts; missing modules get the experimental rebuild
            deps=str(work / 'dependencies'), deps_policy='rebuild',
            # --supplied: what a user would supply from the original project folder (its design folders and its
            # hs_logic module files); without it the generator sees reference.hst only
            design_dir=[str(orig.with_suffix(''))] if getattr(a, 'supplied', False) else [],
            hsl_dir=[str(orig.with_suffix('') / 'hs_logic')] if getattr(a, 'supplied', False) else [])
        r['supplied'] = bool(getattr(a, 'supplied', False))
        code = workflow(wargs)
        rep_path = work / 'workflow' / 'report.json'
        report = json.loads(rep_path.read_text('utf-8')) if rep_path.exists() else {}
        r['workflow_exit'] = code
        r['stages'] = {k: v.get('status') for k, v in (report.get('stages') or {}).items()}
        audit = report.get('audit_summary', {})
        r['audit'] = {'findings': audit.get('findings'), 'unjudged': audit.get('unjudged_findings'),
                      'open': sorted({sanitize(f) for f in audit.get('open', [])})}
        r['level'] = level(report.get('stages'))
        r['rights_changed'] = bool(audit.get('rights_changed'))
        r['firmware'] = (report.get('version') or {}).get('firmware')
        r['inventory'] = inventory(report)
        # 3 independent comparison with the retained original
        rec_hs3 = projects / (recname + '.hs3')
        if rec_hs3.exists():
            r['independent'] = compare_sources(body, hs3_source.read(rec_hs3.read_bytes())[1])
    (pdir / 'result.json').write_text(json.dumps(res, indent=1), 'utf-8')
    return res


def run(a, env=None, workflow=None):
    m = load_manifest(a.bench)
    ids = a.ids or sorted(m)
    if env is None:
        import expert_env
        env = expert_env
        a.home_path = pathlib.Path(a.home).expanduser().resolve() if a.home else expert_env.DEFAULT_HOME
        expert_env.load_folder(a.home_path)
    if workflow is None:
        import reconstruct

        def workflow(wargs):
            return reconstruct.Workflow(wargs).run()
    results = {}
    for pid in ids:
        print('== %s' % pid)
        results[pid] = run_project(a.bench, pid, m[pid], a, env, workflow)
        for p in results[pid]['projects']:
            print('   %s  %s' % (p['hs3_sha256'], p.get('level')))
    agg = pathlib.Path(a.bench) / 'results.json'
    old = json.loads(agg.read_text('utf-8')) if agg.exists() else {}
    old.update(results)
    agg.write_text(json.dumps(old, indent=1), 'utf-8')
    return results


# --------------------------------------------------------------------------- publish

def publish(bench):
    res = json.loads((pathlib.Path(bench) / 'results.json').read_text('utf-8'))
    out = ['| Corpus ID | Project | Reference | Level | Stages | Audit findings | Not rebuilt families | '
           'Unsupported datatypes | Logic modules missing | Problems |',
           '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for pid, r in sorted(res.items()):
        for p in r['projects']:
            inv = p.get('inventory', {})
            st = p.get('stages', {})
            out.append('| %s | %s | %s | %s | %s | %s | %s | %s | %s | %d |' % (
                pid, p['hs3_sha256'], p.get('reference'), p.get('level'),
                ' '.join('%s:%s' % (k[:4], (v or '-')[:4]) for k, v in st.items()) or '-',
                '-' if 'audit' not in p else '%s + %s unjudged' % (p['audit']['findings'], p['audit']['unjudged']),
                ', '.join(inv.get('families', {}).get('left out', [])) or '-',
                ', '.join(inv.get('unsupported_datatypes', [])) or '-',
                ', '.join(inv.get('logic_modules', {}).get('missing', []) or []) or '-',
                len(inv.get('problems', []))))
    return '\n'.join(out)


# --------------------------------------------------------------------------- self-test

def run_self_test():
    import tempfile
    sys.path.insert(0, str(HERE))
    import prg_to_hs3
    checks = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='bench_test_'))
    try:
        base, records = prg_to_hs3.synthetic_fixture(tmp / 'tpl')
        # a third-party project: an HS3 with an asset folder, zipped with a nested ZIP
        proj = tmp / 'src' / 'Demo.hs3'
        proj.parent.mkdir()
        shutil.copy2(base, proj)
        (tmp / 'src' / 'Demo').mkdir()
        (tmp / 'src' / 'Demo' / 'a.txt').write_text('x')
        inner = tmp / 'inner.zip'
        with zipfile.ZipFile(inner, 'w') as z:
            z.write(proj, 'Demo.hs3')
            z.write(tmp / 'src' / 'Demo' / 'a.txt', 'Demo/a.txt')
        outer = tmp / 'outer.zip'
        with zipfile.ZipFile(outer, 'w') as z:
            z.write(inner, 'pkg/inner.zip')
        bench = tmp / 'bench'
        e = add(bench, 'demo-1', outer, source='https://example.invalid/demo')
        checks.append(('nested archive extracted, project and asset folder found',
                       len(e['projects']) == 1 and e['projects'][0]['assets']))
        bad = tmp / 'bad.zip'
        with zipfile.ZipFile(bad, 'w') as z:
            z.writestr('../evil.hs3', 'x')
        try:
            add(bench, 'demo-2', bad)
            refused = False
        except ValueError:
            refused = True
        checks.append(('archive member outside the folder refused', refused and not (tmp / 'bench' / 'evil.hs3').exists()))

        seen = {}

        class Env:
            def export_hst(self, home, hs3, hst):
                pathlib.Path(hst).write_bytes(b'HST')
                seen['ref_from'] = hs3

        def workflow(wargs):
            seen['inputs'] = [wargs.input, wargs.reference, wargs.base, wargs.blank]
            seen['blind_listing'] = sorted(p.name for p in pathlib.Path(wargs.input).parent.iterdir())
            w = pathlib.Path(wargs.work)
            w.mkdir(parents=True)
            hdr, body = hs3_source.read(pathlib.Path(base).read_bytes())[:2]
            pathlib.Path(wargs.out, wargs.name + '.hs3').write_bytes(hs3_source.write(hdr, body[:-3] + body[-1:], 'x.hs3'))
            rep = {'stages': {s: {'status': 'passed'} for s in ('generated', 'expert_checked', 'compiled')},
                   'audit_summary': {'findings': 1, 'unjudged_findings': 0, 'open': ['record type 4000: 3 in reference, 2 in export']},
                   'problems': ['object 12: runtime field 30 ("Kitchen light") has no known source field',
                                'runtime datatype 99 has no known source code; 1 object(s) left out: [7]'],
                   'coverage': {'4000': {'state': 'reconstructed'}, '8301': {'state': 'left out'}},
                   'logic_module_check': {'missing': ['12345']}}
            rep['stages']['structurally_audited'] = {'status': 'needs_review'}
            (w / 'report.json').write_text(json.dumps(rep))
            return 2
        a = argparse.Namespace(bench=str(bench), ids=['demo-1'], base=str(base), blank=str(base), expert='E',
                               templates=None, home=None, accept=None, home_path=None)
        full = run(a, Env(), workflow)['demo-1']
        res = full['projects'][0]
        orig = bench / 'demo-1' / 'original'
        checks.append(('the generator gets the reference HST only, never the original HS3',
                       seen['blind_listing'] == ['reference.hst']
                       and not any(str(orig) in str(x) for x in seen['inputs'])))
        checks.append(('the original is compiled to the reference', 'bench_demo_1_0_ref.hs3' in seen['ref_from']))
        checks.append(('level: compiled with open audit findings is L1', res['level'] == 'L1 reconstructed'))
        passed = {s: {'status': 'passed'} for s in ('generated', 'expert_checked', 'compiled')}
        checks.append(('level: an audit stage that needs review stays L1, whatever was accepted (e.g. rights differ)',
                       level(dict(passed, structurally_audited={'status': 'needs_review'})) == 'L1 reconstructed'
                       and level(dict(passed, structurally_audited={'status': 'passed'})) == 'L2 audited'
                       and level(dict(passed, structurally_audited={'status': 'not done'})) == 'L1 reconstructed'))
        text = json.dumps(full)
        checks.append(('results hold no project text, but the public source', 'Kitchen' not in text
                       and full['source'] == 'https://example.invalid/demo'))
        checks.append(('inventory: left-out family, unsupported datatype, missing module',
                       res['inventory']['families'].get('left out') == ['8301']
                       and res['inventory']['unsupported_datatypes'] == ['99']
                       and res['inventory']['logic_modules']['missing'] == ['12345']))
        checks.append(('independent comparison against the retained original',
                       bool(res['independent']['record_count_differences'])))
        checks.append(('publish writes a table', 'demo-1' in publish(bench)))
        checks.append(('sanitize keeps record codes and module numbers, removes counts, text and paths',
                       sanitize('record type 8022: 118/2 lines; see /tmp/x.json, module 9002 "Kitchen" 1/2/3')
                       == 'record type 8022: N lines; see P module 9002 S N'))
        pr = tmp / 'Projekte'
        (pr / 'bench_x_rec').mkdir(parents=True)
        (pr / 'bench_x_rec.hs3').write_text('old')
        (pr / 'mine.hs3').write_text('user')
        clear_project(pr, 'bench_x_rec')
        try:
            clear_project(pr, 'mine')
            guarded = False
        except ValueError:
            guarded = True
        checks.append(('a rerun clears its own earlier output, never another project',
                       not (pr / 'bench_x_rec').exists() and not (pr / 'bench_x_rec.hs3').exists()
                       and (pr / 'mine.hs3').exists() and guarded))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--self-test', action='store_true')
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('add')
    p.add_argument('id'); p.add_argument('archive'); p.add_argument('--bench', required=True)
    p.add_argument('--source', default=''); p.add_argument('--note', default='')
    p = sub.add_parser('run')
    p.add_argument('ids', nargs='*'); p.add_argument('--bench', required=True)
    p.add_argument('--base', required=True); p.add_argument('--blank', required=True)
    p.add_argument('--expert', required=True); p.add_argument('--templates'); p.add_argument('--home')
    p.add_argument('--accept')
    p.add_argument('--supplied', action='store_true',
                   help='let the generator use the original project\'s design folders and hs_logic files, as a user '
                        'who supplies them would (prg_to_hs3.py --needs); default: the HST only')
    p = sub.add_parser('publish')
    p.add_argument('--bench', required=True); p.add_argument('--out')
    a = ap.parse_args(argv)
    if a.self_test:
        return run_self_test()
    if a.cmd == 'add':
        e = add(a.bench, a.id, a.archive, a.source, a.note)
        print('%s: %d project(s)' % (a.id, len(e['projects'])))
        return 0
    if a.cmd == 'run':
        res = run(a)
        return 0 if all(p.get('level') == 'L2 audited' for r in res.values() for p in r['projects']) else 2
    if a.cmd == 'publish':
        text = publish(a.bench)
        if a.out:
            pathlib.Path(a.out).write_text(text + '\n', 'utf-8')
        print(text)
        return 0
    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
