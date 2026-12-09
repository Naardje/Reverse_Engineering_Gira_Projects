#!/usr/bin/env python3
"""Run every offline test of tools 01 to 06, plus a smoke test of logic_isomorphism_check.py.

Usage: python tests/run_all.py

Synthetic fixtures only: no network connection, no HomeServer, no installation data. Each tool runs
in its own interpreter (isolated mode), exactly as its --self-test option does for end users.
Exit status 0 when everything passes.
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUITES = [
    ('01 extraction', os.path.join(ROOT, '01-extraction', 'hs_transfer_readonly.py')),
    ('02 decoding', os.path.join(ROOT, '02-decoding', 'prg_decode.py')),
    ('03 reconstruction (HST container)', os.path.join(ROOT, '03-reconstruction', 'prg_to_hst.py')),
    ('03 reconstruction (logic modules)', os.path.join(ROOT, '03-reconstruction', 'logic_library.py')),
    ('03 reconstruction (generator)', os.path.join(ROOT, '03-reconstruction', 'prg_to_hs3.py')),
    ('03 reconstruction (project model)', os.path.join(ROOT, '03-reconstruction', 'project_model.py')),
    ('03 reconstruction (mapping profiles)', os.path.join(ROOT, '03-reconstruction', 'mapping_profiles.py')),
    ('03 reconstruction (workflow, offline)', os.path.join(ROOT, '03-reconstruction', 'reconstruct.py')),
    ('03 reconstruction (dependencies)', os.path.join(ROOT, '03-reconstruction', 'dependencies.py')),
    ('03 reconstruction (Expert installer unpacked)', os.path.join(ROOT, '03-reconstruction', 'expert_unpack.py')),
    ('03 reconstruction (template from the Expert folder)', os.path.join(ROOT, '03-reconstruction', 'vendor_sample.py')),
    ('03 reconstruction (experiments, offline)', os.path.join(ROOT, '03-reconstruction', 'experiments.py')),
    ('03 reconstruction (benchmark harness, offline)', os.path.join(ROOT, '03-reconstruction', 'benchmark.py')),
    ('03 reconstruction (QuadClient semantics)', os.path.join(ROOT, '03-reconstruction', 'quad_semantics.py')),
    ('03 reconstruction (dependency catalogue)', os.path.join(ROOT, '03-reconstruction', 'catalogue',
                                                              'catalogue_lookup.py')),
    ('03 reconstruction (dependency checklist and classification)',
     os.path.join(ROOT, '03-reconstruction', 'catalogue', 'test_dependencies.py')),
    ('03 reconstruction (checks and stages)', os.path.join(ROOT, '03-reconstruction', 'recon_checks.py')),
    ('03 reconstruction (compile environment, offline)', os.path.join(ROOT, '03-reconstruction', 'expert_env.py')),
    ('04 validation', os.path.join(ROOT, '04-validation', 'hst_audit.py')),
    ('05 transfer (HST upload, simulated HomeServer)', os.path.join(ROOT, '05-transfer', 'hs_transfer_upload.py')),
    ('06 conversion (HS3 to HS4)', os.path.join(ROOT, '06-conversion', 'hs3_to_hs4.py')),
    ('06 conversion (project update check)', os.path.join(ROOT, '06-conversion', 'project_update.py')),
    ('06 conversion (logic carried over)', os.path.join(ROOT, '06-conversion', 'logic_update.py')),
    ('06 conversion (QuadClient functions carried over)', os.path.join(ROOT, '06-conversion', 'quad_update.py')),
    ('06 conversion (QuadClient users and format before 4.12)', os.path.join(ROOT, '06-conversion', 'quad_format.py')),
    ('GUI (commands and exit codes, no window)', os.path.join(ROOT, 'gui', 'recovery_gui.py')),
    ('GUI (guided recovery workspace)', os.path.join(ROOT, 'gui', 'workspace.py')),
    ('GUI (window workflow; skipped without a screen)', os.path.join(ROOT, 'gui', 'gui_tests.py')),
]


def run(label, args, expected=0):
    proc = subprocess.run([sys.executable, '-I', '-B'] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True, encoding='utf-8', errors='replace')
    ok = proc.returncode == expected
    print('%s %s (exit %d, expected %d)' % ('PASS' if ok else 'FAIL', label, proc.returncode, expected))
    if not ok:                                          # shown in the console's own encoding, whatever it is
        enc = sys.stdout.encoding or 'utf-8'
        print(proc.stdout.encode(enc, 'replace').decode(enc, 'replace'))
    else:
        summary = [line for line in proc.stdout.splitlines() if line.startswith('Ran ')]
        if summary:
            print('     ' + summary[-1])
    return ok


def logic_smoke(tmp):
    sys.path.insert(0, os.path.join(ROOT, '02-decoding'))
    import prg_decode   # noqa: E402  (fixture records only)
    same = os.path.join(tmp, 'a.txt')
    changed = os.path.join(tmp, 'b.txt')
    with open(same, 'w', encoding='latin1', newline='\n') as fh:
        fh.write('\n'.join(prg_decode.SAMPLE_RECORDS) + '\n')
    with open(changed, 'w', encoding='latin1', newline='\n') as fh:
        fh.write('\n'.join(r.replace('6005|1|1|1|1|2|0', '6005|1|1|1|1|2|1') for r in prg_decode.SAMPLE_RECORDS) + '\n')
    check = os.path.join(ROOT, '04-validation', 'logic_isomorphism_check.py')
    return [run('logic_isomorphism_check (same circuit)', [check, same, same], 0),
            run('logic_isomorphism_check (changed flag)', [check, same, changed], 2)]


def launcher_syntax():
    """Every .bat launcher uses cmd syntax: a Unix redirect such as '>/dev/null' fails in cmd, so the command
    before it is reported as missing (the full launcher check, tests/check_launchers.py, runs on Windows only)."""
    bad = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if not d.startswith('.')]
        for name in filenames:
            if name.lower().endswith('.bat'):
                path = os.path.join(dirpath, name)
                with open(path, encoding='latin-1') as f:
                    for n, line in enumerate(f, 1):
                        if '/dev/null' in line:
                            bad.append('%s:%d' % (os.path.relpath(path, ROOT), n))
    print('%s .bat launchers use cmd redirects%s' % ('ok  ' if not bad else 'FAIL', (': ' + ', '.join(bad)) if bad else ''))
    return not bad


def main():
    print('Python %s on %s' % (sys.version.split()[0], sys.platform))
    results = [run(label + ' --self-test', [path, '--self-test']) for label, path in SUITES]
    with tempfile.TemporaryDirectory() as tmp:
        results += logic_smoke(tmp)
    results.append(launcher_syntax())
    print('%d/%d passed' % (sum(results), len(results)))
    return 0 if all(results) else 1


if __name__ == '__main__':
    sys.exit(main())
