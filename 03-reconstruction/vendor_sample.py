#!/usr/bin/env python3
"""The template project for step 03, taken from the Expert installation itself.

Every Expert installation ships Gira's sample project as a ZIP (`.hspt`) in `<Expert program folder>/hsv/<language>/`.
It holds the project file (`.hs3` for Expert 4.4, `.hs4` for Expert 4.13) and its folder. That is what Expert copies
when you make a new project from the sample template. So the user no longer has to make a template project.

Measured with Expert 4.4 and its German sample (the English one has the same layout): a project generated on the
unpacked sample passes Expert's check with 0 errors. Compiled, it gives the same HST as a project generated on a
template Expert made from that sample (only the export time differs). Expert asks once to convert the older sample format when it opens the project. Expert 4.13's sample was
not checked this way yet.

Nothing is downloaded and nothing from the installation is copied into this repository: the sample is unpacked in
the work folder on your own machine.

  python3 vendor_sample.py --self-test
  python3 vendor_sample.py EXPERT_FOLDER            shows which sample would be used
"""
import hashlib
import json
import pathlib
import re
import sys
import zipfile

# The sample with the QuadClient visualisation: "-av-" (AjaxVisu) in Expert 4.4, "Musterprojekt_QC" in Expert 4.13.
PREFERRED = (re.compile(r'^muster-\d{8}-av-', re.I), re.compile(r'^musterprojekt_qc_', re.I))
OTHER = re.compile(r'^muster-\d{8}-', re.I)
MAX_MEMBERS = 50000
MAX_BYTES = 2 * 1024 ** 3
MARKER = 'sample.json'


class SampleError(Exception):
    pass


def candidates(expert_root, lang='en'):
    """The sample projects of an installation, best first: QuadClient sample before the others, then your language,
    English, German and the rest."""
    hsv = pathlib.Path(expert_root) / 'hsv'
    if not hsv.is_dir():
        return []
    order = [lang.lower(), 'en', 'de']
    found = []
    for f in hsv.glob('*/*.hspt'):
        rank = next((i for i, p in enumerate(PREFERRED) if p.search(f.name)), None)
        if rank is None:
            if not OTHER.search(f.name):
                continue                       # scene examples (Sonos ...), language menus, gateway samples
            rank = len(PREFERRED)
        language = f.parent.name.lower()
        found.append(((rank, order.index(language) if language in order else len(order), f.name.lower()), f))
    return [f for _, f in sorted(found)]


def find(expert_root, lang='en'):
    """The sample project to use, or None."""
    c = candidates(expert_root, lang) if expert_root else []
    return c[0] if c else None


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _check_members(z):
    names = z.namelist()
    if len(names) > MAX_MEMBERS:
        raise SampleError('the sample has too many files (%d)' % len(names))
    total = 0
    for info in z.infolist():
        n = info.filename.replace('\\', '/')
        parts = n.split('/')
        if n.startswith('/') or re.match(r'^[A-Za-z]:', n) or '..' in parts:
            raise SampleError('the sample contains an unsafe path: %r' % info.filename)
        total += info.file_size
    if total > MAX_BYTES:
        raise SampleError('the sample is too large when unpacked (%d bytes)' % total)
    top = [n for n in names if '/' not in n.strip('/') and re.search(r'\.hs[34]$', n, re.I)]
    if len(top) != 1:
        raise SampleError('the sample does not hold exactly one project file (.hs3 or .hs4) at its top: %s' % top)
    return top[0]


