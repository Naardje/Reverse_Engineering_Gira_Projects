#!/usr/bin/env python3
"""Guided recovery: one workspace folder per recovery, with the original download, the decoded program, the files
you supply, the reconstruction's work folder, your Expert exports and the reports, and a workspace.json that
remembers which steps are done.

It runs no recovery logic of its own: every step is one of the toolkit's own command lines (gui_core.py builds
them). It only decides which step comes next, passes each step's output to the next one, and remembers fingerprints
of every step's inputs. When an input changes (another PRG.DAT, another Expert, a file added to the supplied files
folder, another HST), that step and every step after it count as outdated and are run again; a step whose inputs
did not change is never repeated.

  python3 workspace.py --self-test
"""
import datetime
import json
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import gui_core as core  # noqa: E402

SCHEMA = 'gira-recovery-workspace'
FILE = 'workspace.json'
FOLDERS = {'download': '1-download', 'decoded': '2-decoded', 'dependencies': '3-supplied-files',
           'work': '4-work', 'exports': '5-expert-exports', 'reports': '6-reports'}
STEPS = ('download', 'decode', 'dependencies', 'reconstruct', 'audit', 'physical')
TITLES = {'download': 'Program download (PRG.DAT)', 'decode': 'Decode the program',
          'dependencies': 'What the project needs', 'reconstruct': 'Rebuild the project',
          'audit': 'Check in Expert, save, audit', 'physical': 'Test on the HomeServer'}
# the states in which a step counts as done for the steps after it
DONE = {'download': ('passed',), 'decode': ('passed',), 'dependencies': ('passed', 'accepted'),
        'reconstruct': ('waiting',), 'audit': ('passed',), 'physical': ('passed',)}
# dependency states of step 03 (dependencies.py), grouped for the checklist
GROUPS = {'available': 'available', 'supplied': 'available', 'generated': 'available', 'missing': 'missing',
          'differs': 'incompatible', 'supplied_differs': 'incompatible', 'unknown': 'uncertain'}
GROUP_TEXT = {'available': 'Available', 'missing': 'Missing', 'incompatible': 'Different version',
              'uncertain': 'Not checked'}
KINDS = {'logic_module': 'Logic module', 'visualisation_design': 'Design', 'quadclient_design': 'QuadClient design',
         'quadclient_template': 'QuadClient template', 'quadclient_plugin': 'QuadClient plug-in',
         'quadclient_symbol': 'QuadClient symbol', 'quadclient_symbol_package': 'QuadClient symbol package'}

# The five things a recovery can show, kept apart on purpose: passing one says nothing about the next.
LEVELS = (
    ('integrity', 'Download intact',
     'The PRG.DAT passed its own checksums when it was decoded. It says the file is complete, not that a project '
     'can be rebuilt from it.'),
    ('reconstruction', 'Project rebuilt',
     'The toolkit wrote an editable project. Nothing about it has been checked by Gira\'s software yet.'),
    ('compilation', 'Accepted by Gira Expert',
     'Expert\'s own Check reported no errors and Expert saved the project as an HST. This shows Expert accepts the '
     'project, not that it does the same as the original.'),
    ('equivalence', 'Same structure as the original',
     'The HST saved by Expert was compared with the original PRG.DAT record by record and no unexplained '
     'differences were found. This is a comparison of files, not a test of the installation.'),
    ('physical', 'Tested on the HomeServer',
     'You transferred the project with Gira\'s software and tested the installation yourself. Only you can confirm '
     'this; no tool does.'),
)

EXPERIMENTAL_REBUILD = (
    'Experimental rebuild of missing parts\n\n'
    'The project needs {n} part(s) that are neither in your Expert installation nor in your supplied files folder:\n'
    '{items}\n\n'
    'With the experimental rebuild, the toolkit:\n'
    '  - rebuilds missing logic modules from the copy compiled into the PRG.DAT, where that copy is complete. '
    'Such a module is not the original file: its name, help text and editable code may be missing, and Expert may '
    'treat it as a different version;\n'
    '  - uses parts found in another version as they are;\n'
    '  - leaves out what cannot be rebuilt. The functions that use it will then not work.\n\n'
    'Every such part is listed in the report, and the audit will show the differences. The safer way is to get the '
    'original files (from the installer, the manufacturer of the logic module, or a backup) and put them in the '
    'supplied files folder.\n\n'
    'Continue with the experimental rebuild?')


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def digest(*parts):
    import hashlib
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:20]


