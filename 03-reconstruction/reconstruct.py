#!/usr/bin/env python3
"""The complete offline reconstruction workflow, one stage after another, each recorded with its evidence.

  1 generated             prg_to_hs3.py writes the HS3 project and its report
  2 expert_checked        Expert's own project check (expert_env.py check) reports no errors
  3 compiled              Expert exports an HST that passes the structural check (expert_env.py export)
  4 structurally_audited  hst_audit.py compares the HST with the original program download, QuadClient object
                          rights are compared; without differences the stage passes, otherwise it needs review
  5 functionally_verified never set here: only the owner's test on the installation can show it

A successful compilation is not functional equivalence, and a clean audit is not either: the audit compares
what Expert compiled, not how the installation behaves. Nothing is sent to a HomeServer; Expert runs under
Wine with "In Datei speichern" only.

  python3 reconstruct.py INPUT --reference PRG.DAT --base TEMPLATE.hs3 --blank BLANK.hs3 --expert "<program>" \\
          --out PROJECTS/ --name NAME --work WORKDIR [--home ENV] [--stop-after STAGE] [--accept FILE]

INPUT is a decoded folder, a PRG.DAT or an HST; --reference is the original program download the export is
audited against (INPUT itself when it is a PRG.DAT or HST). --accept names a file of audit findings already
reviewed and accepted (one per line, exactly as hst_audit prints them); only then can stage 4 pass with them.
Exit status: 0 when every stage run passed, 2 when one needs review, 1 when one failed, 3 for a research case.
"""
import argparse
import importlib.util
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prg_to_hs3  # noqa: E402
import recon_checks  # noqa: E402

RUN_STAGES = recon_checks.STAGES[:4]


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
        self.report = prg_to_hs3.generate(a.input, a.base, a.out, a.name, a.expert, a.templates, a.blank,
                                          a.allow_damaged_input, a.allow_unverified_version, a.placeholders)
        self.report['workflow'] = {'input': str(a.input), 'reference': str(self.reference())}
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
        problems = recon_checks.verify_hst(hst.read_bytes())
        if problems:
            return self.stage('compiled', 'failed', 'HST structure: %s' % '; '.join(problems))
        self.report['workflow']['hst'] = hst.name
        return self.stage('compiled', 'passed', '%s written; structure verified' % hst.name)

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
        p = pathlib.Path(self.a.input)
        if p.is_file() and not p.name.lower().endswith('.json'):
            return p
        raise prg_to_hs3.GenerateError('a decoded folder as input needs --reference (the original PRG.DAT)')

    def run(self):
        self.reference()                        # fail early, before anything is written
        for name in RUN_STAGES:
            status = getattr(self, name)()
            if status != 'passed' or name == self.a.stop_after:
                break
        best = recon_checks.highest_stage(self.report)
        print('highest stage passed: %s; functional verification is up to the owner '
              '(recon_checks.py stage %s functionally_verified passed --evidence "...")' % (best, self.report_path))
        return {'passed': 0, 'needs_review': 2, 'failed': 1}[status]


def parser():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('input', nargs='?')
    ap.add_argument('--reference', help='original program download (PRG.DAT or HST) to audit against')
    ap.add_argument('--base'); ap.add_argument('--blank'); ap.add_argument('--expert'); ap.add_argument('--templates')
    ap.add_argument('--out'); ap.add_argument('--name', default='Recovered'); ap.add_argument('--work')
    ap.add_argument('--home', help='expert_env.py environment folder')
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
                                     name, '--work', str(tmp / ('w_' + name))] + list(extra))
            wf = Workflow(a, env)
            return wf.run(), wf.report

        code, rep = run('clean', Env())
        st = {k: v['status'] for k, v in rep['stages'].items()}
        checks += [('clean round trip: four stages pass, functional verification not set',
                    code == 0 and st == {'generated': 'passed', 'expert_checked': 'passed', 'compiled': 'passed',
                                         'structurally_audited': 'passed', 'functionally_verified': 'not done'})]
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
    missing = [k for k in ('input', 'base', 'out', 'work') if not getattr(a, k)]
    if missing:
        parser().error('required: %s' % ', '.join(missing))
    try:
        return Workflow(a).run()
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