def unpack(hspt, work):
    """Unpack the sample into WORK/template/<first 12 hex digits of its SHA-256>/ (reused when already there) and
    return (project file, summary)."""
    hspt = pathlib.Path(hspt)
    digest = sha256(hspt)
    dest = pathlib.Path(work) / 'template' / digest[:12]
    marker = dest / MARKER
    if marker.is_file():
        info = json.loads(marker.read_text('utf-8'))
        project = dest / info['project']
        if info.get('sha256') == digest and project.is_file():
            return project, info
    with zipfile.ZipFile(str(hspt)) as z:
        top = _check_members(z)
        if dest.exists() and any(dest.iterdir()):
            raise SampleError('%s exists but is not a complete unpacked sample; remove it and run again' % dest)
        dest.mkdir(parents=True, exist_ok=True)
        z.extractall(str(dest))
    project = dest / top
    (dest / project.stem).mkdir(exist_ok=True)         # the project folder Expert expects next to the project file
    with open(str(project), 'rb') as fh:
        head = fh.read(4096).decode('latin-1', 'replace')
    version = re.search(r'#\s*VERSION:\s*(\S+)', head) or re.search(r'^99999\|1\|[^|]*\|[^|]*\|([^|]*)\|', head, re.M)
    info = {'sample': hspt.name, 'language': hspt.parent.name, 'sha256': digest, 'project': top,
            'format_version': version.group(1) if version else None,
            'checked_in_expert': ['4.4'], 'note': 'unpacked from the Expert installation on this machine'}
    marker.write_text(json.dumps(info, indent=1), 'utf-8')
    return project, info


# --------------------------------------------------------------------------- tests (synthetic files only)
def run_self_test():
    import tempfile
    import unittest

    def make(path, members):
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(str(path), 'w') as z:
            for name, data in members.items():
                z.writestr(name, data)

    class T(unittest.TestCase):
        def setUp(self):
            self.tmp = tempfile.TemporaryDirectory()
            self.root = pathlib.Path(self.tmp.name)

        def tearDown(self):
            self.tmp.cleanup()

        def expert(self, files):
            e = self.root / 'Expert'
            for rel in files:
                make(e / 'hsv' / rel, {pathlib.Path(rel).stem + '.hs3': '# VERSION:  2.8\n', 'x/proj.id': '1'})
            return e

        def test_choice(self):
            e = self.expert(['de/muster-20081222-rv-de.hspt', 'de/muster-20110715-av-de.hspt',
                             'en/muster-20110715-av-en.hspt', 'en/IfThen_Scenes_Sonos.hspt', 'de/muster_sprachmenue.hspt'])
            self.assertEqual(find(e).name, 'muster-20110715-av-en.hspt')
            self.assertEqual(find(e, 'de').name, 'muster-20110715-av-de.hspt')
            self.assertNotIn('IfThen_Scenes_Sonos.hspt', [f.name for f in candidates(e)])
            e13 = self.root / 'E13'
            make(e13 / 'hsv/de/Musterprojekt_QC_4120_DE.hspt', {'Musterprojekt_QC_4120_DE.hs4': '99999|1|a|b|4.12|'})
            make(e13 / 'hsv/en/IfThen_Scenes_Sonos.hspt', {'IfThen_Scenes_Sonos.hs4': ''})
            self.assertEqual(find(e13).name, 'Musterprojekt_QC_4120_DE.hspt')
            self.assertIsNone(find(self.root / 'nothing'))
            self.assertIsNone(find(None))

        def test_unpack_and_reuse(self):
            e = self.expert(['en/muster-20110715-av-en.hspt'])
            project, info = unpack(find(e), self.root / 'work')
            self.assertEqual(project.name, 'muster-20110715-av-en.hs3')
            self.assertTrue((project.parent / 'x' / 'proj.id').is_file())
            self.assertEqual(info['format_version'], '2.8')
            again, _ = unpack(find(e), self.root / 'work')
            self.assertEqual(again, project)

        def test_unsafe_or_wrong_archives(self):
            for i, members in enumerate(({'../evil.hs3': ''}, {'/abs.hs3': ''}, {'C:/x.hs3': ''},
                                         {'a.hs3': '', 'b.hs3': ''}, {'folder/a.hs3': ''})):
                bad = self.root / ('bad%d.hspt' % i)
                make(bad, members)
                with self.assertRaises(SampleError):
                    unpack(bad, self.root / ('w%d' % i))
                self.assertFalse((self.root / ('w%d' % i) / 'template').exists() and
                                 any((self.root / ('w%d' % i) / 'template').rglob('*.hs3')))

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(T)
    return 0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        sys.exit(run_self_test())
    if len(sys.argv) == 2:
        c = candidates(sys.argv[1])
        print('\n'.join(str(f) for f in c) if c else 'no sample project found under %s' % pathlib.Path(sys.argv[1], 'hsv'))
        sys.exit(0 if c else 1)
    print(__doc__)
    sys.exit(2)