class Workspace:
    """A recovery folder and its workspace.json. Opening an existing folder resumes where it was left."""

    def __init__(self, folder):
        self.folder = pathlib.Path(folder).resolve()       # one spelling of the path (8.3 names on Windows)
        self.path = self.folder / FILE
        self._sha = {}
        if self.path.is_file():
            data = json.loads(self.path.read_text('utf-8'))
            if data.get('schema') != SCHEMA:
                raise ValueError('%s is not a recovery workspace' % self.path)
            self.data = data
        else:
            if self.folder.is_dir() and any(self.folder.iterdir()):
                raise ValueError('%s is not empty and is not a recovery workspace: choose an empty folder or a new '
                                 'name' % self.folder)
            self.data = {'schema': SCHEMA, 'version': 1, 'created': now(),
                         'settings': {'expert': '', 'name': 'Recovered', 'out': ''}, 'steps': {}, 'consent': None}
            self.save()

    @staticmethod
    def is_workspace(folder):
        return (pathlib.Path(folder) / FILE).is_file()

    # ---- storage
    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        for sub in FOLDERS.values():
            (self.folder / sub).mkdir(exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), 'utf-8')
        tmp.replace(self.path)

    def dir(self, key):
        p = self.folder / FOLDERS[key]
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def settings(self):
        return self.data['settings']

    def set(self, **values):
        """Change settings (expert, name, out); steps that depend on them become outdated by themselves."""
        self.settings.update({k: str(v) if v is not None else '' for k, v in values.items()})
        self.save()

    def record(self, step, status, out=None, message=''):
        self.data['steps'][step] = {'status': status, 'fp': self.fingerprint(step), 'out': out or {},
                                    'message': message, 'at': now()}
        self.save()

    def out(self, step):
        return self.data['steps'].get(step, {}).get('out', {})

    # ---- fingerprints: what each step's result depends on
    def sha(self, path):
        p = pathlib.Path(path)
        try:
            st = p.stat()
        except OSError:
            return None
        key = (str(p), st.st_size, st.st_mtime_ns)
        if key not in self._sha:
            self._sha[key] = core.sha256(p)
        return self._sha[key]

    def supplied_state(self):
        """Names, sizes and dates of the files in the supplied files folder (a change makes the check outdated)."""
        root = self.dir('dependencies')
        return digest(sorted((f.relative_to(root).as_posix(), f.stat().st_size, f.stat().st_mtime_ns)
                             for f in root.rglob('*') if f.is_file() and f.name != 'README.txt'))

    def fingerprint(self, step):
        s = self.settings
        if step == 'download':
            prg = self.out('download').get('prg') if 'download' in self.data['steps'] else None
            return prg and self.sha(prg) and digest(self.sha(prg))
        if step == 'decode':
            return digest(self.out('download').get('sha'))
        if step == 'dependencies':
            j = self.out('decode').get('json')
            if not j or not s['expert']:
                return None
            src = j if j.lower().endswith('.hst') else pathlib.Path(j).parent / 'records.txt'
            return digest(self.sha(src), s['expert'],
                          core.expert_version(s['expert']), self.supplied_state())
        if step == 'reconstruct':
            return digest(self.data['steps'].get('dependencies', {}).get('fp'), self.policy(), s['name'], s['out'])
        if step == 'audit':
            hst = self.out('audit').get('hst')
            return digest(self.data['steps'].get('reconstruct', {}).get('fp'), hst and self.sha(hst))
        if step == 'physical':
            return digest(self.data['steps'].get('audit', {}).get('fp'))
        raise KeyError(step)

    # ---- states
    def states(self):
        """{step: state}: not started, locked (an earlier step is not done), outdated (an input changed since it
        ran), or the step's own result (passed, waiting, needs_choice, accepted, cancelled, stopped, failed,
        needs_review, research)."""
        result, blocked = {}, False
        for step in STEPS:
            rec = self.data['steps'].get(step)
            if blocked:
                result[step] = 'locked'
                continue
            if rec is None:
                state = 'not started'
            elif rec['fp'] != self.fingerprint(step) or rec['fp'] is None:
                state = 'outdated'
            else:
                state = rec['status']
                if step == 'dependencies' and state == 'needs_choice' and self.consent_valid():
                    state = 'accepted'
            result[step] = state
            blocked = state not in DONE[step]
        return result

    def state(self, step):
        return self.states()[step]

    # ---- step 1: the download
    def set_download(self, prg):
        """Use a PRG.DAT (or HST): copied into the workspace unless it is already there; the original is only read.
        VERSION.DAT next to it (saved by step 01) is copied too."""
        src = pathlib.Path(prg)
        if not src.is_file():
            raise ValueError('file not found: %s' % src)
        target = src
        if self.dir('download') not in src.resolve().parents:
            target = core.new_path(self.dir('download') / src.name.lower())
            shutil.copyfile(str(src), str(target))
            for name in ('version.dat', 'VERSION.DAT'):
                v = src.parent / name
                if v.is_file() and not (target.parent / 'version.dat').exists():
                    shutil.copyfile(str(v), str(target.parent / 'version.dat'))
        self.data['steps']['download'] = {'status': 'passed', 'fp': None, 'out': {'prg': str(target),
                                          'sha': self.sha(target), 'original': str(src)}, 'message': '', 'at': now()}
        self.data['steps']['download']['fp'] = self.fingerprint('download')
        self.save()
        return target

    def extract_folder(self):
        """Where step 01 saves a download for this workspace."""
        return self.dir('download')

    # ---- step 2: decode
    def fresh(self, key):
        """A new, empty run-N folder in one of the workspace folders: earlier runs are kept, never overwritten."""
        n = len(list(self.dir(key).glob('run-*'))) + 1
        while (self.dir(key) / ('run-%d' % n)).exists():
            n += 1
        p = self.dir(key) / ('run-%d' % n)
        p.mkdir()
        return p

    @staticmethod
    def versions_of(path):
        """The Expert version the program was made with, the best one for its logic modules and QuadClient
        templates, and what that one lacks per other Expert version (read once, when it is decoded); empty when
        unknown."""
        try:
            info = core.project_info(path)
        except Exception:                               # the Expert version is then not suggested
            return {}
        return {k: info.get(k) for k in ('expert', 'recommended', 'recommended_or_newer', 'later_modules',
                                         'covered', 'total', 'additional')}

    def is_hst(self):
        """An HST saved by Expert is read by step 03 directly; it needs no decoding by step 02."""
        prg = self.out('download').get('prg') or ''
        return prg.lower().endswith('.hst')

    def plan_decode(self):
        """Step 02's command line, or None for an HST (then use_hst())."""
        if self.is_hst():
            return None
        return core.decode_command(self.out('download')['prg'], self.fresh('decoded'))

    def use_hst(self):
        """An HST as input: step 03 reads it as it is; its own checks say whether it is intact."""
        hst = self.out('download')['prg']
        try:
            core._step03()
            import prg_to_hs3
            integrity = prg_to_hs3.load_source(hst)[2].get('integrity_ok')
        except Exception as exc:
            self.record('decode', 'failed', message='This file is not an HST the toolkit can read: %s' % exc)
            return 'failed'
        self.record('decode', 'passed', dict({'json': hst, 'integrity': integrity}, **self.versions_of(hst)))
        return 'passed'

    def finish_decode(self, code, lines):
        if code is None:
            return 'stopped'
        j = core.decoded_json(lines) if code == 0 else None
        if not j or not pathlib.Path(j).is_file():
            self.record('decode', 'failed', message='\n'.join(core.explain(lines)))
            return 'failed'
        integrity = None
        try:
            core._step03()
            import prg_to_hs3
            integrity = prg_to_hs3.load_source(j)[2].get('integrity_ok')
        except Exception:                               # shown as "not confirmed"
            pass
        self.record('decode', 'passed', dict({'json': j, 'integrity': integrity}, **self.versions_of(j)))
        return 'passed'

    # ---- step 3: dependencies
    def checklist(self):
        """Check what the program needs from outside (only reads) and remember it: a list of items, each with
        group (available, missing, incompatible, uncertain), what it is, why it is needed and where to put it."""
        core._step03()
        import dependencies
        import prg_to_hs3
        s = self.settings
        if core.expert_version(s['expert']) is None:
            raise ValueError('choose the Expert program folder first (the folder that holds experte.exe)')
        deps = dependencies.init_folder(self.dir('dependencies'))
        records, files, _ = prg_to_hs3.load_source(self.out('decode')['json'])
        items = dependencies.inventory(records, files, s['expert'], deps)
        later = core.later_versions(records, self.out('decode').get('expert'), files)
        late = {x['id'] for x in later['later']}
        other = {(i['kind'], i['id']): a['version'] for a in later.get('additional') or [] for i in a['items']}
        rows = [{'since': later['modules'].get(str(it['id']), '') if it['kind'] == 'logic_module' else
                 other.get(('template', str(it['id'])), '') if it['kind'] == 'quadclient_template' else '',
                 'later': it['kind'] == 'logic_module' and str(it['id']) in late,
                 'group': GROUPS.get(it['state'], 'uncertain'), 'kind': KINDS.get(it['kind'], it['kind']),
                 'id': str(it['id']), 'name': it['name'] or '', 'version': it['version'] or '', 'state': it['state'],
                 'why': it['why'] or '', 'place_in': it['place_in'] or '', 'without_it': it['without_it'] or '',
                 'rebuild': bool(it['rebuild'].get('possible')), 'found_at': it['found_at'] or '',
                 'detail': dependencies.describe(it) if it['state'] in dependencies.OPEN_STATES else ''}
                for it in items]
        open_ = [r for r in rows if r['group'] in ('missing', 'incompatible')]
        self.record('dependencies', 'needs_choice' if open_ else 'passed', {'items': rows})
        c = self.data.get('consent')
        if c and c['fp'] != self.data['steps']['dependencies']['fp']:
            self.withdraw_consent()                     # the choice was made for another list: asked again
        return rows

    def open_items(self):
        return [r for r in self.out('dependencies').get('items', []) if r['group'] in ('missing', 'incompatible')]

    def consent_text(self):
        items = self.open_items()
        return EXPERIMENTAL_REBUILD.format(n=len(items), items='\n'.join(
            '  - %s %s%s (%s)' % (r['kind'], r['id'], ' "%s"' % r['name'] if r['name'] else '',
                                  GROUP_TEXT[r['group']].lower()) for r in items[:20]) +
            ('\n  - and %d more' % (len(items) - 20) if len(items) > 20 else ''))

    def give_consent(self):
        """The owner chose the experimental rebuild for the parts missing now; a later change asks again."""
        self.data['consent'] = {'fp': self.data['steps'].get('dependencies', {}).get('fp'), 'at': now(),
                                'items': ['%s %s' % (r['kind'], r['id']) for r in self.open_items()]}
        self.save()

    def withdraw_consent(self):
        self.data['consent'] = None
        self.save()

    def consent_valid(self):
        c = self.data.get('consent')
        rec = self.data['steps'].get('dependencies')
        return bool(c and rec and c['fp'] == rec['fp'] == self.fingerprint('dependencies'))

    def policy(self):
        return 'rebuild' if self.consent_valid() and self.open_items() else 'stop'

    # ---- step 4: generate
    def project_name(self):
        """The project name, or name-2, -3 ... when a project of that name is already in the folder (an earlier
        run's project stays; nothing is overwritten)."""
        s = self.settings
        out, base = pathlib.Path(s['out']), core.project_name(s['name'])
        name, n = base, 2
        while any(core.project_folder(out, name, k).exists() for k in ('HS3', 'HS4')) \
                or (out / (name + '.hs3')).exists() or (out / (name + '.hs4')).exists() or (out / name).exists():
            suffix = '-%d' % n                          # the -N stays within step 03's 40 characters
            name, n = base[:core.NAME_MAX - len(suffix)] + suffix, n + 1
        return name

    def plan_reconstruct(self):
        s = self.settings
        if not s['out'] or not core.project_name(s['name']):
            raise ValueError('choose where to save the project and its name (letters, digits, - and _) first')
        work = self.fresh('work')
        name = self.project_name()
        kind = core.project_kind(s['expert'])
        out = str(core.project_folder(s['out'], name, kind))   # '<name> HS3' in the chosen folder
        cmd = core.reconstruct_command(self.out('decode')['json'], out, name, work, s['expert'],
                                       self.dir('dependencies'), rebuild=self.policy() == 'rebuild',
                                       reference=self.out('download')['prg'])
        return cmd, {'work': str(work), 'name': name, 'out': out, 'ext': '.' + kind.lower()}

    def finish_reconstruct(self, code, lines, ctx):
        if code is None:
            status = 'stopped'
        else:
            status = {4: 'waiting', 5: 'cancelled', 3: 'research'}.get(code, 'failed')
        if status == 'waiting':
            rep = self.report(ctx['work'])
            if rep.get('stages', {}).get('generated', {}).get('status') != 'passed':
                status = 'failed'
        ctx = dict(ctx, hs3=str(pathlib.Path(ctx['out']) / (ctx['name'] + ctx.get('ext', '.hs3'))))
        self.record('reconstruct', status, ctx, '\n'.join(core.explain(lines)))
        if status == 'cancelled':                       # step 03 found something missing: show the checklist again
            try:
                self.checklist()
            except Exception:
                pass
        return status

    @staticmethod
    def report(work):
        try:
            return json.loads((pathlib.Path(work) / 'report.json').read_text('utf-8'))
        except (OSError, ValueError):
            return {}

    # ---- step 5: Expert check, export and audit
    def plan_audit(self, hst, checked):
        """The HST saved in Expert is copied into the exports folder (unless it is there) and audited."""
        if not checked:
            raise ValueError('Expert\'s Check (Prüfen) must report "No errors found" first. Correct the errors in '
                             'Expert, check again, save again, and then audit the new file.')
        src = pathlib.Path(hst)
        if not src.is_file():
            raise ValueError('file not found: %s' % src)
        target = src
        if self.dir('exports') not in src.resolve().parents:
            target = core.new_path(self.dir('exports') / src.name)
            shutil.copyfile(str(src), str(target))
        self.data['steps']['audit'] = {'status': 'running', 'fp': None, 'out': {'hst': str(target)},
                                       'message': '', 'at': now()}
        self.save()
        return core.resume_command(self.out('reconstruct')['work'], target, True)

    def finish_audit(self, code, lines):
        hst = self.out('audit').get('hst')
        work = self.out('reconstruct')['work']
        stages = self.report(work).get('stages', {})
        if code is None:
            status = 'stopped'
        else:
            status = stages.get('structurally_audited', {}).get('status') or 'failed'
            if code == 1 and status == 'passed':
                status = 'failed'
        reports = {}
        stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        for name in ('report.json', 'audit.json'):
            f = pathlib.Path(work) / name
            if f.is_file() and code is not None:
                t = core.new_path(self.dir('reports') / ('%s-%s' % (stamp, name)))
                shutil.copyfile(str(f), str(t))
                reports[name] = str(t)
        self.record('audit', status, {'hst': hst, 'hst_sha': hst and self.sha(hst), 'reports': reports},
                    '\n'.join(core.explain(lines)))
        return status

    def audited_hst(self, path):
        """True only for an HST that passed the audit in this workspace, unchanged since."""
        return bool(path and self.state('audit') == 'passed' and pathlib.Path(path).is_file()
                    and self.sha(path) == self.out('audit').get('hst_sha'))

    # ---- step 6: the owner's test
    def plan_physical(self, evidence):
        evidence = ' '.join((evidence or '').split())
        if len(evidence) < 10:
            raise ValueError('describe what you tested on the installation (at least a few words)')
        report = pathlib.Path(self.out('reconstruct')['work']) / 'report.json'
        return core.python(core.ROOT / '03-reconstruction' / 'recon_checks.py', 'stage', report,
                           'functionally_verified', 'passed', '--evidence', evidence)

    def finish_physical(self, code, lines):
        if code is None:
            return 'stopped'
        self.record('physical', 'passed' if code == 0 else 'failed', message='\n'.join(core.explain(lines)))
        return self.state('physical')

    # ---- what the window shows
    def levels(self):
        """[(key, label, status, meaning)] with status passed, failed, needs_review or not yet."""
        st = self.states()
        integrity = self.out('decode').get('integrity') if st['decode'] == 'passed' else None
        stages = self.report(self.out('reconstruct')['work']).get('stages', {}) \
            if st['reconstruct'] == 'waiting' else {}

        def stage(name):
            return (stages.get(name) or {}).get('status')
        comp = [stage('expert_checked'), stage('compiled')]
        status = {
            'integrity': {True: 'passed', False: 'failed'}.get(integrity, 'not yet'),
            'reconstruction': 'passed' if stage('generated') == 'passed' else
                              ('failed' if st['reconstruct'] in ('failed', 'research') else 'not yet'),
            'compilation': 'passed' if comp == ['passed', 'passed'] and st['audit'] != 'outdated' else
                           ('failed' if 'failed' in comp and st['audit'] not in ('outdated', 'not started')
                            else 'not yet'),
            'equivalence': st['audit'] if st['audit'] in ('passed', 'needs_review', 'failed') else 'not yet',
            'physical': 'passed' if st['physical'] == 'passed' else 'not yet',
        }
        return [(k, label, status[k], meaning) for k, label, meaning in LEVELS]

    def ready_for_transfer(self):
        """True only when Expert accepted the project and the audit passed: then (and only then) the window says the
        project may be transferred, with Gira's own software."""
        lv = {k: s for k, _, s, _ in self.levels()}
        return all(lv[k] == 'passed' for k in ('integrity', 'reconstruction', 'compilation', 'equivalence'))

    def next_step(self):
        """(step, title, text): what to do now, in plain words."""
        st = self.states()
        s = self.settings
        step = next((k for k in STEPS if st[k] not in DONE[k]), None)
        if step is None:
            return None, 'Recovery complete', (
                'The project was rebuilt, accepted by Expert, matched the original and was tested on the '
                'installation. Keep this workspace folder and the project as your backup.')
        state = st[step]
        again = ' An input changed since this step ran, so it has to run again.' if state == 'outdated' else ''
        if step == 'download':
            return step, 'Get the program from your HomeServer', (
                'Choose the PRG.DAT you already downloaded, or read it from the HomeServer (read only). The file is '
                'copied into this workspace; the original is not changed.')
        if step == 'decode':
            return step, 'Decode the program', (
                'The PRG.DAT is turned into readable data. This only reads the file and takes a few seconds.' + again)
        if step == 'dependencies':
            v = self.out('decode').get('json') and self.needed_expert()
            if core.expert_version(s['expert']) is None:
                return step, 'Choose your Gira Expert', (
                    'The project is rebuilt with Gira\'s HS/FS Expert, a free download from the Gira website%s. '
                    'Choose its program folder (the folder that holds experte.exe).' % (
                        ' (recommended use: %s; made with Expert %s)' % (
                            core.recommended_text(self.out('decode')), v) if self.out('decode').get('recommended')
                        else ' (this project needs Expert %s)' % v if v else ''))
            if state == 'needs_choice':
                n = len(self.open_items())
                return step, '%d part(s) missing' % n, (
                    'The project needs %d part(s) that are not in Expert or in the supplied files folder. Get the '
                    'original files and put them in the folder shown in the list (button "Open folder"), then click '
                    '"Check again". Only if the originals cannot be found: "Experimental rebuild…".' % n)
            return step, 'Check what the project needs', (
                'Logic modules, designs and QuadClient parts the project uses are looked up in Expert and in your '
                'supplied files folder. This only reads.' + again)
        if step == 'reconstruct':
            if state == 'cancelled':
                return step, 'Something is missing', 'The rebuild stopped because a part is missing. See the list.'
            if state == 'research':
                return step, 'Not supported yet', (
                    'This program was compiled by an Expert version the toolkit has not measured. No project was '
                    'made. The report research.json in the work folder says which version it is.')
            return step, 'Rebuild the project', (
                'An editable project is written to %s. Nothing is overwritten.%s' % (s['out'] or 'the folder you '
                                                                                            'choose', again))
        if step == 'audit':
            r = self.out('reconstruct')
            if state in ('needs_review', 'failed'):
                return step, 'Differences found: do not transfer', (
                    'The file Expert saved differs from the original (see the report in %s). Do not transfer this '
                    'project. Supplying a missing part or a newer Expert may help; the report says what differs.'
                    % self.dir('reports'))
            return step, 'Open the project in Expert, check it and save it', (
                '1. Start HS/FS Expert %s and open the project %s (File → Open; it is in %s).\n'
                '2. Click Check (Prüfen). It must say "No errors found" (Keine Fehler gefunden).\n'
                '3. Save the compiled project: Transfer (Übertragen) → Save in file (In Datei speichern). Save it in '
                '%s.\n'
                '4. Click "Audit saved HST…" and choose that file.%s' % (
                    core.expert_version(s['expert']) or '', r.get('name', ''), r.get('out', ''),
                    self.dir('exports'), again))
        if step == 'physical':
            return step, 'Ready for transfer with Gira\'s software', (
                'Expert accepted the project and it matches the original. Transfer it with Gira\'s own software '
                '(HS/FS Expert or HS Transfer), after saving the retentive memory (Remanentspeicher) of the '
                'HomeServer, in a quiet moment with someone on site. Then test the installation: switch lights, '
                'blinds and scenes, check the visualisation and the logic. Record what you tested here.')
        return step, TITLES[step], ''

    def needed_expert(self):
        """The Expert version the decoded program was made with (read once, when it was decoded)."""
        return self.out('decode').get('expert')


def run_self_test():
    import tempfile
    from workspace_tests import scenarios
    with tempfile.TemporaryDirectory() as tmp:
        checks = scenarios(pathlib.Path(tmp))
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(checks), len(failed)))
    if not failed:
        print('OK')
    return 1 if failed else 0


if __name__ == '__main__':
    if '--self-test' in sys.argv[1:]:
        sys.exit(run_self_test())
    print(__doc__)
