#!/usr/bin/env python3
"""Run the Windows .bat launchers the way a user can start them, without any input.

Windows only (skips elsewhere). Synthetic input only; nothing contacts a HomeServer:
HS-Transfer-ReadOnly.bat and HS-Transfer-Upload.bat get end-of-input at their first question and stop.

Both launchers are started by a relative path from the repository root, with a relative input
path, so that a launcher which resolves its own folder or the input after "cd /d" fails here.
Gira-Recovery.bat runs the tests of the recovery window with --self-test (no window is opened, nothing is sent).
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent


def run(args, cwd):
    proc = subprocess.run(['cmd', '/d', '/c'] + args, cwd=str(cwd), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
    return proc.returncode, proc.stdout.decode('utf-8', 'replace')


def self_test_passed(log):
    lines = [l.strip() for l in log.splitlines()]
    return any(l.startswith('Ran ') for l in lines) and 'OK' in lines


def main():
    if os.name != 'nt':
        print('launcher check skipped: not Windows')
        return 0
    fail = []
    before = set(p.name for p in (ROOT / '01-extraction').iterdir())

    # PRG-Decode.bat: relative launcher path, relative input in a folder with a space.
    with tempfile.TemporaryDirectory(dir=str(ROOT)) as tmp:
        folder = pathlib.Path(tmp) / 'input folder'
        folder.mkdir()
        (folder / 'not a prg.dat').write_bytes(b'synthetic, not a PRG.DAT' * 4)
        rel = os.path.relpath(str(folder / 'not a prg.dat'), str(ROOT))
        rc, log = run(['call', r'02-decoding\PRG-Decode.bat', rel], ROOT)
        print('PRG-Decode.bat exit %d' % rc)
        if not self_test_passed(log):
            fail.append('PRG-Decode.bat: self-test did not run or did not pass')
        if rc != 1:
            fail.append('PRG-Decode.bat: exit %d, expected 1 for a file that is not a PRG.DAT' % rc)
        if 'ERROR:' not in log:
            fail.append('PRG-Decode.bat: the decoder did not report the invalid input')
        if 'No such file' in log or 'not found' in log.lower():
            fail.append('PRG-Decode.bat: launcher or input path not resolved')
        if sorted(p.name for p in folder.iterdir()) != ['not a prg.dat']:
            fail.append('PRG-Decode.bat: wrote output for invalid input')
        if fail:
            print(log)

    # HS-Transfer-ReadOnly.bat: relative launcher path, no input at all.
    n = len(fail)
    rc, log = run(['call', r'01-extraction\HS-Transfer-ReadOnly.bat'], ROOT)
    print('HS-Transfer-ReadOnly.bat exit %d' % rc)
    if not self_test_passed(log):
        fail.append('HS-Transfer-ReadOnly.bat: self-test did not run or did not pass')
    if rc != 1:
        fail.append('HS-Transfer-ReadOnly.bat: exit %d, expected 1 without input' % rc)
    if 'Stopped' not in log:
        fail.append('HS-Transfer-ReadOnly.bat: did not stop at the first question')
    created = set(p.name for p in (ROOT / '01-extraction').iterdir()) - before
    if created:
        fail.append('HS-Transfer-ReadOnly.bat: created %s' % sorted(created))
    if len(fail) > n:
        print(log)

    # HS-Transfer-Upload.bat: relative launcher path, no input at all; stops at the file question.
    n = len(fail)
    before5 = set(p.name for p in (ROOT / '05-transfer').iterdir())
    rc, log = run(['call', r'05-transfer\HS-Transfer-Upload.bat'], ROOT)
    print('HS-Transfer-Upload.bat exit %d' % rc)
    if not self_test_passed(log):
        fail.append('HS-Transfer-Upload.bat: self-test did not run or did not pass')
    if rc != 1:
        fail.append('HS-Transfer-Upload.bat: exit %d, expected 1 without input' % rc)
    if 'Stopped' not in log:
        fail.append('HS-Transfer-Upload.bat: did not stop at the first question')
    created = set(p.name for p in (ROOT / '05-transfer').iterdir()) - before5
    if created:
        fail.append('HS-Transfer-Upload.bat: created %s' % sorted(created))
    if len(fail) > n:
        print(log)

    # Gira-Recovery.bat: relative launcher path; --self-test runs the window's offline tests without a window.
    n = len(fail)
    rc, log = run(['call', 'Gira-Recovery.bat', '--self-test'], ROOT)
    print('Gira-Recovery.bat --self-test exit %d' % rc)
    if rc != 0 or not self_test_passed(log):
        fail.append('Gira-Recovery.bat: self-test did not run or did not pass (exit %d)' % rc)
    if len(fail) > n:
        print(log)

    for f in fail:
        print('FAIL:', f)
    print('launcher check: %s' % ('FAILED' if fail else 'OK'))
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())
