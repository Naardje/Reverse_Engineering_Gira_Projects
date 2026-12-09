#!/usr/bin/env python3
"""Regression tests of the guided recovery (workspace.py), with synthetic data only: no vendor files, no device.

Decoding and recording the owner's test run the real tools. The two steps that need Gira Expert (generating with
Gira's sample project, and auditing the HST Expert saved) are replaced by a stand-in that writes the same
report.json stages the real step 03 writes; their command lines are checked against step 03's own parser.

  python3 workspace_tests.py
"""
import contextlib
import io
import json
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gui_core as core  # noqa: E402
import workspace as wsm  # noqa: E402


def run(cmd):
    """Run a tool's command line as the window does; (exit code, output lines)."""
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, p.stdout.decode('utf-8', 'replace').splitlines()


def fixture(tmp):
    """A synthetic Expert 4.4 installation (from step 03's dependency fixture) and a synthetic PRG.DAT that needs
    logic modules, QuadClient templates, plug-ins and symbols: some there, some missing, one in another version."""
    core._step03()
    import dependencies
    import prg_decode
    prog, records, files = dependencies._fixture(tmp)
    gira = prog.parent
    expert = gira / 'HS+FS Experte 4.4'
    prog.rename(expert)
    docs = tmp / 'drive_c' / 'users' / 'Public' / 'Documents' / 'Gira'
    (docs / 'Expert X').rename(docs / 'HS+FS Experte 4.4')
    (expert / 'experte.exe').write_bytes(b'')           # no version resource: the folder name says 4.4
    records = ['1005|"20151001"'] + records
    prg = tmp / 'download' / 'prg.dat'
    prg.parent.mkdir()
    prg.write_bytes(prg_decode.build_prg(records, files))
    other = tmp / 'other' / 'prg.dat'
    other.parent.mkdir()
    other.write_bytes(prg_decode.build_prg(records[:1] + ['4000|' + '|'.join(['1'] * 21)]))
    return expert, prg, other


def fake_stages(work, stages):
    """What step 03 writes in report.json: the stages it reached (recon_checks.set_stage keeps their order)."""
    core._step03()
    import recon_checks
    work = pathlib.Path(work)
    work.mkdir(parents=True, exist_ok=True)
    f = work / 'report.json'
    rep = json.loads(f.read_text('utf-8')) if f.is_file() else {'stages': recon_checks.new_stages(),
                                                                 'workflow': {'name': 'x'}}
    for name, status in stages:
        recon_checks.set_stage(rep, name, status, 'synthetic test')
    f.write_text(json.dumps(rep), 'utf-8')


def parses(cmd):
    """True when step 03's own argument parser accepts the command line the workspace built."""
    core._step03()
    import reconstruct
    n = len(core.python('x'))
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            reconstruct.parser().parse_args(cmd[n:])
        return True
    except SystemExit:
        return False


