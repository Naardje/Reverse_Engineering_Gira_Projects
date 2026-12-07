#!/usr/bin/env python3
"""The complete offline reconstruction workflow, one stage after another, each recorded with its evidence.

  1 generated             prg_to_hs3.py writes the HS3 project and its report
  2 expert_checked        Expert's own project check (Check / Prüfen) reports no errors
  3 compiled              Expert exports an HST (Transfer / Übertragen -> Save in file / In Datei speichern) that
                          passes the structural check
  4 structurally_audited  hst_audit.py compares the HST with the original program download, QuadClient object
                          rights are compared; without differences the stage passes, otherwise it needs review
  5 functionally_verified never set here: only the owner's test on the installation can show it

A successful compilation is not functional equivalence, and a clean audit is not either: the audit compares
what Expert compiled, not how the installation behaves. Nothing is sent to a HomeServer.

Two modes for stages 2 and 3:
  manual (default)  you run them in your own Expert. The workflow stops after stage 1 (exit status 4) and writes
                    NEXT-STEPS.txt in WORKDIR; then give it the HST you saved:
                    python3 reconstruct.py --resume --work WORKDIR --hst SAVED.hst --checked [--accept FILE]
                    --checked confirms that Expert's check (Check / Prüfen) reported no errors.
  wine              expert_env.py runs Expert under Wine and drives it (Linux; for tests and many projects).

  python3 reconstruct.py INPUT --reference PRG.DAT --base TEMPLATE.hs3 --blank BLANK.hs3 --expert "<program>" \\
          --out PROJECTS/ --name NAME --work WORKDIR [--mode manual|wine] [--home ENV] [--stop-after STAGE]
          [--accept FILE] [--names observed|inferred|legacy] [--lang en]

INPUT is a decoded folder, a PRG.DAT or an HST; --reference is the original program download the export is
audited against (INPUT itself when it is a PRG.DAT or HST). --accept names a file of audit findings already
reviewed and accepted (one per line, exactly as hst_audit prints them); only then can stage 4 pass with them.
Exit status: 0 when every stage run passed, 2 when one needs review, 1 when one failed, 3 for a research case,
4 when the manual Expert steps are next.
"""
import argparse
import importlib.util
import json
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prg_to_hs3  # noqa: E402
import recon_checks  # noqa: E402
import dependencies  # noqa: E402

RUN_STAGES = recon_checks.STAGES[:4]
MODES = ('manual', 'wine')
WAITING = 4                                     # exit status: the manual Expert steps are next
CANCELLED = dependencies.CANCELLED              # exit status: cancelled at the dependency step


class Cancelled(Exception):
    pass

NEXT_STEPS = """Next steps in your own Gira HS/FS Expert ({version})

The project was written to:
  {hs3}
  {folder}   (its folder; keep it next to the .hs3)

1. Copy both into Expert's project folder if they are not there yet
   (usually Documents\\Gira\\HS+FS Experte {version}\\Projekte).
   Labels below: English Expert / German Expert.
2. Open {name}.hs3 in Expert and click "Check" / "Prüfen" in the toolbar.
   It must report "No errors found." / "Keine Fehler gefunden.".
   If it reports errors, do not change the project by hand: keep the list and report it.
3. "Transfer" / "Übertragen" -> tab "Save in file" / "In Datei speichern" -> choose a file name
   -> "Start" / "Starten", until "File successfully saved." / "Datei erfolgreich gespeichert.".
   Never use "Via network" / "Über Netzwerk": nothing is sent to a HomeServer in this workflow.
4. Give the saved HST back to the workflow; it checks the file and audits it against the original:

   python3 reconstruct.py --resume --work "{work}" --hst "<saved file>.hst" --checked

   --checked confirms that the check in step 2 reported no errors.
"""