def scenarios(tmp):
    checks = []
    expert, prg, other = fixture(tmp)
    folder = tmp / 'Recovery'
    ws = wsm.Workspace(folder)
    folder = ws.folder                                  # resolved, as the workspace spells it
    st = ws.states()
    checks.append(('a new workspace starts at the download; every later step is locked',
                   st['download'] == 'not started' and all(st[k] == 'locked' for k in wsm.STEPS[1:])
                   and ws.next_step()[0] == 'download'
                   and all((folder / sub).is_dir() for sub in wsm.FOLDERS.values())))
    (tmp / 'busy').mkdir()
    (tmp / 'busy' / 'x.txt').write_text('x')
    try:
        wsm.Workspace(tmp / 'busy')
        refused = False
    except ValueError:
        refused = True
    checks.append(('a folder with other files is not taken over as a workspace', refused))

    before = core.sha256(prg)
    copy = ws.set_download(prg)
    checks.append(('the PRG.DAT is copied into the workspace; the original is only read',
                   copy.parent == folder.resolve() / wsm.FOLDERS['download'] and core.sha256(prg) == before
                   and core.sha256(copy) == before and ws.state('decode') == 'not started'))

    code, lines = run(ws.plan_decode())
    checks.append(('decode runs the real step 02 into the workspace and passes its output on',
                   code == 0 and ws.finish_decode(code, lines) == 'passed'
                   and pathlib.Path(ws.out('decode')['json']).resolve().parent.parent.parent == folder.resolve() / wsm.FOLDERS['decoded']
                   and ws.out('decode')['integrity'] is True))
    checks.append(('without an Expert folder the next step asks for it',
                   ws.state('dependencies') == 'not started' and ws.next_step()[1] == 'Choose your Gira Expert'))

    ws.set(expert=expert, out=tmp / 'Projekte', name='Recovered')
    rows = ws.checklist()
    groups = {r['group'] for r in rows}
    missing = [r for r in rows if r['group'] == 'missing']
    checks.append(('dependency checklist: available, missing and different-version parts, each with where to put it',
                   {'available', 'missing', 'incompatible'} <= groups
                   and all(r['place_in'] for r in missing if r['kind'] == 'Logic module')
                   and ws.state('dependencies') == 'needs_choice' and ws.state('reconstruct') == 'locked'
                   and 'missing' in ws.next_step()[1]))
    checks.append(('the experimental rebuild is not chosen by default', ws.policy() == 'stop'
                   and not ws.consent_valid()))

    real = core.later_versions
    core.later_versions = lambda records, expected, files=None: {'modules': {'9001': '4.4', '9100': '4.5'},
                                                     'later': [{'id': '9100', 'first': '4.5'}],
                                                     'recommended': '4.5', 'or_newer': False}
    try:
        rows_lv = {r['id']: r for r in ws.checklist() if r['kind'] == 'Logic module'}
    finally:
        core.later_versions = real
    checks.append(('a logic module of a later Expert version is marked in the checklist (column "Since Expert")',
                   rows_lv['9100']['since'] == '4.5' and rows_lv['9100']['later']
                   and rows_lv['9001']['since'] == '4.4' and not rows_lv['9001']['later']))
    ws.checklist()
    hsl = folder / wsm.FOLDERS['dependencies'] / 'hsl'
    (hsl / '9300_Custom.hsl').write_bytes(b'5000|"Custom"|0\r\n5001|1|1|0|0\r\n5002|1|0\r\n')
    checks.append(('a file put in the supplied files folder makes the check outdated',
                   ws.state('dependencies') == 'outdated'))
    rows2 = ws.checklist()
    m = {r['id']: r['group'] for r in rows2 if r['kind'] == 'Logic module'}
    checks.append(('after "Check again" the supplied logic module counts as available',
                   m.get('9300') == 'available' and len([r for r in rows2 if r['group'] == 'missing']) < len(missing)))

    text = ws.consent_text()
    ws.give_consent()
    cmd, ctx = ws.plan_reconstruct()
    n = len(core.python('x'))
    args = cmd[n:]
    checks.append(('informed choice: the text names every open part; then the rebuild is used, with the original '
                   'PRG.DAT as reference, and step 03 accepts the command line',
                   'Continue with the experimental rebuild?' in text and ws.state('dependencies') == 'accepted'
                   and args[args.index('--deps-policy') + 1] == 'rebuild'
                   and args[args.index('--reference') + 1] == str(copy) and parses(cmd)
                   and args[args.index('--deps') + 1] == str(folder / wsm.FOLDERS['dependencies'])))
    (hsl / 'extra.hsl').write_bytes(b'5000|"Other"|0\r\n')
    checks.append(('a change after the choice withdraws it: the check and the rebuild must be done again',
                   ws.state('dependencies') == 'outdated' and not ws.consent_valid()
                   and ws.state('reconstruct') == 'locked'))
    ws.checklist()
    (hsl / 'extra.hsl').unlink()
    ws.checklist()
    checks.append(('the choice is asked again for the new list; until then the run stops on missing parts',
                   ws.policy() == 'stop' and ws.state('dependencies') == 'needs_choice'
                   and ws.data['consent'] is None))
    ws.give_consent()

    cmd, ctx = ws.plan_reconstruct()
    checks.append(('a stopped rebuild is not counted as done',
                   ws.finish_reconstruct(None, ['Stopped by you.'], ctx) == 'stopped'
                   and ws.state('reconstruct') == 'stopped' and ws.state('audit') == 'locked'
                   and ws.next_step()[0] == 'reconstruct'))
    first = ctx['work']
    cmd, ctx = ws.plan_reconstruct()
    checks.append(('every run gets its own, new work folder', ctx['work'] != first
                   and pathlib.Path(ctx['work']).is_dir() and not any(pathlib.Path(ctx['work']).iterdir())))
    status = ws.finish_reconstruct(5, ['CANCELLED: cancelled at the dependency step (policy stop)'], ctx)
    checks.append(('a run that stops on a missing part shows the checklist again, with an explanation',
                   status == 'cancelled' and ws.state('reconstruct') == 'cancelled'
                   and 'supplied files' in ws.data['steps']['reconstruct']['message']))

    cmd, ctx = ws.plan_reconstruct()
    fake_stages(ctx['work'], [('generated', 'passed')])
    (tmp / 'Projekte').mkdir(exist_ok=True)
    checks.append(('generated: the next step is Expert, with the project, the Check and where to save the HST',
                   ws.finish_reconstruct(4, ['Next steps'], ctx) == 'waiting'
                   and ws.next_step()[0] == 'audit' and 'Check (Prüfen)' in ws.next_step()[2]
                   and str(folder / wsm.FOLDERS['exports']) in ws.next_step()[2]))
    lv = {k: s for k, _, s, _ in ws.levels()}
    checks.append(('five separate levels: integrity and rebuild passed, Expert, audit and the test not yet',
                   lv == {'integrity': 'passed', 'reconstruction': 'passed', 'compilation': 'not yet',
                          'equivalence': 'not yet', 'physical': 'not yet'} and not ws.ready_for_transfer()))
    (tmp / 'Projekte' / 'Recovered.hs3').write_bytes(b'')
    checks.append(('an existing project is never overwritten: the next run uses a new name',
                   ws.project_name() == 'Recovered-2'))
    ws.set(name='prg 4.' + 'x' * 50)
    first = ws.project_name()
    (tmp / 'Projekte' / (first + '.hs3')).write_bytes(b'')
    second = ws.project_name()
    checks.append(('a typed name with a space or dot is cleaned, and name-2 stays within 40 characters',
                   first == 'prg_4_' + 'x' * 34 and second.endswith('-2') and len(second) == 40))
    ws.set(name='Recovered')
    (tmp / 'Projekte' / 'Recovered-2 HS4').mkdir()                 # a converted project of that name
    _, ctx2 = ws.plan_reconstruct()
    checks.append(('the project gets its own folder "<name> HS3" in the chosen folder; a "<name> HS4" folder counts '
                   'as taken too',
                   ctx2['name'] == 'Recovered-3' and ctx2['out'] == str(tmp / 'Projekte' / 'Recovered-3 HS3')
                   and ctx2['ext'] == '.hs3'))

    saved = tmp / 'saved.hst'
    saved.write_bytes(b'PK synthetic')
    try:
        ws.plan_audit(saved, checked=False)
        unchecked = False
    except ValueError as exc:
        unchecked = 'No errors found' in str(exc)
    checks.append(('a project Expert\'s Check did not accept is not audited', unchecked
                   and ws.state('audit') == 'not started'))
    cmd = ws.plan_audit(saved, checked=True)
    hst = pathlib.Path(ws.out('audit')['hst'])
    checks.append(('the saved HST is copied into the exports folder and audited there',
                   hst.parent == folder.resolve() / wsm.FOLDERS['exports'] and str(hst) in cmd and '--checked' in cmd))
    checks.append(('a stopped audit is not counted as passed',
                   ws.finish_audit(None, []) == 'stopped' and not ws.ready_for_transfer()))
    cmd = ws.plan_audit(saved, checked=True)
    hst = pathlib.Path(ws.out('audit')['hst'])
    fake_stages(ws.out('reconstruct')['work'], [('expert_checked', 'passed'), ('compiled', 'passed'),
                                                ('structurally_audited', 'needs_review')])
    checks.append(('differences: never shown as ready for transfer',
                   ws.finish_audit(2, ['Differences found']) == 'needs_review' and not ws.ready_for_transfer()
                   and not ws.audited_hst(hst) and 'do not transfer' in ws.next_step()[1]))
    cmd = ws.plan_audit(saved, checked=True)
    hst = pathlib.Path(ws.out('audit')['hst'])
    fake_stages(ws.out('reconstruct')['work'], [('expert_checked', 'passed'), ('compiled', 'passed'),
                                                ('structurally_audited', 'passed')])
    checks.append(('a passed audit: ready for transfer with Gira\'s software, for exactly this HST',
                   ws.finish_audit(0, []) == 'passed' and ws.ready_for_transfer() and ws.audited_hst(hst)
                   and not ws.audited_hst(saved.with_name('none.hst')) and ws.next_step()[0] == 'physical'
                   and "Gira's own software" in ws.next_step()[2]
                   and any(p.name.endswith('report.json') for p in (folder / wsm.FOLDERS['reports']).iterdir())))

    again = wsm.Workspace(folder)
    checks.append(('closing and opening the workspace resumes where it was; nothing is repeated',
                   again.states() == ws.states() and again.ready_for_transfer() and again.next_step()[0] == 'physical'))

    try:
        again.plan_physical('ok')
        short = False
    except ValueError:
        short = True
    code, lines = run(again.plan_physical('Lights, blinds and scenes switched; visualisation checked'))
    checks.append(('the owner records the test on the installation (only the owner can)',
                   short and code == 0 and again.finish_physical(code, lines) == 'passed'
                   and again.next_step()[0] is None
                   and all(s == 'passed' for _, _, s, _ in again.levels())))

    hst.write_bytes(b'PK changed')
    checks.append(('an HST changed after the audit is no longer the audited project',
                   not again.audited_hst(hst) and again.state('audit') == 'outdated'
                   and again.state('physical') == 'locked' and not again.ready_for_transfer()))
    hst.write_bytes(b'PK synthetic')

    again.set(expert=tmp / 'none')
    checks.append(('another Expert folder makes the check and everything after it outdated or locked',
                   again.state('dependencies') == 'outdated' and again.state('reconstruct') == 'locked'
                   and not again.ready_for_transfer()))
    again.set(expert=expert)
    again.set_download(other)
    st = again.states()
    checks.append(('another PRG.DAT: decoding has to run again and every later step is locked',
                   st['decode'] == 'outdated' and all(st[k] == 'locked' for k in wsm.STEPS[2:])
                   and again.next_step()[0] == 'decode' and not again.ready_for_transfer()))
    code, lines = run(again.plan_decode())
    again.finish_decode(code, lines)
    checks.append(('after decoding the new program, the dependency check is outdated, not silently reused',
                   again.state('decode') == 'passed' and again.state('dependencies') == 'outdated'))
    again.set_download(prg)
    code, lines = run(again.plan_decode())
    again.finish_decode(code, lines)
    checks.append(('a failed decode is shown as failed and blocks the steps after it',
                   again.finish_decode(1, ['ERROR: block is not valid gzip: x']) == 'failed'
                   and again.state('dependencies') == 'locked'
                   and 'not a PRG.DAT' in again.data['steps']['decode']['message']))
    shutil.rmtree(str(tmp / 'busy'))
    return checks


if __name__ == '__main__':
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        result = scenarios(pathlib.Path(t))
    bad = [n for n, ok in result if not ok]
    for n, ok in result:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(result), len(bad)))
    sys.exit(1 if bad else 0)