def hst_audit():
    spec = importlib.util.spec_from_file_location('hst_audit', HERE.parent / '04-validation' / 'hst_audit.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Workflow:
    def __init__(self, args, env=None):
        self.a = args
        self.work = pathlib.Path(args.work)
        self.work.mkdir(parents=True, exist_ok=True)
        self.report_path = self.work / 'report.json'
        self.report = None
        self.env = env                          # expert_env module (replaceable in tests)

    def save(self):
        tmp = self.report_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.report, indent=1, ensure_ascii=False), 'utf-8')
        tmp.replace(self.report_path)

    def stage(self, name, status, evidence):
        recon_checks.set_stage(self.report, name, status, evidence)
        self.save()
        print('%-22s %-12s %s' % (name, status, evidence))
        return status

    def expert(self):
        if self.env is None:
            import expert_env
            home = pathlib.Path(self.a.home).expanduser().resolve() if self.a.home else expert_env.DEFAULT_HOME
            expert_env.load_folder(home)
            self.env = expert_env
            self.home = home
        return self.env

    # --- stages
    def generated(self):
        a = self.a
        # what the input needs from outside (logic modules, designs, QuadClient templates, plug-ins, symbols):
        # inventoried from the input and resolved before anything is written (dependencies.py)
        design_dirs = list(getattr(a, 'design_dir', None) or ())
        hsl_dirs = list(getattr(a, 'hsl_dir', None) or ())
        deps = pathlib.Path(getattr(a, 'deps', None) or self.work / 'dependencies')
        dependencies.init_folder(deps)
        policy = getattr(a, 'deps_policy', None) or dependencies.default_policy()
        records, files, _ = prg_to_hs3.load_source(a.input)      # loaded once; every rescan reuses these
        catalogue = getattr(a, 'catalogue', 'default')

        def scan():
            items = dependencies.inventory(records, files, a.expert, deps, design_dirs, hsl_dirs)
            if catalogue != 'none':     # classification only (catalogue/README.md); never changes what is written
                need = prg_to_hs3.requirements(a.input, a.expert, design_dirs + [deps / 'designs'],
                                               hsl_dirs + [deps / 'hsl'], catalogue=catalogue, loaded=(records, files))
                dependencies.annotate(items, need.get('checklist'))
            return items
        items, decision, chosen = dependencies.resolve(scan, policy)
        manifest = dependencies.manifest(items, a.input, a.expert, deps, policy, chosen)
        manifest['decision'] = decision
        (self.work / 'dependencies.json').write_text(json.dumps(manifest, indent=1, ensure_ascii=False), 'utf-8')
        for it in items:
            if it['state'] not in ('available', 'generated'):
                print('%-22s %-12s %s %s: %s' % ('dependency', it['state'], it['kind'], it['id'], it['resolution']))
        if decision == 'cancel':
            raise Cancelled('cancelled at the dependency step (policy %s); see %s' % (policy, self.work /
                                                                                     'dependencies.json'))
        need = prg_to_hs3.requirements(a.input, a.expert, design_dirs + [deps / 'designs'], hsl_dirs + [deps / 'hsl'],
                                       catalogue=catalogue, loaded=(records, files))
        tpl = dependencies.supplied_template_dir(deps, self.work / 'supplied-templates')
        base, template = prg_to_hs3.template_project(a.base, a.expert, self.work, getattr(a, 'lang', 'en'))
        if template:
            print('%-22s %s (%s), unpacked in %s' % ('template', template['sample'], template['language'],
                                                    pathlib.Path(base).parent))
        self.report = prg_to_hs3.generate(a.input, base, a.out, a.name, a.expert, a.templates, a.blank,
                                          a.allow_damaged_input, a.allow_unverified_version, a.placeholders,
                                          getattr(a, 'names', 'observed'), getattr(a, 'lang', 'en'),
                                          design_dirs + [deps / 'designs'], hsl_dirs + [deps / 'hsl'],
                                          rebuild_modules=decision != 'continue',
                                          extra_template_dirs=[tpl] if tpl else (),
                                          quad_packages=dependencies.supplied_packages(deps))
        self.report['template'] = template or {'project': str(a.base), 'note': 'given with --base'}
        self.report['dependencies'] = {'manifest': 'dependencies.json', 'decision': decision, 'policy': policy,
                                       'open': manifest['open']}
        self.report.pop('semantics_model', None)
        self.report['requirements'] = need
        self.report['workflow'] = {'input': str(a.input), 'reference': str(self.reference().resolve()),
                                   'mode': getattr(a, 'mode', 'wine'), 'name': a.name,
                                   'out': str(pathlib.Path(a.out).resolve())}
        self.save()
        print('%-22s %-12s %s' % ('generated', 'passed', self.report['stages']['generated']['evidence']))
        return 'passed'

    def expert_checked(self):
        env = self.expert()
        hs3 = pathlib.Path(self.a.out) / (self.a.name + '.hs3')
        try:
            count, rows = env.check_project(getattr(self, 'home', None), str(hs3))
        except Exception as exc:              # an Expert or Wine failure is a failed stage, never a pass
            return self.stage('expert_checked', 'failed', 'Expert check did not run: %s' % exc)
        (self.work / 'expert_check.txt').write_text(env.format_check(count, rows, limit=10000), 'utf-8')
        if count == 0:
            return self.stage('expert_checked', 'passed', 'Expert project check: 0 errors')
        return self.stage('expert_checked', 'failed', 'Expert project check: %d error(s), see expert_check.txt' % count)

    def compiled(self):
        env = self.expert()
        hs3 = pathlib.Path(self.a.out) / (self.a.name + '.hs3')
        hst = self.work / (self.a.name + '.hst')
        try:
            env.export_hst(getattr(self, 'home', None), str(hs3), str(hst))
        except Exception as exc:
            return self.stage('compiled', 'failed', 'export failed: %s' % exc)
        return self.verify_compiled(hst, '%s written' % hst.name)

    def verify_compiled(self, hst, what):
        problems = recon_checks.verify_hst(hst.read_bytes())
        if problems:
            return self.stage('compiled', 'failed', 'HST structure: %s' % '; '.join(problems))
        self.report['workflow']['hst'] = hst.name
        return self.stage('compiled', 'passed', '%s; structure verified' % what)

    def structurally_audited(self):
        hst = self.work / (self.a.name + '.hst')
        ref = self.reference()
        audit = hst_audit()
        raw_ref = ref.read_bytes()
        result = audit.audit(hst.read_bytes(), raw_ref)
        (self.work / 'audit.json').write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str), 'utf-8')
        records_ref, files_ref = prg_to_hs3.load_input(ref)
        rights = recon_checks.compare_rights(recon_checks.object_rights(files_ref),
                                             recon_checks.object_rights(prg_to_hs3.load_input(hst)[1]))
        self.report['quadclient_rights_comparison'] = rights
        accepted = set()
        if self.a.accept:
            accepted = {l.strip() for l in pathlib.Path(self.a.accept).read_text('utf-8').splitlines() if l.strip()}
        open_findings = [f for f in result['findings'] + result['unjudged_findings'] if f.strip() not in accepted]
        rights_bad = rights.get('comparable') and (rights['changed'] or rights['only_reference'])
        self.report['audit_summary'] = {'findings': len(result['findings']),
                                        'unjudged_findings': len(result['unjudged_findings']),
                                        'accepted': len(accepted), 'open': open_findings,
                                        'rights_changed': bool(rights_bad)}
        evidence = 'hst_audit: %d finding(s), %d unjudged, %d open after accepted list; rights %s' % (
            len(result['findings']), len(result['unjudged_findings']), len(open_findings),
            'differ' if rights_bad else ('equal' if rights.get('comparable') else 'not comparable'))
        if open_findings or rights_bad:
            return self.stage('structurally_audited', 'needs_review', evidence + '; see audit.json')
        return self.stage('structurally_audited', 'passed', evidence)

    def reference(self):
        if self.a.reference:
            return pathlib.Path(self.a.reference)
        if self.report and self.report.get('workflow', {}).get('reference'):
            return pathlib.Path(self.report['workflow']['reference'])
        p = pathlib.Path(self.a.input)
        if p.is_file() and not p.name.lower().endswith('.json'):
            return p
        raise prg_to_hs3.GenerateError('a decoded folder as input needs --reference (the original PRG.DAT)')

    def run(self):
        self.reference()                        # fail early, before anything is written
        manual = getattr(self.a, 'mode', 'wine') == 'manual'
        for name in RUN_STAGES:
            status = getattr(self, name)()
            if status != 'passed' or name == self.a.stop_after:
                break
            if manual and name == 'generated':
                return self.wait_for_expert()
        return self.finish(status)

    def finish(self, status):
        best = recon_checks.highest_stage(self.report)
        print('highest stage passed: %s; functional verification is up to the owner '
              '(recon_checks.py stage %s functionally_verified passed --evidence "...")' % (best, self.report_path))
        return {'passed': 0, 'needs_review': 2, 'failed': 1}[status]

    def wait_for_expert(self):
        """Manual mode: the project check and the export are done by the user in their own Expert."""
        wf = self.report['workflow']
        out = pathlib.Path(wf['out'])
        text = NEXT_STEPS.format(version=(self.report.get('profile') or {}).get('version', ''), name=wf['name'],
                                 hs3=out / (wf['name'] + '.hs3'), folder=out / wf['name'],
                                 work=self.work.resolve())
        (self.work / 'NEXT-STEPS.txt').write_text(text, 'utf-8')
        print()
        print(text)
        print('(also written to %s)' % (self.work / 'NEXT-STEPS.txt'))
        return WAITING

    def resume(self, hst, checked):
        """Manual mode, second half: the user's Expert check and saved HST -> stages 2, 3 and 4."""
        if not self.report_path.exists():
            raise prg_to_hs3.GenerateError('no report.json in %s: run the workflow first' % self.work)
        self.report = json.loads(self.report_path.read_text('utf-8'))
        if self.report.get('stages', {}).get('generated', {}).get('status') != 'passed':
            raise prg_to_hs3.GenerateError('the project was not generated in %s' % self.work)
        if not checked:
            raise prg_to_hs3.GenerateError('confirm with --checked that Expert\'s check (Check / Prüfen) reported no '
                                           'errors; if it reported errors, the project is not ready')
        hst = pathlib.Path(hst)
        if not hst.is_file():
            raise prg_to_hs3.GenerateError('HST not found: %s' % hst)
        self.a.name = self.report['workflow']['name']
        self.reference()
        self.stage('expert_checked', 'passed', 'Expert project check: no errors, confirmed by the user (manual mode)')
        target = self.work / (self.a.name + '.hst')
        if hst.resolve() != target.resolve():
            shutil.copyfile(hst, target)
        status = self.verify_compiled(target, 'HST saved by the user in Expert (%s)' % hst.name)
        if status == 'passed' and self.a.stop_after != 'compiled':
            status = self.structurally_audited()
        return self.finish(status)


def parser():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('input', nargs='?')
    ap.add_argument('--reference', help='original program download (PRG.DAT or HST) to audit against')
    ap.add_argument('--base'); ap.add_argument('--blank'); ap.add_argument('--expert'); ap.add_argument('--templates')
    ap.add_argument('--out'); ap.add_argument('--name', default='Recovered'); ap.add_argument('--work')
    ap.add_argument('--mode', choices=MODES, default='manual',
                    help='manual: you run the Expert check and export yourself (default); wine: expert_env.py does')
    ap.add_argument('--home', help='expert_env.py environment folder (--mode wine)')
    ap.add_argument('--resume', action='store_true', help='manual mode: continue with the HST saved in Expert')
    ap.add_argument('--hst', help='with --resume: the HST you saved with Transfer / Übertragen -> Save in file / In Datei speichern')
    ap.add_argument('--checked', action='store_true',
                    help='with --resume: Expert\'s check (Check / Prüfen) reported no errors')
    ap.add_argument('--names', choices=prg_to_hs3.NAME_POLICIES, default='observed')
    ap.add_argument('--lang', default='en')
    ap.add_argument('--design-dir', action='append', default=[],
                    help='design folder the user supplies (see prg_to_hs3.py --needs); repeatable')
    ap.add_argument('--hsl-dir', action='append', default=[],
                    help='folder of logic module files <ID>_<name>.hsl the user supplies; repeatable')
    ap.add_argument('--deps', help='dependency folder (default: WORK/dependencies); rescanned on every run')
    ap.add_argument('--catalogue', default='default',
                    help="dependency catalogue for the classification (default: catalogue/catalogue.json; 'none')")
    ap.add_argument('--deps-policy', choices=dependencies.POLICIES,
                    help='missing dependencies: ask (default on a terminal), continue (report them as '
                         'unsupported), rebuild (default otherwise: experimental rebuild where possible) or stop')
    ap.add_argument('--stop-after', choices=RUN_STAGES)
    ap.add_argument('--accept', help='file of reviewed and accepted audit findings')
    ap.add_argument('--placeholders', choices=prg_to_hs3.PLACEHOLDER_POLICIES, default='create')
    ap.add_argument('--allow-damaged-input', action='store_true')
    ap.add_argument('--allow-unverified-version', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    return ap


def run_self_test():
    """Offline: Expert replaced by a stub that 'exports' the original records as an HST."""
    import shutil
    import tempfile
    audit = hst_audit()
    checks = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='reconstruct_test_'))
    try:
        base, records = prg_to_hs3.synthetic_fixture(tmp)
        prg = prg_to_hs3.prg_decode.build_prg(records)
        (tmp / 'in.dat').write_bytes(prg)

        class Env:
            def __init__(self, errors=0, export_records=None, truncate=False):
                self.errors, self.export_records, self.truncate = errors, export_records, truncate

            def check_project(self, home, hs3):
                assert isinstance(hs3, str), 'expert_env takes paths as strings'
                return self.errors, [('x', 'error')] * self.errors

            def format_check(self, count, rows, limit=40):
                return '%d error(s)' % count

            def export_hst(self, home, hs3, hst):
                assert isinstance(hs3, str) and isinstance(hst, str), 'expert_env takes paths as strings'
                raw = audit.build_hst(self.export_records or records, {}, comments=False)
                import hashlib
                import io
                import zipfile
                z = zipfile.ZipFile(io.BytesIO(raw))
                hs = z.read('hs.dat')
                out = io.BytesIO()
                with zipfile.ZipFile(out, 'w') as w:
                    md5 = hashlib.md5(hs).hexdigest()
                    w.writestr('info.dat', 'FW=145\r\nHS1=%s\r\nHS2=%s\r\n' % (md5, md5))
                    w.writestr('hs.dat', hs)
                data = out.getvalue()
                pathlib.Path(hst).write_bytes(data[:len(data) // 2] if self.truncate else data)

        def run(name, env, extra=()):
            a = parser().parse_args([str(tmp / 'in.dat'), '--base', str(base), '--out', str(tmp / 'out'), '--name',
                                     name, '--work', str(tmp / ('w_' + name)), '--mode', 'wine'] + list(extra))
            wf = Workflow(a, env)
            return wf.run(), wf.report

        # Without --base the template is Gira's sample project from the Expert folder (hsv/<lang>/*.hspt).
        expert = tmp / 'Expert'
        (expert / 'hsv' / 'en').mkdir(parents=True)
        import zipfile
        with zipfile.ZipFile(str(expert / 'hsv' / 'en' / 'muster-20110715-av-en.hspt'), 'w') as z:
            z.write(str(base), base.name)
            for f in base.with_suffix('').rglob('*'):
                z.write(str(f), f.relative_to(base.parent).as_posix())
        a = parser().parse_args([str(tmp / 'in.dat'), '--expert', str(expert), '--out', str(tmp / 'out'), '--name',
                                 'sample', '--work', str(tmp / 'w_sample'), '--mode', 'wine'])
        wf = Workflow(a, Env())
        code = wf.run()
        checks += [('without --base the sample project is unpacked from the Expert folder and used',
                    code == 0 and wf.report['template'].get('sample') == 'muster-20110715-av-en.hspt'
                    and any((tmp / 'w_sample' / 'template').rglob(base.name)))]
        try:
            main([str(tmp / 'in.dat'), '--out', str(tmp / 'out'), '--work', str(tmp / 'w_none')])
            refused = False
        except SystemExit as exc:
            refused = exc.code == 2
        checks += [('neither --base nor --expert: refused before anything is written',
                    refused and not (tmp / 'w_none').exists())]

        code, rep = run('clean', Env())
        st = {k: v['status'] for k, v in rep['stages'].items()}
        checks += [('clean round trip: four stages pass, functional verification not set',
                    code == 0 and st == {'generated': 'passed', 'expert_checked': 'passed', 'compiled': 'passed',
                                         'structurally_audited': 'passed', 'functionally_verified': 'not done'})]
        man = json.loads((tmp / 'w_clean' / 'dependencies.json').read_text('utf-8'))
        checks += [('dependency manifest written; without --expert nothing is claimed as available',
                    man['schema'] == dependencies.SCHEMA and man['decision'] == 'complete'
                    and (tmp / 'w_clean' / 'dependencies' / 'hsl').is_dir()
                    and all(i['state'] in ('unknown', 'generated') for i in man['items']))]
        code, rep = run('errs', Env(errors=2))
        checks += [('Expert check errors stop the workflow', code == 1
                    and rep['stages']['expert_checked']['status'] == 'failed'
                    and rep['stages']['compiled']['status'] == 'not done')]
        code, rep = run('trunc', Env(truncate=True))
        checks += [('incomplete HST is a failed compilation', code == 1 and rep['stages']['compiled']['status'] == 'failed')]
        changed = [r.replace('"1/1/1"', '"1/1/2"') for r in records]
        code, rep = run('diff', Env(export_records=changed))
        checks += [('audit differences need review, they never pass silently',
                    code == 2 and rep['stages']['structurally_audited']['status'] == 'needs_review'
                    and rep['audit_summary']['open'])]
        acc = tmp / 'accepted.txt'
        acc.write_text('\n'.join(rep['audit_summary']['open']), 'utf-8')
        code, rep = run('acc', Env(export_records=changed), ['--accept', str(acc)])
        checks += [('reviewed and accepted findings let the audit pass', code == 0
                    and rep['stages']['structurally_audited']['status'] == 'passed')]
        code, rep = run('stop', Env(), ['--stop-after', 'expert_checked'])
        checks += [('stop after a stage', code == 0 and rep['stages']['compiled']['status'] == 'not done')]
        # manual mode: stop after generating with instructions; resume with the user's HST
        code, rep = run('man', None, ['--mode', 'manual'])
        steps = (tmp / 'w_man' / 'NEXT-STEPS.txt')
        checks.append(('manual mode stops after generating and says what to do in Expert',
                       code == WAITING and rep['stages']['expert_checked']['status'] == 'not done'
                       and steps.exists() and all(label in steps.read_text('utf-8') for label in
                                                   ('Save in file', 'In Datei speichern', 'Via network', 'Über Netzwerk'))))
        saved = tmp / 'saved.hst'
        Env().export_hst(None, 'x', str(saved))

        def resume(work, hst, checked, extra=()):
            a = parser().parse_args(['--resume', '--work', str(work), '--hst', str(hst)]
                                    + (['--checked'] if checked else []) + list(extra))
            wf = Workflow(a)
            try:
                return wf.resume(a.hst, a.checked), wf.report
            except prg_to_hs3.GenerateError:
                return 'refused', None
        code, _ = resume(tmp / 'w_man', saved, False)
        checks.append(('resume without --checked is refused', code == 'refused'))
        bad = tmp / 'bad.hst'
        bad.write_bytes(saved.read_bytes()[:100])
        code, rep = resume(tmp / 'w_man', bad, True)
        checks.append(('resume with an incomplete HST: compilation failed, no audit',
                       code == 1 and rep['stages']['compiled']['status'] == 'failed'
                       and rep['stages']['structurally_audited']['status'] == 'not done'))
        code, rep = resume(tmp / 'w_man', saved, True)
        st = {k: v['status'] for k, v in rep['stages'].items()}
        checks.append(('resume with the saved HST: checked, compiled and audited against the original',
                       code == 0 and st['expert_checked'] == st['compiled'] == st['structurally_audited'] == 'passed'
                       and 'confirmed by the user' in rep['stages']['expert_checked']['evidence']))
        code, _ = resume(tmp / 'w_none', saved, True)
        checks.append(('resume without an earlier run is refused', code == 'refused'))
        try:
            a = parser().parse_args([str(tmp / 'dec'), '--base', str(base), '--out', str(tmp / 'out'), '--work',
                                     str(tmp / 'w_ref')])
            (tmp / 'dec').mkdir()
            Workflow(a, Env()).run()
            checks.append(('decoded folder without --reference refused before anything is written', False))
        except prg_to_hs3.GenerateError:
            checks.append(('decoded folder without --reference refused before anything is written',
                           not (tmp / 'out' / 'Recovered.hs3').exists()))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    a = parser().parse_args(argv)
    if a.self_test:
        return run_self_test()
    if a.resume:
        missing = [k for k in ('work', 'hst') if not getattr(a, k)]
        if missing:
            parser().error('--resume requires: %s' % ', '.join('--' + k for k in missing))
        try:
            return Workflow(a).resume(a.hst, a.checked)
        except prg_to_hs3.GenerateError as exc:
            print('ERROR:', exc, file=sys.stderr)
            return 1
    missing = [k for k in ('input', 'out', 'work') if not getattr(a, k)]
    if not a.base and not a.expert:
        missing.append('--expert (or --base)')
    if missing:
        parser().error('required: %s' % ', '.join(missing))
    try:
        return Workflow(a).run()
    except Cancelled as exc:
        print('CANCELLED:', exc, file=sys.stderr)
        return CANCELLED
    except prg_to_hs3.ResearchCase as exc:
        print('RESEARCH CASE:', exc, file=sys.stderr)
        pathlib.Path(a.work).mkdir(parents=True, exist_ok=True)
        (pathlib.Path(a.work) / 'research.json').write_text(json.dumps(exc.research, indent=1), 'utf-8')
        return 3
    except prg_to_hs3.GenerateError as exc:
        print('ERROR:', exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
