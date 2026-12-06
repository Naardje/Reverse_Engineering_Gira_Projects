#!/usr/bin/env python3
"""Generate an editable Gira Expert 4.4 project (HS3 + companion folder) from a decoded PRG.DAT (experimental).

Input:  the folder written by `prg_decode.py --auto` (projection.json, records.txt, files/), or a PRG.DAT.
Base:   a project created by Expert itself from Gira's sample template (`expert_env.py new NAME --template
        muster`). Its settings, system objects, design and QuadConfig template folders are kept; its sample
        content is replaced.
Output: a new project folder <out>/<name>.hs3 + <out>/<name>/ and a JSON report of everything that was
        reconstructed, filled with neutral values, or left out.

Runtime object IDs are preserved: Expert numbers communication objects in the order of their source records,
so the generator writes them in runtime-ID order. Only records the generator understands are reconstructed;
every other runtime record type is listed in the report. Nothing is sent anywhere.
"""
import argparse
import hashlib
import json
import pathlib
import re
import shutil
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / '02-decoding'))
sys.path.insert(0, str(HERE / 'catalogue'))
import hs3_source  # noqa: E402
import visu_design  # noqa: E402
import quad_project  # noqa: E402
import logic_library  # noqa: E402
import recon_checks  # noqa: E402
import mapping_profiles  # noqa: E402
import project_model  # noqa: E402
import quad_semantics  # noqa: E402
import prg_decode  # noqa: E402
import catalogue_lookup  # noqa: E402

TOOL = 'prg_to_hs3'
TOOL_VERSION = '0.3.0'
GENERATED_MIN = 1000000000          # runtime IDs from QuadConfig template logic; regenerated, never written

# Version-specific tables and rules live in mapping_profiles.py; the generator is given the profile selected by
# the version detection. These names are the Expert 4.4 defaults, kept for the other tools and the tests.
DEFAULT_TABLES = mapping_profiles.get('4.4')['tables']
SOURCE_TO_RUNTIME_TYPE = DEFAULT_TABLES['object_datatype']
RUNTIME_TO_SOURCE_TYPE = {v: k for k, v in SOURCE_TO_RUNTIME_TYPE.items()}

# Base-template record families that hold sample content and are replaced or dropped.
SAMPLE_CONTENT = ('11001', '11002', '11003', '11004', '12001', '12101', '13001', '14020', '14030', '14031',
                  '14032', '15000', '16100', '16200', '16201', '16300', '16301', '18001', '18002', '18004',
                  '18005', '18101', '19001', '19002', '20100', '20101', '20105', '20107', '20108', '20109',
                  '20110', '20111', '20200', '22000', '22004', '22500', '22501', '22700', '22701', '25201',
                  '99002', '99008')

# Content families only a 4.13 template holds: scenes (19101 scene, 19102 actor naming an object by number). Kept
# from the template they would name its objects, which the generator numbers anew (Expert 4.13 then reports
# "Aktor enthält ungültiges Kommunikationsobjekt").
HS4_ONLY_CONTENT = ('19101', '19102')


class GenerateError(RuntimeError):
    pass


def inside(path, folder):
    """True when path lies in folder (not in a sibling folder whose name merely starts the same)."""
    path, folder = pathlib.Path(path).resolve(), pathlib.Path(folder).resolve()
    return path == folder or folder in path.parents


class ResearchCase(GenerateError):
    """The input needs mappings no verified profile has. research holds what is known about it (version evidence,
    record families, layout differences), for a report instead of a project."""

    def __init__(self, message, research):
        super().__init__(message)
        self.research = research


# --------------------------------------------------------------------------- input

def load_input(path):
    """Return (records, files) from a prg_decode output folder (its projection.json), a PRG.DAT or an HST."""
    records, files, _ = load_source(path)
    return records, files


def load_source(path):
    """(records, files, source summary) of an input. The summary carries the input's integrity checks and every
    decoder diagnostic (tool 02 for a PRG.DAT or a decoded folder, tool 04 for an HST)."""
    path = pathlib.Path(path)
    if path.is_file() and path.name.lower().endswith('.json'):
        path = path.parent
    if path.is_dir():
        rec = path / 'records.txt'
        if not rec.exists():
            raise GenerateError('%s has no records.txt; run prg_decode.py with --auto' % path)
        records = rec.read_text('utf-8').splitlines()
        files = {}
        root = path / 'files'
        if root.is_dir():
            for f in root.rglob('*'):
                if f.is_file():
                    files[f.relative_to(root).as_posix().upper()] = f.read_bytes()
        proj = path / 'projection.json'
        if not proj.exists():
            info = recon_checks.summarize_source('decoded folder', None, None, [
                {'kind': 'no_projection', 'note': 'records.txt without projection.json: the integrity of the '
                                                  'original PRG.DAT cannot be confirmed'}])
            info['integrity_ok'] = None
            return records, files, info
        p = json.loads(proj.read_text('utf-8'))
        if p.get('redacted'):
            raise GenerateError('this projection was written with --redact; users and passwords are missing')
        src = p.get('source', {})
        return records, files, recon_checks.summarize_source('decoded folder', src.get('sha256'), src.get('bytes'),
                                                             p.get('problems', []))
    raw = path.read_bytes()
    if raw[:4] == b'PK\x03\x04':                     # an HST exported by Expert: the same runtime records
        src = hst_audit().load_source(raw)
        return src['records'], dict(src['files']), recon_checks.summarize_source('hst', src['sha256'], src['bytes'],
                                                                                 src['problems'])
    proj, records, files = prg_decode.decode(raw)
    return records, {k.upper(): v for k, v in files.items()}, recon_checks.summarize_source(
        'prg', proj['source']['sha256'], proj['source']['bytes'], proj['problems'])


def hst_audit():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'hst_audit', pathlib.Path(__file__).resolve().parent.parent / '04-validation' / 'hst_audit.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fields(line):
    f, ok = prg_decode.split_record(line)
    if not ok:
        raise GenerateError('unbalanced quotes in record %r' % line[:60])
    return f


def unq(value):
    return prg_decode.unquote(value)


# --------------------------------------------------------------------------- objects

NAME_POLICIES = ('observed', 'inferred', 'legacy')
NAME_LIMIT = 200                    # proposed object names are shortened to this length (suffix kept)


def _encodable(text):
    """A name that HS3 (CP1252) can hold: unencodable characters become '?', separators are replaced."""
    text = text.replace('|', '/').replace('\r', ' ').replace('\n', ' ')
    return text.encode(hs3_source.ENCODING, 'replace').decode(hs3_source.ENCODING)


def semantic_object_name(entry, rid, ga, external):
    """Object name from a semantic-model name entry: 'Recovered\\<place>\\<function - slot> (KO n, ga)'.
    Inferred names go under 'Recovered (inferred)' and say so, so they are never mistaken for observed ones."""
    root = 'Recovered' if entry['evidence'] == 'observed' else 'Recovered (inferred)'
    suffix = ' (KO %s%s)' % (rid, ', ' + ga if external and ga else '')
    body = root + '\\' + entry['name']
    if len(body) + len(suffix) > NAME_LIMIT:
        body = body[:NAME_LIMIT - len(suffix) - 3].rstrip() + '...'
    return _encodable(body + suffix)


class Objects:
    """Objects of the project model -> source 11001/11002 (writer for Expert 4.4 sources)."""

    def __init__(self, base_body, model, quad_names, report, system_body=None, tables=None, semantic_names=None):
        self.report = report
        self.tables = tables or DEFAULT_TABLES
        self.type_to_rt = self.tables['object_datatype']
        self.model_to_src = self.tables['model_datatype_to_source']
        if isinstance(model, list):                      # runtime records (older callers)
            model = project_model.read(model)
        objs = model['objects']
        ids = [int(o['id']) for o in objs]
        if ids != list(range(1, len(ids) + 1)):
            raise GenerateError('runtime object IDs are not 1..N; this layout is not supported yet')
        self.runtime = objs
        self.system = [f for f in hs3_source.records(system_body or base_body, '11001')
                       if f[1].isdigit() and int(f[1]) < 1000 and f[2].startswith('System\\')]
        slots = next((l for l in (system_body or base_body) if l.startswith('10002|')), '')
        self.src_roles = set(slots.split('|')[2:]) - {'', '0'}
        self.rt_roles = set(model['status_slots']) - {'', '0'}
        self.quad_names = quad_names
        self.semantic_names = semantic_names           # runtime ID -> semantic name entry, or None (legacy names)
        self.src_of_rt = {}
        self.kind_of_src = {}
        self.lines = []

    @staticmethod
    def system_line(sysrec, rt):
        """A matched template system object, with the runtime object's group address, flags and gateway when it
        has any: system objects can carry a group address (a Gira demo project, runtime 4000 fields 4, 20, 21);
        the template rows stop at field 13, so the fields are appended as in an ordinary 11001 row."""
        if rt['group_address'] == '' and all(g in ('', '0') for g in rt['gateway']):
            return sysrec
        key = rt['remanent_key']
        rec = list(sysrec[:14]) + [''] * max(0, 14 - len(sysrec))
        return rec + [rt['group_address']] + list(rt['flags']) + [
            '1' if key not in ('0', '') else '0', key if key not in ('', '0') else '0'] + list(rt['gateway'])

    def build(self, preferred_ids, reserved=()):
        """preferred_ids: runtime ID -> source ID the QuadClient registers use (tags). reserved: IDs the QuadClient
        project links to; a newly allocated ID never takes one, so a link cannot silently reach another object."""
        # A template system object stands for the runtime object at the same position only if datatype, value
        # fields and status-slot role agree (recon_checks.system_object_mismatch); the first mismatch ends them.
        if self.runtime and all(rt.get('source_id', '').isdigit() for rt in self.runtime):
            # Expert 4.13 names each object's source number (runtime 4000 field 22): a template system object
            # stands for the runtime object with its number, wherever it is, if the same checks agree. Projects
            # made with different Expert versions hold different system objects, so positions do not line up.
            by_number = {sysrec[1]: sysrec for sysrec in self.system}
            pairs, mismatches = [], []
            for rt in self.runtime:
                sysrec = by_number.get(rt['source_id'])
                if sysrec is None:
                    continue
                why = recon_checks.system_object_mismatch(sysrec, rt, self.src_roles, self.rt_roles,
                                                          self.model_to_src)
                if why:
                    mismatches.append({'template_id': sysrec[1], 'reason': why})
                else:
                    pairs.append((sysrec, rt))
            self.report['system_objects'] = {'template': len(self.system), 'matched': len(pairs),
                                             'matched_by': 'source number', 'mismatches': mismatches[:10]}
            if len(pairs) < len(self.system):
                self.report['problems'].append('%d of %d template system objects match a runtime object of the same '
                                               'source number; the other runtime objects are rebuilt as ordinary '
                                               'objects' % (len(pairs), len(self.system)))
        else:
            n_sys, why = 0, None
            for sysrec, rt in zip(self.system, self.runtime):
                why = recon_checks.system_object_mismatch(sysrec, rt, self.src_roles, self.rt_roles,
                                                          self.model_to_src)
                if why:
                    break
                n_sys += 1
            self.report['system_objects'] = {'template': len(self.system), 'matched': n_sys,
                                             'first_mismatch': None if n_sys == len(self.system) else
                                             {'template_id': self.system[n_sys][1],
                                              'reason': why or 'fewer runtime objects'}}
            if n_sys < len(self.system):
                self.report['problems'].append('only %d of %d template system objects match the first runtime objects '
                                               '(template object %s: %s); the rest are rebuilt as ordinary objects'
                                               % (n_sys, len(self.system), self.system[n_sys][1],
                                                  why or 'no runtime object'))
            pairs = list(zip(self.system[:n_sys], self.runtime))
        matched = {rt['id'] for _, rt in pairs}
        rest = [rt for rt in self.runtime if rt['id'] not in matched]
        taken = set()
        for sysrec, rt in pairs:
            self.src_of_rt[rt['id']] = sysrec[1]
            self.kind_of_src[sysrec[1]] = '11001'
            taken.add(int(sysrec[1]))
            self.lines.append('|'.join(self.system_line(sysrec, rt)))
        # A preferred ID (QuadClient tag) is used only when it is unique and not a system object's ID; otherwise
        # the object gets a free ID and the QuadClient link to it is reported as broken.
        self.collisions = []
        system_ids = set(taken)
        # Expert 4.13 exports each object's source number (runtime 4000 field 22): kept like a QuadClient tag, so
        # the new project numbers its objects as the original did
        preferred_ids = dict(preferred_ids)
        for rt in rest:
            if rt.get('source_id', '').isdigit() and int(rt['source_id']) >= 1000:
                preferred_ids.setdefault(rt['id'], rt['source_id'])
        seen = {}
        for rid, sid in sorted(preferred_ids.items(), key=lambda kv: int(kv[0])):
            if rid in self.src_of_rt:
                continue
            if int(sid) in system_ids or sid in seen:
                self.collisions.append({'runtime_object': rid, 'preferred_id': sid,
                                        'conflict': 'system object' if int(sid) in system_ids else
                                        'runtime object %s' % seen[sid]})
                continue
            seen[sid] = rid
            taken.add(int(sid))
        taken.update(int(t) for t in reserved if str(t).isdigit())
        usable = {rid: sid for sid, rid in seen.items()}
        if self.collisions:
            self.report['problems'].append('%d QuadClient tag ID(s) collide with another object; those objects got '
                                           'a free ID and their QuadClient link is not restored: %s'
                                           % (len(self.collisions), self.collisions[:10]))
        next_free = [20000]

        def allocate(rid):
            pref = usable.get(rid)
            if pref:
                return pref
            cand = 20000 + int(rid)
            if cand in taken:
                while next_free[0] in taken:
                    next_free[0] += 1
                cand = next_free[0]
            taken.add(cand)
            return str(cand)

        unknown_types = {}
        for rt in rest:
            rid = rt['id']
            sid = allocate(rid)
            external = rt['kind'] == 'external'
            ga = rt['group_address']
            stype = self.model_to_src.get(rt['datatype'])
            if stype is None:
                unknown_types.setdefault(rt['datatype'], []).append(int(rid))
                continue
            entry = self.semantic_names.get(int(rid)) if self.semantic_names is not None else None
            if entry:
                name = semantic_object_name(entry, rid, ga, external)
            else:
                label = self.quad_names.get(sid, '') if self.semantic_names is None else ''
                folder = ('Recovered KNX\\%s\\' % ga.split('/')[0]) if external else 'Recovered internal\\'
                if rt.get('name'):          # Expert 4.13 exports the name (without its folder)
                    name = folder + rt['name']
                else:
                    name = '%s%s KO %s%s' % (folder, ga if external else '', rid, (' ' + label) if label else '')
                name = name.replace('|', '/').replace('\r', ' ').replace('\n', ' ')
            key = rt['remanent_key']
            src = ['11002' if external else '11001', sid, name, str(stype),
                   rt['initial'], rt['minimum'], rt['maximum'], rt['step'], ','.join(rt['value_list']),
                   # an internal object can carry a group address too (a Gira demo project: 4000 kind 2 with
                   # "100/0/40" compiled from 11001 field 14); Expert refuses it when it is left out
                   rt.get('source_field_9', 'COBJ' + sid), rt.get('source_field_10', 'COBJ' + sid), '', '', '1', ga] + list(rt['flags']) + [
                   '1' if key not in ('0', '') else '0', key if key not in ('', '0') else '0'] + list(rt['gateway'])
            for i, v in sorted(rt['unmapped'].items(), key=lambda kv: int(kv[0])):
                self.report['problems'].append('object %s: runtime field %s (%r) has no known source field' % (rid, i, v))
            self.src_of_rt[rid] = sid
            self.kind_of_src[sid] = src[0]
            self.lines.append('|'.join(src))
        for t, rids in unknown_types.items():
            self.report['problems'].append('runtime datatype %s has no known source code; %d object(s) left out: %s'
                                           % (t, len(rids), rids[:10]))
        return self.lines




def start_page(base_body):
    """(page line, background line) of the template's user start page (18001 and its 18101 background)."""
    users = hs3_source.records(base_body, '13001')
    pages = {f[1]: f for f in hs3_source.records(base_body, '18001')}
    backgrounds = {f[1]: f for f in hs3_source.records(base_body, '18101')}
    wanted = [u[31] for u in users if len(u) > 31] + sorted(pages)
    for pid in wanted:
        page = pages.get(pid)
        if page and len(page) > 4 and page[4] in backgrounds:
            return '|'.join(page), '|'.join(backgrounds[page[4]])
    return None, None


def user_lines(model, page_id, first_id, report, tables=None):
    """HomeServer users (runtime 8005) -> source 13001, with the template's start page.

    Names, password, PIN and the permission flags are restored. Runtime 8005 field 24 follows from source
    field 21; 8013 field 7 follows from no known user field and comes out as Expert sets it."""
    rows = model['hs_users']
    if not rows:
        return []
    if page_id is None:
        report['problems'].append('%d HomeServer user(s) left out: the template has no start page' % len(rows))
        return []
    out = []
    for n, u in enumerate(rows):
        if 'login' not in u:
            report['problems'].append('HomeServer user %s: unexpected record length, left out' % u['id'])
            continue
        login, name, password, pin = u['login'], u['name'], u['password'], u['pin']
        if any('|' in v for v in (login, name, password, pin)):
            report['problems'].append('HomeServer user %s: "|" in a text field, left out' % u['id'])
            continue
        f = ['13001', str(first_id + n), login, login, name, password] + ['0'] * 31
        f[17] = f[18] = '.'
        for rt, src in (tables or DEFAULT_TABLES)['user_fields'].items():
            f[src] = u['fields_44'][str(rt)]
        f[25] = pin
        f[30] = '2' if page_id != '0' else '0'            # start point: visu page, or none
        f[31] = page_id
        out.append('|'.join(f))
    report['reconstructed']['hs_users'] = len(out)
    return out


def alias_lines(model, objects, report):
    """Aliases (an additional group address of an object) -> 11004 owner|target object."""
    by_ga = {}
    for rt in objects.runtime:
        if rt['kind'] == 'external':
            by_ga.setdefault(rt['group_address'], rt['id'])
    out = []
    for a in model['aliases']:
        owner = objects.src_of_rt.get(a['owner'])
        target_rt = by_ga.get(a['group_address'])
        target = objects.src_of_rt.get(target_rt) if target_rt else None
        if not owner or not target:
            report['problems'].append('alias %s -> %s: owner or target object not found; left out' % (a['owner'], a['group_address']))
            continue
        out.append('11004|0|%s|%s' % (owner, target))
    return out


# --------------------------------------------------------------------------- logic

class Logic:
    """Logic of the model -> worksheets (20100-20111, 20200), one sheet per connected group. Logic generated by
    QuadConfig is not in the model's instances: QuadConfig writes it again on every compile."""

    def __init__(self, model, objects, report, first_id, labels=None):
        # labels (names only, never bindings): {'sheets': {first instance: title}, 'modules': {id: name},
        # 'objects': {runtime ID: short label}}
        self.labels = labels or {}
        self.report = report
        self.objects = objects
        self.next_id = first_id
        if isinstance(model, list):                      # runtime records (older callers)
            model = project_model.read(model)
        self.inst = {i['id']: i for i in model['logic']['instances']}

    def new_id(self):
        self.next_id += 1
        return str(self.next_id - 1)

    def groups(self):
        parent = {i: i for i in self.inst}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for i, ins in self.inst.items():
            for b in ins['inputs']:
                if b['kind'] == 'block' and b['block'] in parent:
                    parent[find(i)] = find(b['block'])
        out = {}
        for i in sorted(self.inst, key=int):
            out.setdefault(find(i), []).append(i)
        return sorted(out.values(), key=lambda g: int(g[0]))

    def obj(self, rid, what):
        sid = self.objects.src_of_rt.get(rid)
        if sid is None:
            self.report['problems'].append('logic: %s refers to object %s, which is not reconstructed' % (what, rid))
        return sid


    def command_line(self, entry, c, block):
        """One command of the model -> a 20200 line, or None (reported)."""
        text = '|'.join(c['raw'])
        if c['action'] in ('data_archive', 'message_archive'):
            # source target class 3; the archive's source ID is known only once archives are written: a
            # reference is left here and resolved by resolve_archive_refs (experiments.py logic_archive_commands)
            ref = ARCHIVE_REF % (c['action'], c.get('archive'), c.get('message') or '')
            return '20200|%s|0|3|%s' % (entry, ref)
        if c['action'] == 'camera_archive':
            # source target class 2 names the camera archive (experiments.py cameras, camera_command)
            return '20200|%s|0|2|%s' % (entry, ARCHIVE_REF % (c['action'], c.get('camera'), ''))
        if c['action'] == 'ip_send':
            # source type 11 names the IP telegram (22500) in field 5 (Gira demo project, experiments.py ip_telegram)
            return '20200|%s|0|11|0|%s|0' % (entry, ARCHIVE_REF % (c['action'], c.get('telegram'), ''))
        if c['action'] == 'run_list':
            # source type 7 names the list (19001) in field 4 (experiments.py ip_telegram list_command)
            return '20200|%s|0|7|%s|0' % (entry, ARCHIVE_REF % (c['action'], c.get('list'), ''))
        commands = self.objects.tables['model_command']    # model action -> 20200 (operation, entry type)
        if c['action'] not in commands:
            self.report['problems'].append('logic: command %s has an unknown form' % text)
            return None
        sid = self.obj(c['object'], 'command of block %s' % block)
        if sid is None:
            return None
        op, kind = commands[c['action']]
        if kind == '4':
            value = ''
        elif c['action'] == 'copy_object':
            if 'value_object' not in c:
                self.report['problems'].append('logic: command %s has no value' % text)
                return None
            value = self.obj(c['value_object'], 'value source of a command of block %s' % block)
            if value is None:
                return None
        elif 'value' not in c:
            self.report['problems'].append('logic: command %s has no value' % text)
            return None
        else:
            value = c['value']
        return '20200|%s|0|0|%s|%s|%s|%s' % (entry, sid, op, value, kind)

    def build(self):
        lines = []
        for n, group in enumerate(self.groups(), 1):
            ws = self.new_id()
            ids = {i: self.new_id() for i in group}
            height = max(1131, 200 + 350 * len(group))
            title = self.labels.get('sheets', {}).get(group[0])
            sheet = ('%s - runtime %s' % (title, group[0])) if title else \
                ('Recovered logic\\Group %02d - runtime %s' % (n, group[0]))
            lines.append('20100|%s|0|0|%s|1600|%d' % (ws, _encodable(sheet[:NAME_LIMIT]), height))
            for k, i in enumerate(group):
                f = self.inst[i]
                y = 100 + 350 * k
                mname = self.labels.get('modules', {}).get(f['module'])
                block = ('Runtime %s - %s (module %s)' % (i, mname, f['module'])) if mname else (
                    'Runtime %s - module %s' % (i, f['module']))
                lines.append('20101|%s|%s|0|%s|500|%d|%s|0|0|0|0' % (ids[i], ws, _encodable(block[:120]), y,
                                                                    f['module']))
                ko_inputs = [b for b in f['inputs'] if b['kind'] == 'object']
                if ko_inputs:
                    box = self.new_id()
                    lines.append('20107|%s|%s|0|KO inputs %s|30|%d|%d|0' % (box, ws, i, y, len(ko_inputs)))
                    for pos, b in enumerate(ko_inputs, 1):
                        sid = self.obj(b['object'], 'input %s of block %s' % (b['index'], i))
                        if sid is None:
                            continue
                        lines.append('20108|0|%s|%s||%d|2|%s' % (ws, box, pos, sid))
                        lines.append('20105|0|%s|0|%s|%d|%s|%d|%s' % (ws, ids[i], int(b['index']) - 1, box, pos - 1,
                                                                     b['flag']))
                for b in f['inputs']:
                    # the connection flag, which the source keeps in the last 20105 field
                    if b['flag'] not in ('0', '1') or (b['flag'] == '1' and b['kind'] == 'constant'):
                        self.report['problems'].append('logic: block %s input %s has field 3 = %s (unknown meaning)'
                                                       % (i, b['index'], b['flag']))
                    if b['kind'] == 'constant':
                        value = b['value']
                        if '|' in value:
                            self.report['problems'].append('logic: constant with "|" for block %s left out' % i)
                            continue
                        lines.append('20111|0|%s|%s||%d|%s' % (ws, ids[i], int(b['index']) - 1, value))   # input index from 0
                    elif b['kind'] == 'block':
                        src = ids.get(b['block'])
                        if src is None or b['output'] is None:
                            self.report['problems'].append('logic: block %s input %s from unknown block %s'
                                                           % (i, b['index'], b['block']))
                            continue
                        lines.append('20105|0|%s|0|%s|%d|%s|%d|%s' % (ws, ids[i], int(b['index']) - 1, src,
                                                                     int(b['output']) - 1, b['flag']))
                    elif b['kind'] != 'object':
                        self.report['problems'].append('logic: block %s input %s has unknown kind %s'
                                                       % (i, b['index'], b['raw'][4]))
                outs = f['outputs']
                cmds = sorted(f['commands'], key=int)
                if outs or cmds:
                    box = self.new_id()
                    lines.append('20109|%s|%s|0|KO outputs %s|1050|%d|%d|0' % (box, ws, i, y, len(outs) + len(cmds)))
                    pos = 0
                    for o in outs:
                        sid = self.obj(o['object'], 'output %s of block %s' % (o['index'], i))
                        if sid is None:
                            continue
                        pos += 1
                        olabel = self.labels.get('objects', {}).get(int(o['object']))
                        entry_name = ('KO %s %s' % (o['object'], olabel)) if olabel else 'KO %s' % o['object']
                        lines.append('20110|%s|%s|%s|%s|%d|1|%s|0' % (self.new_id(), ws, box,
                                                                      _encodable(entry_name[:80]), pos, sid))
                        lines.append('20105|0|%s|0|%s|%d|%s|%d|0' % (ws, box, pos - 1, ids[i], int(o['index']) - 1))
                    for out in cmds:
                        pos += 1
                        entry = self.new_id()
                        lines.append('20110|%s|%s|%s|Commands %s:%s|%d|1|0|1' % (entry, ws, box, i, out, pos))
                        lines.append('20105|0|%s|0|%s|%d|%s|%d|0' % (ws, box, pos - 1, ids[i], int(out) - 1))
                        for c in f['commands'][out]:
                            line = self.command_line(entry, c, i)
                            if line:
                                lines.append(line)
        return lines



# --------------------------------------------------------------------------- project settings



def _set(body, code, values, report, what):
    idx = [i for i, l in enumerate(body) if l.split('|', 1)[0] == code]
    if len(idx) != 1:
        report['problems'].append('%s: template has %d %s records; not applied' % (what, len(idx), code))
        return False
    f = body[idx[0]].split('|')
    for k, v in values.items():
        while len(f) <= k:
            f.append('')
        if '|' in v or '\r' in v or '\n' in v:
            report['problems'].append('%s: value for field %d contains a separator; not applied' % (what, k))
            continue
        f[k] = v
    body[idx[0]] = '|'.join(f)
    return True


def tz_key(posix, expert_root):
    """Find a time-zone key (Zxx) in Expert's tz.dat with this POSIX string."""
    if expert_root is None:
        return None
    for lang in ('en', 'de'):
        p = pathlib.Path(expert_root, 'dat', lang, 'tz.dat')
        if p.exists():
            for line in p.read_bytes().decode('cp1252').splitlines():
                parts = line.split('|')
                if len(parts) >= 3 and parts[2].strip() == posix:
                    return parts[0]
    return None


def command_list_lines(model, objects, report, first_id):
    """Command lists (runtime 8115/8116/8117) -> source 14030 (list), 14031 (texts by position) and 14032 (one
    command per text, laid out as a logic command 20200). Confirmed by experiments.py command_list: the list name is
    not compiled; 14030 field 5 -> 8115 field 2; mode 1 with an object in field 7 -> 8115 field 3; 14031 text and
    position -> 8116; 14032 operation 0 (set value) or 1 (copy an object's value) -> 8117 kind 1 or 2."""
    lines = []
    nid = [first_id]

    def new():
        nid[0] += 1
        return str(nid[0] - 1)

    def src(rt, what):
        sid = objects.src_of_rt.get(rt)
        if sid is None:
            report['problems'].append('command list: %s names runtime object %s, which was not rebuilt' % (what, rt))
        return sid

    for n, cl in enumerate(model.get('command_lists', []), 1):
        lid = new()
        mode, obj = '0', '0'
        if cl['object']:
            obj = src(cl['object'], 'list %s' % cl['id'])
            mode, obj = ('1', obj) if obj else ('0', '0')
        lines.append('14030|%s|0|0|Recovered command list %s|%s|%s|%s' % (lid, cl['id'], cl['setting'], mode, obj))
        for e in cl['entries']:
            eid = new()
            if e['text'] is None:
                report['problems'].append('command list %s: position %s has no text; an empty text is written'
                                          % (cl['id'], e['position']))
            lines.append('14031|%s|%s|0|%s|1|%s' % (eid, lid, e['text'] or '', e['position']))
            for c in e['commands']:
                what = 'list %s position %s' % (cl['id'], e['position'])
                if c['action'] == 'set_value' and 'value' in c:
                    op, value = '0', c['value']
                elif c['action'] == 'copy_object' and 'value_object' in c:
                    op, value = '1', src(c['value_object'], what)
                else:
                    report['problems'].append('command list: %s has a command of form %s, which is not confirmed; '
                                              'left out' % (what, '|'.join(c['raw'])))
                    continue
                sid = src(c['object'], what)
                if sid is None or value is None:
                    continue
                lines.append('14032|%s|0|0|%s|%s|%s|1' % (eid, sid, op, value))
    if lines:
        report['reconstructed']['command_lists'] = len(model.get('command_lists', []))
        report.setdefault('assumptions', []).append('command lists: names are not compiled; neutral names written')
    return lines


# Diagram (source 25201) <- runtime 8090-8094, measured by experiments.py diagram (one source field per variant;
# Expert 4.4). Fields not listed keep the layout of the vendor sample; their runtime values are checked below.
DIAGRAM_FONTS = {'6x10': '0', '6x13': '1'}
# (font field, colour field) <- (8092 font field, 8092 colour field)
DIAGRAM_FONT_PAIRS = [(70, 69, 9, 10), (76, 75, 11, 12), (78, 77, 13, 14), (80, 79, 15, 16), (82, 81, 17, 18),
                      (72, 71, 19, 20), (74, 73, 21, 22)]
# runtime fields that no source field was seen to change, with the value Expert writes for them
DIAGRAM_FIXED = {'8090': {k: '0' for k in list(range(5, 10)) + list(range(11, 20)) + list(range(21, 26))},
                 '8093': {11: '""', 13: '""', 15: '0'}}


def rgb_to_bgr(hexrgb):
    """Runtime colour "RRGGBB" -> source decimal 0xBBGGRR."""
    h = unq(hexrgb)
    if not re.match(r'^[0-9A-Fa-f]{6}$', h):
        raise ValueError(hexrgb)
    return str(int(h[4:6] + h[2:4] + h[0:2], 16))


def diagram_lines(model, archive_ids, report, first_id):
    """Diagrams of the model -> 25201 lines. archive_ids: runtime archive number -> source ID."""
    lines = []
    for n, d in enumerate(model.get('diagrams', [])):
        g = {c: d[c] for c in ('8090', '8091', '8092', '8093', '8094')}
        what = 'diagram %s' % d['id']
        try:
            f = ['25201', str(first_id + n), '0', '0', 'Recovered diagram %s' % d['id'], '', '0', '60', '1', '%H:%M']
            f += ['0'] * 6
            for k in range(6):
                f += ['L%d' % (k + 1), '0', '0', '0', '', '0', '0']
            f += ['', '', '', '640', '480', '6', '1', '2', '2'] + ['0'] * 16 + ['16777215', '0', '0', '0', '0', '0', '']
            f += ['0'] * 9
            r90, r91, r92, r93, r94 = (g[c] for c in ('8090', '8091', '8092', '8093', '8094'))
            arch = archive_ids.get(r90[3])
            if arch is None:
                report['problems'].append('%s: archive %s is not reconstructed; left out' % (what, r90[3]))
                continue
            f[5] = arch
            f[6] = str(int(r90[2]) - 1)
            f[7], f[9] = r92[5], unq(r92[6])
            f[8] = r93[17]
            f[17], f[18], f[21] = r90[4], str(int(r90[10]) - 1), r90[20]
            f[19], f[20], f[22] = rgb_to_bgr(r93[5]), unq(r91[6]), r94[9]
            for k in range(1, 6):              # lines 2-6: only colour and flag are compiled
                f[16 + 7 * k + 3] = rgb_to_bgr(r93[5 + k])
                f[16 + 7 * k + 6] = r94[9 + k]
            f[58], f[59], f[60], f[89] = unq(r91[2]), unq(r91[3]), unq(r91[4]), unq(r91[5])
            f[61], f[62] = r92[2], r92[3]
            f[63] = str(int(round(float(r92[4]) * 10)) - 1)
            f[64] = '1' if r93[14] == '1' else '0'
            if f[64] == '1':
                f[84] = rgb_to_bgr(r93[3])
            f[65], f[66], f[68] = r92[7], r92[8], r93[16]
            for font_f, col_f, rt_font, rt_col in DIAGRAM_FONT_PAIRS:
                font = DIAGRAM_FONTS.get(unq(r92[rt_font]))
                if font is None:
                    report['problems'].append('%s: font %s has no known source value; the first font is written'
                                              % (what, r92[rt_font]))
                    font = '0'
                f[font_f], f[col_f] = font, rgb_to_bgr(r92[rt_col])
            f[83] = rgb_to_bgr(r93[2])
            for k in range(6):
                f[90 + k] = r94[2 + k]
            odd = ['8090.%d' % k for k, v in DIAGRAM_FIXED['8090'].items() if len(r90) > k and r90[k] != v]
            odd += ['8093.%d' % k for k, v in DIAGRAM_FIXED['8093'].items() if len(r93) > k and r93[k] != v]
            odd += ['8093.12'] if r93[12] != '""' else []
            if odd:
                report['problems'].append('%s: runtime fields %s have values no source field was seen to produce; '
                                          'not reconstructed' % (what, ', '.join(odd)))
        except (IndexError, ValueError) as exc:
            report['problems'].append('%s has an unknown form (%s); left out' % (what, exc))
            continue
        lines.append('|'.join(f))
    if lines:
        report['reconstructed']['diagrams'] = len(lines)
        report.setdefault('assumptions', []).append('diagrams: names and line labels are not compiled; neutral '
                                                    'names written')
    return lines


def place_status_entries(body, entries):
    """Status list entries (16401) go right after their list header (16400) and its other records (16403), where
    a project keeps them: Expert compiles 16400, 16403 and 16401 in file order (4110, 4070, 4111)."""
    if not entries:
        return body
    lid = entries[0].split('|')[2]
    at = next((i for i, l in enumerate(body) if l.startswith('16400|%s|' % lid)), None)
    if at is None:
        insert_by_code(body, entries)
        return body
    at += 1
    while at < len(body) and body[at].startswith('16403|') and body[at].split('|')[2] == lid:
        at += 1
    return body[:at] + entries + body[at:]


def apply_settings(body, records, objects, report, expert_root):
    """Confirmed runtime -> source settings (see FORMAT-NOTES.md). Returns the set of runtime codes handled."""
    tables = objects.tables
    rec = {}
    for l in records:
        rec.setdefault(l.split('|', 1)[0], []).append(fields(l))
    done = set()
    one = lambda c: rec[c][0] if len(rec.get(c, [])) == 1 else None
    for code, copies in tables['setting_copies'].items():
        r = one(code)
        if r is None:
            continue
        if any(len(r) < rt_at + n for _, _, rt_at, n in copies):
            report['problems'].append('settings %s: runtime record has %d fields; not applied' % (code, len(r)))
            continue
        if all(_set(body, src, {src_at + k: unq(r[rt_at + k]) for k in range(n)}, report, 'settings %s' % code)
               for src, src_at, rt_at, n in copies):
            done.add(code)
    r = one('8007')
    if r:
        inet = tables['internet_access'].get(int(r[1]))
        vals = {2: unq(r[2]), 3: unq(r[3]), 5: unq(r[4]), 6: unq(r[5]), 7: unq(r[6]), 20: unq(r[4]),
                21: unq(r[5]), 22: unq(r[6]), 32: unq(r[7]), 33: unq(r[8])}
        if inet is None:
            report['problems'].append('network: internet access mode %s has no known source value; "no access" kept' % r[1])
        else:
            vals[4] = str(inet)
            report.setdefault('assumptions', []).append('network: internet access mode %s written as source value %d (one observed '
                                         'compilation, not a controlled test)' % (r[1], inet))
        p = one('4047')
        if p:
            vals.update({23: unq(p[1]), 24: unq(p[2])})
            done.add('4047')
        if _set(body, '10006', vals, report, 'network'):
            done.add('8007')
    r = one('4048')
    if r and _set(body, '10010', {2: '1', 3: unq(r[1]), 4: unq(r[2]), 5: unq(r[3]), 6: unq(r[4]), 7: unq(r[8]),
                                  8: unq(r[5]), 9: unq(r[6]), 10: unq(r[7])}, report, 'time server'):
        done.add('4048')
    r = one('8119')
    if r and _set(body, '10031', {5: '1', 6: unq(r[1]), 7: unq(r[2]), 8: unq(r[3])}, report, 'IP interface'):
        done.add('8119')
    r = one('8180')
    if r:
        vals = {5: '1', 6: unq(r[1])}
        # the address entries: five groups [flag, three texts] from 10044 field 9 on; runtime fields 2-16 hold the
        # texts of the entries whose flag is set (two independent vendor projects). Fields 7, 8 and 29 were 1 in
        # both and are written so when an entry is set.
        groups = [[unq(r[2 + 3 * g + k]) if len(r) > 2 + 3 * g + k else '' for k in range(3)] for g in range(5)]
        if any(any(t) for t in groups):
            # address entries only when present; without them the template line keeps its own length
            for g, texts in enumerate(groups):
                vals[9 + 4 * g] = '1' if any(texts) else '0'
                for k in range(3):
                    vals[10 + 4 * g + k] = texts[k]
            vals.update({7: '1', 8: '1', 29: '1'})
            report['assumptions'].append('object gateway: 10044 fields 7, 8 and 29 written as 1 (both vendor projects '
                                         'with address entries have them so; not compiled into the runtime)')
        if _set(body, '10044', vals, report, 'object gateway'):
            done.add('8180')
    r = one('8220')
    if r:
        st = [objects.src_of_rt.get(r[1]), objects.src_of_rt.get(r[2])]
        if None in st:
            report['problems'].append('TK-IP gateway: status objects %s/%s not found; not applied' % (r[1], r[2]))
        elif _set(body, '10047', {5: '1', 6: st[0], 7: st[1], 8: unq(r[3]), 9: unq(r[4]), 10: unq(r[5]),
                                   11: unq(r[6]), 12: unq(r[7])}, report, 'TK-IP gateway'):
            done.add('8220')
    r = one('8210')
    if r:
        key = tz_key(unq(r[1]), expert_root)
        if key is None:
            report['problems'].append('time zone %r not found in tz.dat; not applied' % unq(r[1]))
        else:
            line = '10046|0|0|0||1|%s' % key
            idx = [i for i, l in enumerate(body) if l.startswith('10046|')]
            if idx:
                body[idx[0]] = line
            else:
                at = next((i for i, l in enumerate(body) if l.startswith('10047|')), None)
                body.insert(at if at is not None else len(body), line)
            done.add('8210')
    # 14020 (name, one number) -> 1072 (running number, the number); the name is not compiled
    # (experiments.py calendar_14020). The template's own 14020 records are replaced.
    if '1072' in rec:
        body[:] = [l for l in body if not l.startswith('14020|')]
        nxt = max([int(l.split('|')[1]) for l in body if hs3_source.is_record(l) and l.split('|')[1].isdigit()] + [0]) + 1
        new = []
        for n, r in enumerate(sorted(rec['1072'], key=lambda r: int(r[1]) if r[1].isdigit() else 0), 1):
            new.append('14020|%d|Recovered entry %s|%s' % (nxt + n - 1, r[1], unq(r[2])))
        insert_by_code(body, new)
        report['reconstructed']['calendar_14020'] = len(new)
        report.setdefault('assumptions', []).append('14020: names are not compiled; neutral names written')
        done.add('1072')
    return done


# --------------------------------------------------------------------------- network requests

def network_lines(model, report, next_id, tables=None):
    """IP requests of the model (endpoint with send / receive segments) -> 22700 / 22701."""
    seg_type = (tables or DEFAULT_TABLES)['model_ip_segment']
    out = []
    for e in model['ip_requests']:
        if len(e['raw']) != 5 or e['raw'][4] != '500000':
            report['problems'].append('IP request %s: layout %r not seen before; left out' % (e['id'], '|'.join(e['raw'])[:60]))
            continue
        rid = str(next_id)
        next_id += 1
        host, port = e['host'], e['port']
        out.append('22700|%s|0|0|Recovered request %s|%s|%s|0||http://%s:%s/||0|||0|0||0|0' % (rid, e['id'], host, port, host, port))
        for g in e['segments']:
            typ = seg_type.get((g['direction'], g['kind']))
            if typ is None or any(t != '0' for t in g['tail']):
                report['problems'].append('IP request %s: segment %r not supported; left out' % (e['id'], '|'.join(g['raw'])[:60]))
                continue
            data = g['data'] or '0'
            if g['direction'] == 'send':
                out.append('22701|1|%s|0||%s|%s|0|0' % (rid, typ, data))
            else:
                out.append('22701|2|%s|0||%s|%s|0|0|0|0|0' % (rid, typ, data))
    return out


# --------------------------------------------------------------------------- QuadClient

QC = 'OPT/QUAD/'


def quad_inputs(files):
    get = lambda name: files.get(QC + name)
    client = get('CLIENT/CLIENT_PROJECT.XML')
    if client is None:
        return None
    plugins = {k.rsplit('/', 1)[1]: v for k, v in files.items() if k.startswith(QC + 'PLUGINS/PROJECT/')}
    # A design is selected when its folder holds CLIENT_DESIGN.XML; DESIGN_0 always holds the XAML icons and
    # components, also when design 0 is not selected (vendor sample project: designs 1 and 4).
    designs = sorted(int(m.group(1)) for k in files
                     for m in [re.match(QC + r'CLIENT/DESIGN_(\d+)/CLIENT_DESIGN\.XML$', k)] if m)
    users = get('SYSTEM/USER_STAMM.TXT')
    return {'client': client, 'plugin_xml': get('CLIENT/QUAD_PLUGIN.XML'), 'plugins': plugins,
            'designs': sorted(set(designs)) or [0], 'users': users.decode('latin-1') if users else ''}


def quad_tags(files):
    """tag (source object ID) -> runtime object ID, from the translation register trans_ko.txt."""
    data = files.get(QC + 'SYSTEM/TRANS_KO.TXT')
    out = {}
    if not data:
        return out
    for line in data.decode('latin-1').splitlines():
        parts = line.strip().split('|')
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            out[parts[0]] = parts[1]
    return out


def quad_source_ids(files, register):
    """runtime ID -> original source ID from a QuadClient translation register (TRANS_SEQUENZ, TRANS_ARCH,
    TRANS_MSG: 'source ID|runtime ID'). The QuadClient configuration refers to sequences and archives by source ID,
    so these IDs are kept where they are free."""
    data = files.get(QC + 'SYSTEM/%s.TXT' % register)
    out = {}
    for line in (data or b'').decode('latin-1').splitlines():
        parts = line.strip().split('|')
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            out.setdefault(parts[1], parts[0])
    return out


class SourceIds:
    """Source IDs for records of one family: the original ID when a register names it and it is free, else the
    next free ID from a block of 10000."""

    def __init__(self, first_id, taken, preferred=None):
        self.next_id, self.taken, self.preferred = first_id, taken, preferred or {}
        self.kept = 0

    def get(self, runtime_id):
        want = self.preferred.get(str(runtime_id))
        if want and int(want) not in self.taken:
            self.taken.add(int(want))
            self.kept += 1
            return want
        while self.next_id in self.taken:
            self.next_id += 1
        self.taken.add(self.next_id)
        return str(self.next_id)


def quad_labels(client_xml):
    """tag -> 'device caption [slot]' for readable object names."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(client_xml.decode('utf-8-sig'))
    out = {}
    for d in root.findall('./devices/device'):
        for c in d.findall('connect'):
            if c.get('tag'):
                out.setdefault(c.get('tag'), '%s [%s]' % (d.get('txt', ''), c.get('slot')))
    return out


def placeholder_lines(missing, client_xml, object_lines, objects):
    """Internal objects for QuadClient tags the program never contained. The datatype is copied from an object
    connected to the same template slot elsewhere in the project, if there is one."""
    import xml.etree.ElementTree as ET
    if not missing:
        return []
    root = ET.fromstring(client_xml.decode('utf-8-sig'))
    stype = {l.split('|')[1]: l.split('|')[3] for l in object_lines}
    slot_type = {}
    tag_slot = {}
    for d in root.findall('./devices/device'):
        tpl = d.get('template', '').split('_')[0]
        for c in d.findall('connect'):
            t = c.get('tag')
            if not t:
                continue
            tag_slot[t] = (tpl, c.get('slot'))
            if t in stype:
                slot_type.setdefault((tpl, c.get('slot')), stype[t])
    out = []
    existing = {l.split('|')[1] for l in object_lines}
    for tag in missing:
        if tag in existing or tag in objects.kind_of_src:
            raise GenerateError('placeholder for QuadClient tag %s would duplicate an existing object ID' % tag)
        typ = slot_type.get(tag_slot.get(tag), '0')
        rtype = objects.type_to_rt[int(typ)]
        lo, hi, step = {1: ('0', '1', '0'), 2: ('0', '100', '0'), 4: ('-671088', '670760', '0'),
                        10: ('0', '255', '0'), 14: ('0', '2147483647', '0'), 16: ('0', '15', '0')}.get(rtype, ('0', '1', '0'))
        out.append('|'.join(['11001', tag, 'Recovered internal\\Placeholder for QuadClient tag %s' % tag, typ,
                             '' if rtype == 22 else '0', lo, hi, step, '', 'COBJ' + tag, 'COBJ' + tag, '', '', '1', '',
                             '0', '0', '0', '0', '0', '0', '0', '0']))
        objects.kind_of_src[tag] = '11001'
    return out


# --------------------------------------------------------------------------- project

def list_lines(model, objects, report, ids):
    """Lists (QuadClient: sequences) of the model -> source 19001 (list) / 19002 (entry: object + value). The pairing
    is one to one in the vendor sample project; the list names are not compiled, so neutral names are written.
    ids: SourceIds (original IDs from TRANS_SEQUENZ where free)."""
    lines = []
    for lst in model['lists']:
        lid = ids.get(lst['id'])
        lines.append('19001|%s|Recovered lists\\List %s|0' % (lid, lst['id']))
        lst['_source_id'] = lid
    entries = sorted(((lst, e) for lst in model['lists'] for e in lst['entries']), key=lambda le: le[1]['seq'])
    for lst, e in entries:
        c = e.get('command')
        if c is not None:
            if c['action'] != 'ip_send':
                report['problems'].append('list %s: entry command %s is not supported; left out'
                                          % (lst['id'], '|'.join(c['raw'])))
                continue
            # entry type 11 names the IP telegram in field 8 (Gira demo project, experiments.py ip_telegram)
            lines.append('19002|%s|0|11|%s|0|0|0|%s|0' % (lst['_source_id'], e['index'],
                                                          ARCHIVE_REF % ('ip_send', c['telegram'], '')))
            continue
        sid = objects.src_of_rt.get(e['object'])
        if sid is None:
            report['problems'].append('list %s refers to object %s, which is not reconstructed' % (lst['id'], e['object']))
            continue
        lines.append('19002|%s|0|0|%s|0|0|%s|0|%s|1' % (lst['_source_id'], e['index'], sid, e['value']))
    return lines


def ip_telegram_lines(model, objects, report, first_id):
    """IP telegrams of the model -> source records (experiments.py ip_telegram, a Gira demo project):
    to send 8140|n|"ip"|port|f6+1|0 -> 22500|id|0|0|name|0|f6|ip|port|0, parts 8141|n|type|text|object|flag ->
    22501|1|id|0||type|text-or-decimals|object|flag (runtime type 1 text = source 2, 2 object value = 4 with its
    number format, 3 = 5 with format "B"); to receive 8150|n|port|f7+1|"net"|"mask"|""|0 -> 22000|id|0|0|name|0|
    f6|f7|port|net|mask|||0 (f6 = 1 compiles an extra 8153|n|""), parts 8151|n|type|text|object|f5..f8 -> 22004|2|id|
    0||type|text|object|f5..f8 (runtime 1 text = source 2, 4 object = 4).
    The runtime number of a telegram is its line position among the header and part lines together; telegrams are
    written as the input numbers them: each followed by its parts when the numbers grow by 1 + parts (the demo
    project's layout), headers first when they are dense. Names are not compiled; neutral names are written.
    Returns (lines, {runtime number: source ID} of telegrams to send, handled codes)."""
    lines, refs, done = [], {}, set()
    nid = [first_id]

    def new_id():
        nid[0] += 1
        return str(nid[0])

    def obj(rid, what):
        sid = objects.src_of_rt.get(rid)
        if sid is None:
            report['problems'].append('%s refers to object %s, which is not reconstructed' % (what, rid))
        return sid

    receive_extra = {fields(l)[1] for l in model.get('records', []) if l.startswith('8153|')}
    for key, head_code, part_code in (('ip_send', '22500', '22501'), ('ip_receive', '22000', '22004')):
        tels = model.get(key) or []
        if not tels:
            continue
        nums = [int(t['id']) for t in tels]
        dense = nums == list(range(1, len(tels) + 1))
        cumulative, n = [], 1
        for t in tels:
            cumulative.append(n)
            n += 1 + len(t['parts'])
        if not dense and nums != cumulative:
            report['problems'].append('IP telegrams (%s): runtime numbers %s follow neither layout; written each with '
                                      'its parts, so the compiled numbers may differ' % (head_code, nums[:10]))
        heads, parts = [], []
        for t in tels:
            f = t['fields']
            sid = new_id()
            what = 'IP telegram %s %s' % ('to send' if key == 'ip_send' else 'to receive', t['id'])
            mine = []
            if key == 'ip_send':
                refs[t['id']] = sid
                if len(f) < 6 or f[5] != '0' or not f[4].isdigit() or int(f[4]) < 1:
                    report['problems'].append('%s: header %s has an unknown form' % (what, '|'.join(f)))
                    continue
                head = '22500|%s|0|0|Recovered IP telegram %s|0|%d|%s|%s|0' % (sid, t['id'], int(f[4]) - 1,
                                                                              unq(f[2]), f[3])
                for p in t['parts']:
                    flag = p[5] if len(p) > 5 else '0'
                    if p[2] == '1':
                        mine.append('22501|1|%s|0||2|%s|0|%s' % (sid, unq(p[3]), flag))
                    elif p[2] in ('2', '3'):
                        o = obj(p[4], what)
                        if o is None:
                            continue
                        if p[2] == '2':
                            mine.append('22501|1|%s|0||4|%s|%s|%s' % (sid, decimals(unq(p[3]), report, what), o, flag))
                        elif unq(p[3]) == 'B':
                            mine.append('22501|1|%s|0||5|0|%s|%s' % (sid, o, flag))
                        else:
                            report['problems'].append('%s: part %s has an unknown format' % (what, '|'.join(p)))
                    else:
                        report['problems'].append('%s: part %s has an unknown type' % (what, '|'.join(p)))
            else:
                if len(f) < 8 or not f[3].isdigit() or int(f[3]) < 1 or unq(f[6]) != '' or f[7] != '0':
                    report['problems'].append('%s: header %s has an unknown form' % (what, '|'.join(f)))
                    continue
                head = '22000|%s|0|0|Recovered IP receive %s|0|%s|%d|%s|%s|%s|||0' % (
                    sid, t['id'], '1' if t['id'] in receive_extra else '0', int(f[3]) - 1, f[2], unq(f[4]), unq(f[5]))
                for p in t['parts']:
                    tail = '|'.join((p + ['0'] * 9)[5:9])
                    if p[2] == '1':
                        mine.append('22004|2|%s|0||2|%s|0|%s' % (sid, unq(p[3]), tail))
                    elif p[2] == '4':
                        o = obj(p[4], what)
                        if o is not None:
                            mine.append('22004|2|%s|0||4|0|%s|%s' % (sid, o, tail))
                    else:
                        report['problems'].append('%s: part %s has an unknown type' % (what, '|'.join(p)))
            if dense:
                heads.append(head)
                parts += mine
            else:
                heads += [head] + mine
        lines += heads + parts
        done |= {'8140', '8141'} if key == 'ip_send' else {'8150', '8151', '8153'}
    report['reconstructed']['ip_telegrams'] = sum(1 for l in lines if l.startswith(('22500|', '22000|')))
    return lines, refs, done


def decimals(fmt, report, what):
    """Runtime number format ("%.0f", "%0.1f") -> source number of decimals."""
    m = re.match(r'^%0?\.(\d+)f$', fmt)
    if not m:
        report['problems'].append('%s: number format %r unknown; 0 decimals written' % (what, fmt))
        return '0'
    return m.group(1)


def archive_lines(model, objects, report, first_id, base_body, taken=None, files=None, refs=None):
    """Archives of the model -> source records (pairs from the vendor sample project): data archives -> 16200 /
    16201, message archives -> 16300 / 16301, status list entries -> 16401 (in the template's status list 16400).
    Archive names are not compiled; neutral names are written. Returns (lines, handled runtime codes)."""
    lines, done = [], set()
    obj = objects.src_of_rt

    def src_obj(rid, what):
        sid = obj.get(rid)
        if sid is None:
            report['problems'].append('%s refers to object %s, which is not reconstructed' % (what, rid))
        return sid

    taken = taken if taken is not None else set()
    files = files or {}
    alloc = SourceIds(first_id, taken, quad_source_ids(files, 'TRANS_ARCH'))
    refs = refs if refs is not None else {}
    refs.update(archives={}, message_archives={}, messages={})
    ids = refs['archives']
    for a in model['archives']:
        ids[a['id']] = alloc.get(a['id'])
        lines.append('16200|%s|Recovered archive %s|%s|%s|1|%s|%s' % ((ids[a['id']], a['id']) + tuple(a['parameters'])))
    members = sorted(((a['id'], m) for a in model['archives'] for m in a['members']), key=lambda am: am[1]['seq'])
    for aid, m in members:
        sid = src_obj(m['object'], 'archive %s' % aid)
        if sid:
            lines.append('16201|0|%s|%s|%s|%s|%s|%s' % (ids[aid], m['name'], sid,
                                                       decimals(m['format'], report, 'archive %s' % aid),
                                                       m['parameter'], m['flag']))
    malloc = SourceIds(alloc.next_id, taken, quad_source_ids(files, 'TRANS_MSG'))
    ids = refs['message_archives']
    for a in model['message_archives']:
        ids[a['id']] = malloc.get(a['id'])
        lines.append('16300|%s|Recovered message archive %s|%s|%s' % ((ids[a['id']], a['id']) + tuple(a['parameters'])))
    messages = sorted(((a['id'], m) for a in model['message_archives'] for m in a['messages']),
                      key=lambda am: am[1]['seq'])
    for aid, m in messages:
        mid = malloc.get(None)
        refs['messages'][(aid, m.get('number'))] = mid
        lines.append('16301|%s|%s|%s|%s|%s|%s|%s' % ((mid, ids[aid]) + tuple(m['texts']) + tuple(m['parameters'])))
    done |= {'4100', '4101', '4121', '4122'}
    # cameras 15000 -> 1040, camera archives 16100 -> 8024 (experiments.py cameras): names are not compiled; the
    # camera mode is stored one higher; source field 8 is not compiled (runtime field 7 is written there as found);
    # user data are compiled when field 13 is 1. A camera keeps the source ID its key "CAM<ID>" names, a camera
    # archive the one TRANS_CAMARCH or its key "CAMA<ID>" names, when free.
    def key_ids(pairs, prefix):
        return {rid: k.group(1) for rid, key in pairs for k in [re.match(prefix + r'(\d+)$', key)] if k}
    calloc = SourceIds(malloc.next_id, taken, key_ids(((c['id'], c['key']) for c in model.get('cameras', [])), 'CAM'))
    refs['cameras'], refs['camera_archives'] = {}, {}
    for c in model.get('cameras', []):
        if not c['mode'].isdigit() or int(c['mode']) < 1:
            report['problems'].append('camera %s: mode %s has no known source value; left out' % (c['id'], c['mode']))
            continue
        sid = refs['cameras'][c['id']] = calloc.get(c['id'])
        auth = '1' if c['user'] or c['password'] else '0'
        lines.append('15000|%s|Recovered camera %s|%s|%s|%d|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s' % (
            sid, c['id'], c['host'], c['path'], int(c['mode']) - 1, c['flag'], c['key'], c['parameter'],
            c['width'], c['height'], c['quality'], c['interval'], auth, c['user'], c['password']))
    pref = key_ids(((a['id'], a['keys'][0]) for a in model.get('camera_archives', [])), 'CAMA')
    pref.update(quad_source_ids(files, 'TRANS_CAMARCH'))
    aalloc = SourceIds(calloc.next_id, taken, pref)
    for a in model.get('camera_archives', []):
        cam = refs['cameras'].get(a['camera'])
        if cam is None:
            report['problems'].append('camera archive %s refers to camera %s, which is not reconstructed; left out'
                                      % (a['id'], a['camera']))
            continue
        sid = refs['camera_archives'][a['id']] = aalloc.get(a['id'])
        lines.append('16100|%s|Recovered camera archive %s|%s|%s|%s|%s|%s|%s|%s|%s' % (
            (sid, a['id'], cam) + tuple(a['parameters']) + tuple(a['keys']) + (a['number'], a['size'])))
    if model.get('cameras') or model.get('camera_archives'):
        done |= {'1040', '8024'}
    lists = [f for f in hs3_source.records(base_body, '16400')]
    heads = model['status_lists']
    if heads and len(lists) == len(heads) == 1:
        for e in heads[0]['entries']:
            sid = src_obj(e['object'], 'status list entry %s' % e['name'])
            if sid:
                lines.append('16401|0|%s|%s|%s|%s|%s' % (lists[0][1], e['name'], sid,
                                                         decimals(e['format'], report, 'status list'), e['parameter']))
        done |= {'4110', '4111'}
    elif heads:
        report['problems'].append('%d status lists in the input, %d in the template; status lists kept from the '
                                  'template' % (len(heads), len(lists)))
    report.setdefault('reconstructed', {}).setdefault('source_ids_kept', {}).update(
        {'archives': alloc.kept, 'message_archives': malloc.kept, 'cameras': calloc.kept,
         'camera_archives': aalloc.kept})
    return lines, done


ARCHIVE_REF = '@archive:%s:%s:%s@'             # action, runtime archive ID, message number


def resolve_archive_refs(lines, refs, report):
    """Archive commands written by Logic -> final 20200 lines with source IDs: data archive '<16200>|0|0', message
    '<16300>|1|<16301>'. refs from archive_lines; an unresolved reference drops the command (reported)."""
    out = []
    for line in lines:
        m = re.search(r'@archive:(\w+):(\w*):(\w*)@', line)
        if not m:
            out.append(line)
            continue
        action, rid, number = m.groups()
        if action == 'data_archive' and rid in refs['archives']:
            out.append(line.replace(m.group(0), '%s|0|0' % refs['archives'][rid]))
        elif action == 'camera_archive' and rid in refs.get('camera_archives', {}):
            out.append(line.replace(m.group(0), refs['camera_archives'][rid]))
        elif action == 'ip_send' and rid in refs.get('ip_telegrams', {}):
            out.append(line.replace(m.group(0), refs['ip_telegrams'][rid]))
        elif action == 'run_list' and rid in refs.get('lists', {}):
            out.append(line.replace(m.group(0), refs['lists'][rid]))
        elif action == 'message_archive' and (rid, number) in refs.get('messages', {}):
            out.append(line.replace(m.group(0), '%s|1|%s' % (refs['message_archives'][rid], refs['messages'][(rid, number)])))
        else:
            report['problems'].append('command on %s %s%s refers to a target that is not reconstructed; left out'
                                      % (action.replace('_', ' '), rid, (' message ' + number) if number else ''))
    return out


def insert_after_code(body, lines):
    """Insert source lines as one block, in their own order, before the first body record with a higher record code
    than the block's first line (lines of several codes whose order matters, e.g. telegram headers and parts)."""
    if not lines:
        return
    code = int(lines[0].split('|', 1)[0])
    at = next((i for i, l in enumerate(body) if hs3_source.is_record(l) and int(l.split('|', 1)[0]) > code), len(body))
    body[at:at] = lines


def insert_by_code(body, lines):
    """Insert source lines before the first body record with a higher record code (the file is ordered by code)."""
    for line in lines:
        code = int(line.split('|', 1)[0])
        at = next((i for i, l in enumerate(body) if hs3_source.is_record(l) and int(l.split('|', 1)[0]) > code), len(body))
        body.insert(at, line)


def text_settings(body, records, report):
    """Language-dependent texts: 8122 (day names, filter texts, ...) -> 10038, 8073 (refresh rates) -> 10023
    (fields 6 and 7 swapped). Returns the runtime codes handled."""
    done = set()
    texts = [fields(l) for l in records if l.startswith('8122|')]
    # by position: the runtime numbers have gaps (35 records numbered up to 36 in Expert 4.4)
    if texts and _set(body, '10038', {2 + k: unq(f[2]) for k, f in enumerate(texts)}, report, 'texts 8122'):
        done.add('8122')
    rates = [fields(l) for l in records if l.startswith('8073|')]
    if rates:
        rows = []
        for f in rates:
            v = [unq(x) for x in f[2:]]
            if len(v) < 10 or any('|' in x for x in v):
                report['problems'].append('refresh rate %s has an unknown form; template rates kept' % f[1])
                return done
            v[8], v[9] = v[9], v[8]
            rows.append('10023|0|' + '|'.join(v))
        at = [i for i, l in enumerate(body) if l.startswith('10023|')]
        if at:
            body[at[0]:at[-1] + 1] = rows
            done.add('8073')
    return done


def design_title(hsc, design, title):
    """client.hsc bytes with the title of the design's header line ("1|<design>|<title>|...") set to title."""
    enc = title.encode('cp1252', 'replace')
    out = []
    for line in hsc.split(b'\r\n'):
        f = line.split(b'|')
        if len(f) > 2 and f[0] == b'1' and f[1].decode('cp1252', 'replace') == design:
            f[2] = enc
            line = b'|'.join(f)
        out.append(line)
    return b'\r\n'.join(out)


def unpack_design_icons(design_dir, report):
    """Unpack an installed design's ico.zip into ico/, as Expert 4.13 does when it adds a design.

    Expert 4.13 ships each design's icons as ico.zip; its projects hold them unpacked in ico/ and
    hold no ico.zip.  Icons already in ico/ are kept.  A 4.4 design has no ico.zip: nothing changes.
    """
    zpath = pathlib.Path(design_dir) / 'ico.zip'
    if not zpath.is_file():
        return 0
    ico = pathlib.Path(design_dir) / 'ico'
    ico.mkdir(exist_ok=True)
    added = 0
    with zipfile.ZipFile(zpath) as z:
        for info in z.infolist():
            name = info.filename.replace('\\', '/').split('/')[-1]
            if info.is_dir() or not name or (ico / name).exists():
                continue
            (ico / name).write_bytes(z.read(info))
            added += 1
    zpath.unlink()
    report.setdefault('assumptions', []).append(
        'design icons unpacked from ico.zip into ico/ (%d added), as Expert 4.13 does' % added)
    return added


def design_images(used, files, ico, report):
    """Images of the design that the generated project folder needs: {file name: bytes}."""
    # images come from the input when the installed design lacks them or holds another version: Expert copies a
    # design image byte for byte into the HST (the design folder is in the files)
    have = {f.name.upper(): (f.name, f.read_bytes) for f in ico.iterdir()} if ico.is_dir() else {}
    zpath = ico.parent / 'ico.zip'          # Expert 4.13 ships a design's icons packed
    if zpath.is_file():
        z = zipfile.ZipFile(zpath)
        for info in z.infolist():
            base = info.filename.replace('\\', '/').split('/')[-1]
            if base and not info.is_dir():
                have.setdefault(base.upper(), (base, lambda i=info, zz=z: zz.read(i)))
    extra = {}
    replaced = 0
    for code, path in used.items():
        name = path.rsplit('/', 1)[-1]
        data = next((v for k, v in files.items() if k.upper() == path.upper()), None)
        installed = have.get(name.upper())
        if installed is None:
            if data is None:
                report['problems'].append('design: image %s is neither installed nor in the input' % path)
            else:
                extra[name] = data
        elif data is not None and installed[1]() != data:
            extra[installed[0]] = data      # the installed file's own spelling, so no second copy appears
            replaced += 1
    if replaced:
        report['reconstructed']['design_images_from_input'] = replaced
    return extra


# Runtime 4005 position -> slot index in source 10002 (fields after "10002|0|"), Expert 4.4. Measured on the blank
# 4.4 project's own system objects (every slot filled) and on the vendor sample pair; slot 27 is not compiled.
STATUS_SLOT_OF_4005 = [0, 1, 2, 3, 4, 6, 5, 8, 7, 10, 9, 12, 11, 14, 13, 16, 15, 18, 22, 24, 26, 17, 21, 23, 25, 20, 19,
                       28, 29, 30, 32, 31, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42]


def status_slot_line(template, slots, src_of_rt, existing, report):
    """Source 10002 (status slots of "Status/Steuerung") from runtime 4005: the template's line with every compiled
    slot set to the source ID of the runtime object 4005 names. An empty slot (0) keeps the template's value when
    that names no generated object (it compiles to 0 as well), else it becomes 0; trailing empty slots are left out
    as Expert does."""
    f = template.split('|')
    head, v = f[:2], f[2:]
    v += [''] * (len(STATUS_SLOT_OF_4005) + 1 - len(v))
    filled = set()
    for p, rt in enumerate(slots[:len(STATUS_SLOT_OF_4005)]):
        k = STATUS_SLOT_OF_4005[p]
        if rt not in ('', '0'):
            if rt in src_of_rt:
                v[k] = src_of_rt[rt]
                filled.add(k)
            else:
                report['problems'].append('status slot %d names runtime object %s, which was not rebuilt' % (p + 1, rt))
        elif v[k] in existing:
            v[k] = '0'
    compiled = set(STATUS_SLOT_OF_4005)
    while v and len(v) - 1 not in filled and (v[-1] in ('', '0') or (v[-1] not in existing and len(v) - 1 in compiled)):
        v.pop()
    report['reconstructed']['status_slots'] = sum(1 for x in slots if x not in ('', '0'))
    return '|'.join(head + [x if x != '' else '0' for x in v])


def apply_design(body, records, files, report, expert_root, first_id, objects, design_dirs=()):
    """Rebuild the visualisation design from the runtime (see visu_design.py). Returns (body, handled codes,
    (installed design folder, design name, extra image files) or None)."""
    if not any(l.startswith('8012|') for l in records):
        # no design compiled: the template's design records would add a design the original does not have
        before = len(body)
        body = [l for l in body if l.split('|', 1)[0] not in visu_design.DESIGN_RECORDS]
        report['assumptions'].append('the input has no visualisation design (no 8012); the template design was '
                                     'removed (%d records)' % (before - len(body)))
        return body, set(), None
    det = visu_design.detect(records, expert_root, design_dirs) if expert_root else None
    if det is None:
        if any(l.startswith('8012|') for l in records):
            report['problems'].append('design: no Expert installation given (--expert); template design kept')
        return body, set(), None
    design, title, lang, lang_name, hsc = det
    if hsc is None:
        report['problems'].append('design %s (%s) is not installed in this Expert version and was not supplied; '
                                  'template design kept. Supply its folder with --design-dir (prg_to_hs3.py --needs '
                                  'lists what the input needs)' % (design, title))
        return body, set(), None
    supplied = not inside(hsc, expert_root)
    lines, used, maps = visu_design.design_lines(records, design, hsc, first_id, report)
    pages, backgrounds, page_ids = visu_design.qc_pages(records, design, maps, objects.src_of_rt,
                                                        maps['next_id'] + 1000, report)
    drop = set(visu_design.DESIGN_RECORDS) | ({'18001', '18002', '18004', '18005', '18101'} if page_ids else set())
    body = [l for l in body if l.split('|', 1)[0] not in drop]
    if page_ids:
        # users start on the first reconstructed page instead of the template's
        body = ['|'.join(f[:31] + [page_ids[0]] + f[32:]) if f[0] == '13001' and len(f) > 31 else l
                for l, f in ((l, l.split('|')) for l in body)]
        report['reconstructed']['visu_pages'] = len(page_ids)
    insert_by_code(body, lines + pages)
    _set(body, '10009', {6: lang_name}, report, 'project language')
    report['reconstructed']['design'] = {'name': design, 'language': lang,
                                         'source': 'supplied' if supplied else 'installed'}
    extra = design_images(used, files, pathlib.Path(hsc).parent / 'ico', report)
    # Expert compiles the design title (8012) from the project's own client.hsc, which may be older than the
    # installed one; the compiled title is written back into the copy
    hsc_bytes = pathlib.Path(hsc).read_bytes()
    patched = design_title(hsc_bytes, design, title)
    if patched != hsc_bytes:
        extra['client.hsc'] = patched
        report['reconstructed']['design_title_from_input'] = True
    for code, path in backgrounds.items():
        data = next((v for k, v in files.items() if k.upper() == path.upper()), None)
        if data is None:
            report['problems'].append('visu background %s is not in the input' % path)
        else:
            extra['visubg/' + path.rsplit('/', 1)[-1]] = data
    handled = {'8012', '8015', '8016', '8018', '8019', '8021', '8040', '8041', '8044', '8074', '8043', '8065'}
    if page_ids:
        handled |= {'8035', '8036', '8038', '8022'}
    return body, handled, (pathlib.Path(hsc).parent, design, extra)


def net_next_id(net, logic):
    used = [int(l.split('|')[1]) for l in net if l.split('|')[1].isdigit()]
    return max(used + [logic.next_id + 10000]) + 1000


def supplied_modules(hsl_dirs):
    """{module ID: {'path', 'name', 'rows'}} of the logic module files the user supplied (--hsl-dir): files named
    <ID>_<name>.hsl, as Expert names them in hs_logic and in its logic folder."""
    out = {}
    for d in hsl_dirs or ():
        for f in sorted(pathlib.Path(d).glob('*.hsl')) + sorted(pathlib.Path(d).glob('*.HSL')):
            mid = f.name.split('_', 1)[0]
            if mid.isdigit() and mid not in out:
                mod = logic_library.parse_hsl(mid, f.read_bytes().decode('latin-1'), f.name)
                out[mid] = {'path': f, 'name': mod['name'], 'rows': mod['rows']}
    return out


def open_catalogue(catalogue='default'):
    """'default': the shipped catalogue/catalogue.json (None when absent); None or 'none': no catalogue; a path;
    or a catalogue_lookup.Catalogue."""
    if catalogue is None or catalogue == 'none':
        return None
    if isinstance(catalogue, catalogue_lookup.Catalogue):
        return catalogue
    return catalogue_lookup.load(None if catalogue == 'default' else catalogue)


def plugins_folder(templates_dir):
    """quad/plugins/data next to quad/templates/data."""
    if not templates_dir:
        return None
    p = pathlib.Path(templates_dir).parent.parent / 'plugins' / 'data'
    return p if p.is_dir() else None


def requirements(source, expert_root=None, design_dirs=(), hsl_dirs=(), templates_dir=None, catalogue='default',
                 loaded=None):
    """What the input needs from outside before it is converted: its visualisation design (8012) and the logic
    modules it uses (6001) that this Expert installation does not hold. Each item says whether it is installed,
    supplied (design_dirs / hsl_dirs) or missing; a missing one can be supplied, otherwise the generator rebuilds
    what the input allows (logic module: a candidate from the compiled definition; design: the template design).
    With a catalogue (catalogue/catalogue.json, shipped) every item is also classified (catalogue_lookup.CLASSES)
    and the QuadClient templates and plug-ins are added; 'checklist' lists the source files to supply.
    loaded: (records, files) of the input when already read (an interactive rescan does not decode again)."""
    records, files = loaded if loaded is not None else load_source(source)[:2]
    cat = open_catalogue(catalogue)
    out = {'tool': TOOL, 'tool_version': TOOL_VERSION, 'design': None, 'logic_modules': []}
    import versions
    det = versions.detect(records, files)
    expect = catalogue_lookup.expected_index(cat, det)
    head = next((fields(l) for l in records if l.startswith('8012|')), None)
    if head is not None:
        design, title = unq(head[2]), unq(head[3])
        det_d = visu_design.detect(records, expert_root, design_dirs) if expert_root else None
        own = visu_design.supplied_design(design, design_dirs) if not expert_root else None
        hsc = det_d[4] if det_d else own
        state = 'unknown (no --expert)' if not expert_root else 'missing' if hsc is None else \
            'installed' if inside(hsc, expert_root) else 'supplied'
        prefix = design.upper() + '/'
        out['design'] = {'name': design, 'title': title, 'state': state,
                         'client_hsc': str(hsc) if state == 'supplied' else None,
                         'images_in_input': sum(1 for k in files if k.upper().startswith(prefix)),
                         'ask': None if state in ('installed', 'supplied') else
                         'supply the design folder "%s" (with client.hsc, ico/ and visubg/), e.g. from the original '
                         'project folder or another Expert installation: --design-dir FOLDER' % design}
        out['design'].update(catalogue_lookup.classify_design(design, cat, hsc, state == 'supplied' or own is not None,
                                                              expect))
        if hsc is None and not expert_root:
            if out['design']['class'] == catalogue_lookup.STANDARD_MISSING_LOCALLY:
                out['design'].update({'class': catalogue_lookup.MANUAL_REVIEW,
                                      'reason': out['design']['reason'].replace('not available locally',
                                                                                'no installation checked (--expert)')})
    instances = {}
    for l in records:
        if l.startswith('6001|'):
            f = fields(l)
            instances.setdefault(f[2], []).append(int(f[1]))
    used = sorted({m for m, ids in instances.items() if any(i < project_model.GENERATED_MIN for i in ids)}, key=int)
    library = logic_library.build(expert_root) if expert_root else {}
    states = logic_library.check(records, library) if expert_root else {}
    defs = logic_library.runtime_modules(records)
    user = supplied_modules(hsl_dirs)
    local_raw = catalogue_lookup.installation_raw_fingerprints(expert_root) if cat and expert_root else {}
    resolved = {}
    for m in used:
        st = states.get(m, 'unknown (no --expert)' if not expert_root else 'missing')
        row = defs.get(m, [''])[0].split('|')
        item = {'module': m, 'state': st, 'inputs': int(row[2]) if len(row) > 3 and row[2].isdigit() else None,
                'outputs': int(row[3]) if len(row) > 3 and row[3].isdigit() else None,
                'defined_in_input': m in defs}
        if m in user:
            item['supplied'] = user[m]['path'].name
            item['supplied_matches_input'] = m in defs and [logic_library.norm(r) for r in user[m]['rows']] == \
                [logic_library.norm(r) for r in defs[m]]
        if st in ('missing', 'differs') and m not in user:
            item['ask'] = ('supply %s_<name>.hsl (logic module %s, %s inputs, %s outputs): --hsl-dir FOLDER; '
                           'otherwise %s' % (m, m, item['inputs'], item['outputs'],
                                             'a candidate is rebuilt from the input' if st == 'missing' else
                                             'Expert compiles its own, different version'))
        sup = {'name': user[m]['path'].name, 'matches_input': item['supplied_matches_input'],
               'raw': catalogue_lookup.file_raw_fingerprints(user[m]['path']).get(m) if cat else None} \
            if m in user else None
        item.update(catalogue_lookup.classify_module(m, defs.get(m), cat, st if expert_root else None,
                                                     library.get(m, {}).get('rows'), sup, False, expect,
                                                     local_raw.get(m)))
        if item.get('recognised_by'):
            resolved[m] = cat.module_raw_match(m, local_raw.get(m) if 'installed' in item['recognised_by']
                                               else sup and sup['raw'])
        item['instances'] = len(instances[m])
        out['logic_modules'].append(item)
    out['generated_logic_modules'] = [{'module': m, 'class': catalogue_lookup.GENERATED, 'instances': len(ids)}
                                      for m, ids in sorted(instances.items(), key=lambda kv: int(kv[0]))
                                      if m not in used]
    templates_dir = templates_dir or find_templates(expert_root)
    folders = {'template': templates_dir, 'plugin': plugins_folder(templates_dir)}
    out['quadclient_templates'], out['quadclient_plugins'] = [], []
    for (kind, pid), use in sorted(catalogue_lookup.project_packages(files).items()):
        local = catalogue_lookup.local_package(folders[kind], pid)
        item = {'id': pid, 'used_by': '%d %s' % (use.get('devices', use.get('instances', 0)),
                                                 'device(s)' if kind == 'template' else 'instance(s)')}
        item.update(catalogue_lookup.classify_package(kind, pid, use, cat, local, expect))
        if folders[kind] is None and item['class'] == catalogue_lookup.STANDARD_MISSING_LOCALLY:
            item['class'] = catalogue_lookup.MANUAL_REVIEW
            item['reason'] += ' (no template folder checked: --expert or --templates)'
        out['quadclient_%ss' % kind].append(item)
    out['expert_version'] = {'firmware': det['firmware'], 'recommended': det['recommended'],
                             'catalogue_evidence': catalogue_lookup.version_evidence(cat, records, resolved)}
    out['catalogue'] = None if cat is None else {
        'versions': cat.versions, 'complete': cat.complete,
        'expected_version': cat.versions[expect] if expect is not None else None}
    out['asks'] = ([out['design']['ask']] if out['design'] and out['design']['ask'] else []) + \
        [i['ask'] for i in out['logic_modules'] if i.get('ask')]
    out['checklist'] = catalogue_lookup.checklist(out)
    return out


def needs_text(need):
    """requirements() for a person: the checklist of source files to supply first (with a catalogue), then one line
    per item and what to supply."""
    out = []
    if need.get('checklist') is not None:
        out.append(catalogue_lookup.checklist_text(need['checklist']))
        ev = (need.get('expert_version') or {})
        line = 'Expert version: firmware %s, recommended %s' % (ev.get('firmware') or 'not named',
                                                                ev.get('recommended') or 'unknown')
        cev = ev.get('catalogue_evidence')
        if cev:
            if cev['consistent_with']:
                line += '; logic definitions consistent with catalogued %s' % ', '.join(cev['consistent_with'])
            elif cev['best_match']:
                line += ('; logic definitions match no catalogued version fully, best %s'
                         % ', '.join(cev['best_match']))
            else:
                line += '; no logic definition matches a catalogued version'
            line += ' (supplementary evidence)'
        if need.get('catalogue') is None:
            line += '; no catalogue loaded'
        elif not need['catalogue']['complete']:
            line += '; the catalogue is not verified complete'
        out += [line, '']
    d = need['design']
    out.append('design: %s' % ('none compiled' if d is None else '%s "%s": %s (%d image(s) in the input)'
                               % (d['name'], d['title'], d['state'], d['images_in_input'])))
    for m in need['logic_modules']:
        extra = ''
        if 'supplied' in m:
            extra = ', supplied %s (%s the input)' % (m['supplied'], 'matches' if m['supplied_matches_input']
                                                     else 'DIFFERS from')
        out.append('logic module %s (%s inputs, %s outputs): %s%s' % (m['module'], m['inputs'], m['outputs'],
                                                                     m['state'], extra))
    if need['asks']:
        out.append('')
        out.append('to supply before converting (optional; without it the generator rebuilds what it can):')
        out += ['  - ' + a for a in need['asks']]
    else:
        out.append('nothing to supply')
    return '\n'.join(out)


DECISIONS = ('continue', 'experimental', 'cancel')


def folder_kind(folder):
    """What a folder the user supplies holds: 'hsl' (logic module files), 'design' (client.hsc, itself or one level
    down), 'templates' (quad/templates/data: */interface.xml) or None."""
    f = pathlib.Path(folder)
    if not f.is_dir():
        return None
    if any(f.glob('*.hsl')) or any(f.glob('*.HSL')):
        return 'hsl'
    if (f / 'client.hsc').is_file() or any(f.glob('*/client.hsc')):
        return 'design'
    if any(f.glob('*/interface.xml')):
        return 'templates'
    return None


def resolve_dependencies(source, expert_root=None, design_dirs=(), hsl_dirs=(), templates_dir=None,
                         catalogue='default', decisions=None, ask=input, say=print):
    """The interactive dependency step, before anything is generated: the checklist of source files, then until
    the user decides: supply a folder (then rescan), rescan, continue with the documented limitations,
    experimental reconstruction, or cancel. The input is read once; a rescan only reads the supplied folders and
    the installation again. A supplied file that defines a module differently from the input is used only when
    the user accepts it; a module the local installation holds in another version is never replaced silently.
    decisions: JSON file the outcome is written to (and read back by reconstruct.py --resume).
    Returns {'decision', 'hsl_dirs', 'design_dirs', 'templates', 'accepted_supplied', 'rejected_supplied',
    'use_input_definitions', 'limitations', 'checklist'}."""
    loaded = load_source(source)[:2]
    cat = open_catalogue(catalogue)
    state = {'hsl_dirs': [str(d) for d in hsl_dirs or ()], 'design_dirs': [str(d) for d in design_dirs or ()],
             'templates': str(templates_dir) if templates_dir else None,
             'accepted_supplied': [], 'rejected_supplied': [], 'use_input_definitions': []}
    while True:
        need = requirements(source, expert_root, state['design_dirs'], state['hsl_dirs'], state['templates'], cat,
                            loaded)
        for m in need['logic_modules']:
            if m.get('supplied_differs') and m['module'] not in state['accepted_supplied'] + state['rejected_supplied']:
                say('logic module %s: the supplied file %s defines it differently from the input (%s).'
                    % (m['module'], m.get('supplied'), m.get('reason')))
                a = (ask('  [a] use the supplied file (Expert compiles that definition)  [r] reject it: ') or '').strip()
                state['accepted_supplied' if a.lower().startswith('a') else 'rejected_supplied'].append(m['module'])
        for m in need['logic_modules']:
            if m['module'] in state['accepted_supplied']:
                m['accepted'] = True
        need['checklist'] = catalogue_lookup.checklist(need)
        say(needs_text(need))
        open_items = [i for i in need['checklist'] if i['needed']]
        if not open_items:
            choice = 'continue'
            say('every dependency is available: continuing')
        else:
            say('')
            say('[1] supply a folder  [2] rescan  [3] continue with the documented limitations  '
                '[4] experimental reconstruction  [5] cancel')
            choice = {'1': 'supply', '2': 'rescan', '3': 'continue', '4': 'experimental', '5': 'cancel'}.get(
                (ask('choice: ') or '').strip(), 'rescan')
        if choice == 'supply':
            folder = (ask('folder: ') or '').strip().strip('"')
            kind = folder_kind(folder)
            if kind == 'hsl':
                state['hsl_dirs'].append(folder)
            elif kind == 'design':
                state['design_dirs'].append(folder)
            elif kind == 'templates':
                state['templates'] = folder
            say('%s: %s' % (folder, {'hsl': 'logic module files', 'design': 'design folder',
                                     'templates': 'QuadClient template folder'}.get(kind, 'nothing usable found '
                                                                                          '(no *.hsl, client.hsc or '
                                                                                          '*/interface.xml)')))
            continue
        if choice == 'rescan':
            continue
        if choice == 'experimental':
            # the input's own definition is used where the installation holds another version of a module
            state['use_input_definitions'] = [m['module'] for m in need['logic_modules']
                                              if m['state'] == 'differs' and m.get('defined_in_input')
                                              and m['module'] not in state['accepted_supplied']]
        out = dict(state, decision=choice, checklist=need['checklist'],
                   limitations=['%s %s: %s; %s' % (i['kind'].replace('_', ' '), i['id'],
                                                   catalogue_lookup.CLASS_TEXT[i['class']], i.get('can_continue'))
                                for i in open_items])
        if decisions:
            pathlib.Path(decisions).write_text(json.dumps(out, indent=1, ensure_ascii=False) + '\n', 'utf-8')
        return out


def find_templates(expert_root):
    """QuadConfig device templates of an Expert installation: <drive>/users/<Public|user>/Documents/Gira/
    <Expert folder, e.g. HS+FS Experte 4.4>/quad/templates/data (the installer puts them in the shared documents
    folder; the folder is named like the program folder)."""
    if expert_root is None:
        return None
    program = pathlib.Path(expert_root).resolve()
    drive = program.parents[2] if len(program.parents) > 2 else program
    rel = pathlib.Path('Documents', 'Gira', program.name, 'quad', 'templates', 'data')
    candidates = [drive / 'users' / 'Public' / rel, drive / 'Users' / 'Public' / rel]
    for users in (drive / 'users', drive / 'Users'):
        if users.is_dir():
            candidates += sorted(p / rel for p in users.iterdir() if p.is_dir())
    for c in candidates:
        if c.is_dir() and any(c.glob('*/interface.xml')):
            return c
    return None


PLACEHOLDER_POLICIES = ('create', 'omit')


def check_version(records, files, report, allow_unverified):
    """The Expert version that compiled the input. Mappings are measured on Expert 4.4 (firmware 145) only: an input
    with another firmware or record layout is refused unless allow_unverified, and then reported."""
    import versions
    det = versions.detect(records, files)
    verified = sorted(v for v, p in versions.PROFILES.items() if p.get('verified'))
    fw_ok = det['firmware'] is None or any(versions.PROFILES[v].get('firmware') == det['firmware'] for v in verified)
    # A record type absent from the verified layout is not proof of another version (the reference projects do not
    # use every type); a field-count difference is. Unknown types are reported and left out as usual.
    count_diff = {v: [d for d in det['layout'].get(v, []) if isinstance(d['expected'], list)] for v in verified}
    layout_ok = any(not count_diff[v] for v in verified)
    unseen = sorted({d['record'] for v in verified for d in det['layout'].get(v, []) if not isinstance(d['expected'], list)},
                    key=lambda c: int(c) if c.isdigit() else 0)
    if unseen:
        report['assumptions'].append('record type(s) %s do not occur in the verified Expert 4.4 reference projects; '
                                     'their layout is unverified' % ', '.join(unseen))
    # A firmware build named by the input (VERSION.DAT) outranks the layout: a verified build with a field-count
    # difference is reported (the reference layout may be incomplete), not refused.
    det['verified_profile'] = fw_ok and (layout_ok or det['firmware'] is not None)
    report['version'] = det
    if fw_ok and det['firmware'] is not None and not layout_ok:
        report['problems'].append('firmware %s is verified, but record field counts differ from the verified layout: '
                                  '%s' % (det['firmware'], [d for v in verified for d in count_diff[v]]))
    if det['firmware'] is None:
        report['assumptions'].append('the input names no firmware version (no VERSION.DAT); Expert 4.4 is assumed '
                                     'from the record layout' if layout_ok else 'the input names no firmware version')
    if det['verified_profile']:
        return mapping_profiles.select(det)
    why = []
    if not fw_ok:
        why.append('firmware %s' % det['firmware'])
    if not layout_ok:
        why.append('record layout differs from Expert %s' % ', '.join(verified))
    msg = ('input compiled by an unverified Expert version (%s); the record mappings were measured on Expert %s'
           % ('; '.join(why), ', '.join(verified)))
    families = {}
    for l in records:
        c = l.split('|', 1)[0]
        families[c] = families.get(c, 0) + 1
    research = {'reason': msg, 'version': det, 'record_families': families,
                'next_steps': ['install the Expert version that compiled the input (versions.py names it)',
                               'compile the synthetic experiment projects with it (experiments.py) to measure its '
                               'mappings, one property at a time',
                               'add a profile for it to mapping_profiles.py with that evidence']}
    if not allow_unverified:
        raise ResearchCase(msg + '. This is a research case: no project is generated. Use '
                           '--allow-unverified-version to apply the Expert 4.4 rules anyway (every rule then counts '
                           'as a hypothesis)', research)
    report['research_case'] = research
    report['problems'].append(msg + '; generated anyway with the Expert 4.4 rules (--allow-unverified-version): '
                              'every mapping is a hypothesis for this input')
    profile = dict(mapping_profiles.get('4.4'))
    profile['rules'] = [dict(r, status='hypothesis', notes=(r['notes'] + '; ' if r['notes'] else '') +
                             'applied to an unverified version') for r in profile['rules']]
    return profile


def generate(source, base_hs3, out_dir, name, expert_root=None, templates_dir=None, blank_hs3=None,
             allow_damaged_input=False, allow_unverified_version=False, placeholders='create', names='observed',
             lang='en', design_dirs=(), hsl_dirs=(), reject_supplied=(), use_input_definitions=(),
             dependencies=None):
    """reject_supplied: modules whose supplied file (hsl_dirs) the user rejected; use_input_definitions: modules
    the installation holds in another version, for which the input's own definition is written to hs_logic
    (experimental); dependencies: resolve_dependencies() outcome, recorded in the report."""
    report = {'tool': TOOL, 'tool_version': TOOL_VERSION, 'problems': [], 'assumptions': [],
              'left_out_record_types': {}, 'reconstructed': {}, 'quadclient': None,
              'stages': recon_checks.new_stages()}
    if not re.match(r'^[A-Za-z0-9_-]{1,40}$', name):
        raise GenerateError('project name: letters, digits, - and _ only')
    if placeholders not in PLACEHOLDER_POLICIES:
        raise GenerateError('placeholder policy: one of %s' % ', '.join(PLACEHOLDER_POLICIES))
    if names not in NAME_POLICIES:
        raise GenerateError('naming policy: one of %s' % ', '.join(NAME_POLICIES))
    records, files, source_info = load_source(source)
    report['source'] = source_info
    if source_info['integrity_ok'] is False:
        msg = 'the input fails its integrity checks (%s)' % ', '.join(p['kind'] for p in source_info['integrity_problems'])
        if not allow_damaged_input:
            raise GenerateError(msg + '; it may be damaged or from another firmware. Use --allow-damaged-input to '
                                      'generate anyway')
        report['problems'].append(msg + '; generated anyway (--allow-damaged-input)')
    elif source_info['integrity_ok'] is None:
        report['problems'].append('the integrity of the input cannot be confirmed (no projection.json)')
    if source_info['diagnostics']:
        kinds = {}
        for p in source_info['diagnostics']:
            kinds[p.get('kind')] = kinds.get(p.get('kind'), 0) + 1
        report['problems'].append('the decoder reported %d diagnostic(s) for the input (%s); see source.diagnostics'
                                  % (len(source_info['diagnostics']), ', '.join('%s: %d' % kv for kv in sorted(kinds.items()))))
    profile = check_version(records, files, report, allow_unverified_version)
    report['profile'] = {'version': profile['version'], 'verified': profile['verified'] and 'research_case' not in report}
    tables = profile['tables']
    model = project_model.read(records, profile['version'])     # what the project contains, version-independent
    report['model'] = project_model.summary(model)
    for d in model['diagnostics']:
        report['problems'].append(d)
    base_hs3 = pathlib.Path(base_hs3)
    base_dir = base_hs3.with_suffix('')
    header, base_body = hs3_source.read(base_hs3.read_bytes())
    ext = '.hs4' if hs3_source.is_hs4(header) else '.hs3'    # the template's format decides the output's

    qin = quad_inputs(files)
    templates = None
    if qin:
        templates_dir = templates_dir or find_templates(expert_root)
        if templates_dir is None:
            report['problems'].append('QuadConfig device templates not found (give --expert or --templates): slots '
                                      'hidden by template parameters are not marked, so QuadConfig may report '
                                      '"slot not connected" and refuse the project')
        else:
            templates = quad_project.load_templates(templates_dir)
    tags = quad_tags(files)
    labels = quad_labels(qin['client']) if qin else {}
    # Semantic model (quad_semantics.py): names, hierarchies and worksheet titles. It never changes a binding;
    # the naming policy decides which names are written (observed only, observed + inferred, or legacy).
    sem_templates = quad_semantics.load_template_library(templates_dir, lang, quad_semantics.find_global_language(
        expert_root)) if qin and templates_dir else {}
    try:
        sem_model = quad_semantics.build_model(records, files, sem_templates,
                                           quad_semantics.load_module_names(expert_root, lang), lang)
    except quad_semantics.SemanticsError as exc:
        raise GenerateError('QuadClient semantic model: %s' % exc)
    sem_model['investigation'] = quad_semantics.investigate(sem_model)
    report['semantics_model'] = sem_model                 # removed from the report by main(); see --semantics
    semantic = None if names == 'legacy' else quad_semantics.name_map(sem_model, names)
    sm = sem_model['summary']
    report['semantics'] = {
        'naming_policy': names, 'language': lang,
        'objects_named_observed': sm['objects_named_observed'], 'objects_named_inferred': sm['objects_named_inferred'],
        'objects_unnamed': sm['objects_unnamed'], 'names_written': 0 if semantic is None else len(semantic),
        'relations': dict(sm['relations']), 'findings': dict(sm['findings']),
        'unresolved_references': len(sem_model['investigation']),
        'note': 'names only; bindings are taken from the runtime as before. Inferred names are written only with '
                '--names inferred, under "Recovered (inferred)"'}
    # trans_ko maps tag -> runtime ID; invert to prefer the original source IDs.
    preferred = {}
    for tag, rid in tags.items():
        if int(rid) < GENERATED_MIN and int(tag) < GENERATED_MIN:
            preferred.setdefault(rid, tag)

    system_body = None
    if blank_hs3:
        system_body = hs3_source.read(pathlib.Path(blank_hs3).read_bytes())[1]
    else:
        report['problems'].append('no blank Expert 4.4 project given (--blank): the system objects come from the '
                                  'sample template, which lacks those added in later Expert versions')
    objects = Objects(base_body, model, labels, report, system_body, tables, semantic)
    reserved = set()
    if qin:
        reserved = set(quad_project.build(qin['client'], qin['plugin_xml'], qin['plugins'], qin['users'], {},
                                          qin['designs'], templates)[2])
    object_lines = objects.build(preferred, reserved)
    recovered_objects = len(object_lines)
    aliases = alias_lines(model, objects, report)
    # Placeholder policy: QuadClient links to objects the compiled program never contained (they did not work in the
    # original either). 'create' adds neutral internal objects so QuadConfig accepts the project; 'omit' adds none
    # (QuadConfig then reports the slots). Either way they are listed apart from the recovered objects.
    report['placeholders'] = {'policy': placeholders, 'tags': [], 'created': 0}
    if qin:
        _, _, links = quad_project.build(qin['client'], qin['plugin_xml'], qin['plugins'], qin['users'],
                                         objects.kind_of_src, qin['designs'], templates)
        missing = [t for t in links if t not in objects.kind_of_src]
        report['placeholders']['tags'] = missing
        if missing and placeholders == 'create':
            ph = placeholder_lines(missing, qin['client'], object_lines, objects)
            report['placeholders']['created'] = len(ph)
            report['problems'].append(
                'the QuadClient project refers to %d object(s) that are not in the compiled program (they did not '
                'work in the original either); neutral internal placeholder objects were added at the end of the '
                'object list so QuadConfig accepts the project (placeholders, not recovered functions): %s'
                % (len(ph), missing))
            object_lines = object_lines + ph
        elif missing:
            report['problems'].append(
                'the QuadClient project refers to %d object(s) that are not in the compiled program; no placeholders '
                'created (--placeholders omit): QuadConfig will report these slots as not connected: %s'
                % (len(missing), missing))

    used = [int(l.split('|')[1]) for l in object_lines + base_body if l.split('|')[1].isdigit()]
    logic_labels = {}
    if semantic is not None:
        logic_labels = {
            'modules': {k: v['name'] for k, v in quad_semantics.load_module_names(expert_root, lang).items() if v.get('name')},
            'sheets': {str(s['first_instance']): (s['title_inferred'] if names == 'inferred' else s['title'])
                       for s in sem_model['logic_sheets'] if (s['title_inferred'] if names == 'inferred' else s['title'])},
            'objects': {rid: e['leaf'] for rid, e in semantic.items()},
        }
    logic = Logic(model, objects, report, (max(used) // 10000 + 1) * 10000, logic_labels)
    logic_lines = logic.build()
    report['reconstructed']['logic_blocks'] = len(logic.inst)
    report['reconstructed']['logic_sheets'] = sum(1 for l in logic_lines if l.startswith('20100|'))
    modules = sorted({f['module'] for f in logic.inst.values()}, key=int)
    report['logic_modules_used'] = modules

    net = network_lines(model, report, logic.next_id + 10000, tables)
    report['reconstructed']['ip_requests'] = sum(1 for l in net if l.startswith('22700|'))

    content = SAMPLE_CONTENT + (HS4_ONLY_CONTENT if ext == '.hs4' else ())
    kept = [l for l in base_body if l.split('|', 1)[0] not in content]
    dropped = sum(1 for l in base_body if l.split('|', 1)[0] in HS4_ONLY_CONTENT) if ext == '.hs4' else 0
    if dropped:
        report['problems'].append('%d scene record(s) of the 4.13 template (19101/19102) left out: their actors name '
                                  'the template\'s objects, and scenes are not rebuilt from the input yet' % dropped)
    page, background = start_page(base_body)
    no_visu = not any(l.startswith(('8012|', '8036|')) for l in records)
    if no_visu:
        # a program without design and visualisation pages (a vendor project compiles so): users start nowhere
        # (13001 start point 0) and the template's page is not taken over
        page = background = None
    users = user_lines(model, '0' if no_visu else page.split('|')[1] if page else None, net_next_id(net, logic),
                       report, tables)
    if users and page:
        kept += [page, background] + users
    elif users:
        kept += users
    used = [int(l.split('|')[1]) for l in object_lines + logic_lines + net + users if l.split('|')[1].isdigit()]
    # Source IDs in use; sequences and archives keep the original IDs the QuadClient registers name, if free.
    taken = set(used) | {int(l.split('|')[1]) for l in kept if hs3_source.is_record(l) and l.split('|')[1].isdigit()}
    seq_ids = SourceIds((max(used) // 10000 + 2) * 10000, taken, quad_source_ids(files, 'TRANS_SEQUENZ'))
    lists = list_lines(model, objects, report, seq_ids)
    report['reconstructed'].setdefault('source_ids_kept', {})['sequences'] = seq_ids.kept
    report['reconstructed']['lists'] = sum(1 for l in lists if l.startswith('19001|'))
    # Object records go where the template had its first object record, so runtime numbering is by file order.
    first = next((i for i, l in enumerate(kept) if l.split('|', 1)[0] > '11000'), len(kept))
    body = kept[:first] + object_lines + aliases + lists + logic_lines + net + kept[first:]
    # 10002 assigns system objects to the status slots of "Status/Steuerung" (runtime 4005, in another slot
    # order); a blank 4.4 project has the standard assignment, the sample template an older one.
    order = next((l for l in (system_body or []) if l.startswith('10002|')), None)
    if order:
        body = [order if l.startswith('10002|') else l for l in body]
    if model.get('status_slots'):
        tmpl = next((l for l in body if l.startswith('10002|')), None)
        if tmpl:
            line = status_slot_line(tmpl, model['status_slots'], objects.src_of_rt,
                                    {l.split('|')[1] for l in object_lines}, report)
            body = [line if l.startswith('10002|') else l for l in body]
    handled_settings = apply_settings(body, records, objects, report, expert_root)
    ip_lines, ip_refs, handled_ip = ip_telegram_lines(model, objects, report, (max(used) // 10000 + 7) * 10000)
    insert_after_code(body, [l for l in ip_lines if l.startswith(('22000|', '22004|'))])
    insert_after_code(body, [l for l in ip_lines if l.startswith(('22500|', '22501|'))])
    handled_settings |= handled_ip
    arch_refs = {'ip_telegrams': ip_refs, 'lists': {l['id']: l['_source_id'] for l in model['lists']
                                                    if '_source_id' in l}}
    arch, handled_arch = archive_lines(model, objects, report, (max(used) // 10000 + 3) * 10000, base_body, taken,
                                       files, arch_refs)
    body = resolve_archive_refs(body, arch_refs, report)
    if '4111' in handled_arch:
        body = [l for l in body if not l.startswith('16401|')]
    body = place_status_entries(body, [l for l in arch if l.startswith('16401|')])
    insert_by_code(body, [l for l in arch if not l.startswith('16401|')])
    handled_settings |= handled_arch
    handled_settings |= text_settings(body, records, report)
    dlines = diagram_lines(model, arch_refs.get('archives', {}), report, (max(used) // 10000 + 6) * 10000)
    insert_by_code(body, dlines)
    if model.get('diagrams'):
        handled_settings |= {'8090', '8091', '8092', '8093', '8094'}
    clines = command_list_lines(model, objects, report, (max(used) // 10000 + 5) * 10000)
    insert_by_code(body, clines)
    handled_settings |= {'8115', '8116', '8117'}
    body, handled_design, design_copy = apply_design(body, records, files, report, expert_root,
                                                     (max(used) // 10000 + 4) * 10000, objects, design_dirs)
    handled_settings |= handled_design
    body = hs3_source.rename_body(body, name + ext)
    report['reconstructed'].update({'objects': recovered_objects, 'aliases': len(aliases)})
    report['id_check'] = recon_checks.validate_ids(body, hs3_source.split_fields)
    if report['id_check']:
        raise GenerateError('the generated project has %d ID problem(s), nothing written: %s'
                            % (len(report['id_check']), report['id_check'][:5]))

    handled = {'4000', '4002', '4005', '4010', '4011', '8005', '8006', '8013', '6001', '6003', '6004', '6005', '8130', '8131', '8132'} | handled_settings
    if qin:
        handled |= set()
    counts = {}
    for l in records:
        code = l.split('|', 1)[0]
        if code not in handled:
            counts[code] = counts.get(code, 0) + 1
    report['left_out_record_types'] = counts

    out_dir = pathlib.Path(out_dir)
    target_hs3 = out_dir / (name + ext)
    target_dir = out_dir / name
    if target_hs3.exists() or target_dir.exists():
        raise GenerateError('output exists: %s' % target_hs3)
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, target_dir, ignore=shutil.ignore_patterns('hsupload', 'backup', 'transfer.log',
                                                                         'project-transfer.xml'))
    if design_copy:
        folder, design, extra = design_copy
        for old in [p for p in target_dir.iterdir() if p.is_dir() and (p / 'client.hsc').exists()]:
            shutil.rmtree(old)          # the template's design folders
        shutil.copytree(folder, target_dir / design)
        unpack_design_icons(target_dir / design, report)
        for fname, data in extra.items():
            p = target_dir / design / (fname if '/' in fname or fname == 'client.hsc' else 'ico/' + fname)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
    if qin:
        families = {l.split('|')[1]: l.split('|', 1)[0] for l in body if l.startswith(('16100|', '16200|', '16300|'))}
        qfiles, qreport, links = quad_project.build(qin['client'], qin['plugin_xml'], qin['plugins'], qin['users'],
                                                    objects.kind_of_src, qin['designs'], templates, families)
        qdir = target_dir / 'quadconfig'
        if qdir.exists():
            shutil.rmtree(qdir)
        for rel, data in qfiles.items():
            p = qdir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        report['quadclient'] = qreport
        if qreport.get('access_defaults'):
            report['problems'].append('%d QuadClient element(s) name no user group in the compiled project; visible to '
                                      'all groups (QuadConfig default). Compare the object rights after compiling: '
                                      'recon_checks.py rights ORIGINAL EXPORT' % len(qreport['access_defaults']))
    else:
        # No QuadClient in the input: drop the template's sample QuadClient project (it would refer to objects
        # that do not exist) and use the blank project's empty one.
        for sub in ('quadconfig', 'qc_hst', 'qc_hsm'):
            if (target_dir / sub).exists():
                shutil.rmtree(target_dir / sub)
        blank_qc = pathlib.Path(blank_hs3).with_suffix('') / 'quadconfig' if blank_hs3 else None
        if blank_qc and blank_qc.is_dir():
            shutil.copytree(blank_qc, target_dir / 'quadconfig')
        report['problems'].append('no QuadClient project in the input; the template QuadClient project was left out')
    # Custom logic modules (hs_logic/<id>_<name>.hsl) of the template: keep only those the logic uses.
    hsl = target_dir / 'hs_logic'
    if hsl.is_dir():
        for f in sorted(hsl.iterdir()):
            if f.name.split('_', 1)[0] not in modules:
                f.unlink()
                report['problems'].append('template logic module %s left out (not used)' % f.name)
    # Logic modules: every module the runtime uses is compared with the modules of this Expert installation.
    #  * missing (custom module): its HSL file is rebuilt from the compiled definition, so Expert can compile it;
    #  * differs (same ID, other definition, e.g. another Expert version): Expert would compile its own version,
    #    which may behave differently; reported, the project is not silently changed.
    if expert_root is not None:
        library = logic_library.build(expert_root)
        state = logic_library.check(records, library)
        defs = logic_library.runtime_modules(records)
        present = {f.name.split('_', 1)[0] for f in hsl.iterdir()} if hsl.is_dir() else set()
        report['logic_module_check'] = {s: sorted((m for m, v in state.items() if v == s), key=int)
                                        for s in ('built-in', 'installed', 'generated', 'differs', 'missing')}
        user = supplied_modules(hsl_dirs)
        for m in modules:
            if m in present:
                continue
            if m in user and m not in reject_supplied and state.get(m) in ('missing', 'differs'):
                # a module file the user supplied (--hsl-dir) goes before a rebuilt candidate; it is compared
                # with the definition compiled into the input
                hsl.mkdir(exist_ok=True)
                shutil.copyfile(user[m]['path'], hsl / user[m]['path'].name)
                same = m in defs and [logic_library.norm(r) for r in user[m]['rows']] == \
                    [logic_library.norm(r) for r in defs[m]]
                report.setdefault('supplied_logic_modules', []).append(
                    {'module': m, 'file': 'hs_logic/' + user[m]['path'].name,
                     'matches_input': same})
                if not same:
                    report['problems'].append('logic module %s: the supplied file %s does not define the module as '
                                              'the input does (another version of it?); used as supplied'
                                              % (m, user[m]['path'].name))
                continue
            if state.get(m) == 'differs' and m in use_input_definitions and m in defs:
                hsl.mkdir(exist_ok=True)
                (hsl / ('%s_Recovered_%s.hsl' % (m, m))).write_bytes(logic_library.hsl_from_runtime(m, defs[m]))
                report.setdefault('recovered_logic_modules', []).append(
                    {'module': m, 'file': 'hs_logic/%s_Recovered_%s.hsl' % (m, m), 'status': 'experimental',
                     'note': 'the input\'s definition, chosen over the other version in the installation; whether '
                             'Expert prefers a project module to an installed one of the same ID is unverified'})
                report['problems'].append('logic module %s: the installation holds another version; the input\'s '
                                          'definition was written to hs_logic (experimental reconstruction, chosen '
                                          'by the user)' % m)
            elif state.get(m) == 'differs':
                report['problems'].append('logic module %s: the definition in the input differs from the one of this '
                                          'Expert installation (%s); Expert will compile its own version. Use the '
                                          'Expert version that compiled the input (versions.py) or check the module '
                                          'behaviour' % (m, library[m]['source']))
            elif m not in library:
                if m not in defs:
                    report['problems'].append('logic module %s is used but neither installed nor defined in the '
                                              'input' % m)
                    continue
                hsl.mkdir(exist_ok=True)
                (hsl / ('%s_Recovered_%s.hsl' % (m, m))).write_bytes(logic_library.hsl_from_runtime(m, defs[m]))
                report.setdefault('recovered_logic_modules', []).append(
                    {'module': m, 'file': 'hs_logic/%s_Recovered_%s.hsl' % (m, m), 'status': 'candidate',
                     'note': 'rebuilt from the compiled definition; not yet confirmed by a controlled recompilation'})
                report['problems'].append('logic module %s is not installed: a candidate rebuilt from the input as '
                                          'hs_logic/%s_Recovered_%s.hsl (its name and input/output names are not in '
                                          'the input; unconfirmed until Expert compiles it back to the same rows)'
                                          % (m, m, m))
    for pkg in quad_project.repair_packages(target_dir):
        report['problems'].append('QuadConfig package %s: unescaped "&" in its XML escaped (Expert 4.4 ships it '
                                  'so; QuadConfig on Windows would otherwise ask to import it on every transfer)'
                                  % pkg)
    # QuadClient object rights (USER_KO): compiled by QuadConfig from the rebuilt project, so they are compared
    # after compilation (recon_checks.py rights ORIGINAL EXPORT); recorded here as the reference.
    report['quadclient_rights'] = recon_checks.rights_summary(recon_checks.object_rights(files))
    if dependencies is not None:
        report['dependencies'] = {k: dependencies.get(k) for k in (
            'decision', 'limitations', 'accepted_supplied', 'rejected_supplied', 'use_input_definitions')}
        if dependencies.get('decision') == 'experimental':
            report['problems'].append('experimental reconstruction chosen in the dependency step: %d open '
                                      'dependenc(ies), see dependencies' % len(dependencies.get('limitations') or []))
    report['assets'] = asset_inventory(files, base_dir, target_dir, report)
    report['coverage'] = coverage(records, handled, report, profile)
    report['unknown_records'] = unknown_records(records, counts, objects, profile)
    target_hs3.write_bytes(hs3_source.write(header, body, name + ext))
    recon_checks.set_stage(report, 'generated', 'passed', '%s written; %d problem(s) reported'
                           % (target_hs3.name, len(report['problems'])))
    return report


MODULE_RECORDS = ('5001', '5002', '5003', '5004', '5012')


def coverage(records, handled, report, profile):
    """Per runtime record family: records, what happened to them, the rules used and the weakest evidence among
    them. 'regenerated': written again by Expert or QuadConfig (logic module definitions, generated logic)."""
    counts = {}
    for l in records:
        c = l.split('|', 1)[0]
        counts[c] = counts.get(c, 0) + 1
    states = report.get('logic_module_check') or {}
    out = {}
    for c in sorted(counts, key=lambda x: int(x) if x.isdigit() else 0):
        rules = mapping_profiles.rules_for(profile, c)
        if c in handled:
            state = 'reconstructed'
        elif c in MODULE_RECORDS and states and not states.get('missing') and not states.get('differs'):
            state = 'regenerated'
        elif c in MODULE_RECORDS and states:
            state = 'partly regenerated'
        else:
            state = 'left out'
        if state == 'left out':
            rules = []
        elif state == 'regenerated':
            rules = [r for r in rules if r['id'] == 'logic.modules.installed']
        elif state != 'reconstructed':
            rules = [r for r in rules if r['id'].startswith('logic.modules')]
        out[c] = {'records': counts[c], 'state': state, 'rules': [r['id'] for r in rules],
                  'confidence': mapping_profiles.weakest([r['status'] for r in rules])}
    total = sum(counts.values())
    done = sum(v['records'] for v in out.values() if v['state'] != 'left out')
    by_conf = {}
    for v in out.values():
        if v['state'] != 'left out':
            by_conf[v['confidence']] = by_conf.get(v['confidence'], 0) + v['records']
    out['_summary'] = {'records': total, 'reconstructed_or_regenerated': done, 'left_out': total - done,
                       'records_by_confidence': by_conf}
    return out


def unknown_records(records, left_out, objects, profile):
    """Runtime families the project does not contain, kept with their raw records, a description and impact from
    the profile's catalogue, and candidate object references: field positions with at least three distinct
    non-zero values, every one the ID of a runtime object and one above 50 (to skip small enumerations), that do
    not just number the records. The references are candidates, not a confirmed meaning."""
    by = {}
    for l in records:
        c = l.split('|', 1)[0]
        if c in left_out and c not in MODULE_RECORDS:
            by.setdefault(c, []).append(l)
    known = {o['id'] for o in objects.runtime}
    out = {}
    for c, lines in sorted(by.items(), key=lambda x: int(x[0]) if x[0].isdigit() else 0):
        rows = [fields(l) for l in lines]
        refs = []
        for k in range(1, max(len(r) for r in rows)):
            vals = [r[k].strip('"') for r in rows if len(r) > k and r[k].strip('"') not in ('', '0')]
            if len(set(vals)) < 3 or not all(v in known for v in vals) or not any(int(v) > 50 for v in vals):
                continue
            numbering = len(vals) == len(rows) and [int(v) for v in vals] == sorted(set(int(v) for v in vals))
            if not numbering:
                refs.append({'field': k, 'objects': sorted(set(vals), key=int)[:50]})
        what, impact = profile.get('catalogue', {}).get(c, ('not catalogued', 'unknown'))
        out[c] = {'records': len(lines), 'meaning': what, 'impact': impact,
                  'candidate_object_references': refs, 'lines': lines}
    return out


def asset_inventory(files, base_dir, target_dir, report):
    """Companion files of the new project: kept from the template, written by the generator, and files of the
    input that the project does not contain (original assets that are not reconstructed)."""
    base = {p.relative_to(base_dir).as_posix() for p in base_dir.rglob('*') if p.is_file()} if base_dir.is_dir() else set()
    target = {p.relative_to(target_dir).as_posix() for p in target_dir.rglob('*') if p.is_file()}
    template = sorted(base & target)
    written = sorted(target - base)
    lower = {t.lower() for t in target}
    lower_names = {t.rsplit('/', 1)[-1].lower() for t in target}
    # Input files Expert writes on every export: the QuadClient runtime (from the QuadConfig project), its own
    # runtime visualisations (OPT/HS?V-*) and the compiled files at the root (pages, settings, VERSION.DAT).
    # The audit stage (hst_audit.py) confirms that the export holds them again.
    on_export = sorted(f for f in files if f.startswith('OPT/QUAD/') or re.match(r'OPT/HS[A-Z]V-', f) or '/' not in f)
    missing = sorted(f for f in files if f not in on_export and f.lower() not in lower
                     and f.rsplit('/', 1)[-1].lower() not in lower_names)
    if missing:
        report['problems'].append('%d file(s) of the input are not in the project (original assets not '
                                  'reconstructed); see assets.input_not_in_project' % len(missing))
    return {'template_kept': len(template), 'written_or_replaced': len(written), 'input_files': len(files),
            'written_by_expert_on_export': len(on_export),
            'written': written[:200], 'input_not_in_project': missing}


# --------------------------------------------------------------------------- self-test

def _rt_object(i, kind, typ, ga='', init='0', lo='0', hi='1'):
    return '|'.join(['4000', str(i), kind, str(typ), '"%s"' % ga, '"%s"' % init, '"%s"' % lo, '"%s"' % hi, '"0"', '""',
                     '0', '0', '0', '1', '""', '""', '""', '""', '0', '0', '1', '1'])


SYNTHETIC_SYSTEM = ['10002|0|5|6', '11001|5|System\\Start|0|0|0|1|0||A|A|||1||0|0|0|0|0|0|0|0',
                    '11001|6|System\\Size|8|0|0|2147483647|0||B|B|||1||0|0|0|0|0|0|0|0']
SYNTHETIC_SLOTS = '4005|1|2' + '|0' * 40


def synthetic_fixture(folder):
    """A synthetic template (base.hs3 with two system objects) and runtime records of three objects, written to
    folder: (base HS3 path, runtime records). Test fixture; no vendor or installation data."""
    folder = pathlib.Path(folder)
    header = ['# FILENAME: base.hs3', '# SIGN:     x', '<@HEADER 1>', 'x', '<@START>']
    (folder / 'base').mkdir(parents=True, exist_ok=True)
    (folder / 'base.hs3').write_bytes(hs3_source.write(header, ['1001|x'] + SYNTHETIC_SYSTEM + ['99999|base.hs3'],
                                                       'base.hs3'))
    records = ['1005|"20151001"', _rt_object(1, '2', 1), _rt_object(2, '2', 14, hi='2147483647'),
               _rt_object(3, '1', 1, '1/1/1'), SYNTHETIC_SLOTS]
    return folder / 'base.hs3', records


def run_self_test():
    """Synthetic fixtures only (no installation data, no Expert): the regression tests of the maintenance pass."""
    import tempfile
    checks = []
    sysrows = SYNTHETIC_SYSTEM
    slots = SYNTHETIC_SLOTS
    good = [_rt_object(1, '2', 1), _rt_object(2, '2', 14, hi='2147483647'), _rt_object(3, '1', 1, '1/1/1'), slots]

    # a system object with a group address keeps it (fields appended to the template row)
    rep = {'problems': []}
    plain = _rt_object(2, '2', 14, hi='2147483647').rsplit('|', 2)[0] + '|0|0'     # no address, gateway 0/0
    o = Objects(sysrows, [_rt_object(1, '2', 1, '100/0/1'), plain, slots], {}, rep, sysrows)
    o.build({})
    sga = [l.split('|') for l in o.lines if l.startswith('11001|5|')]
    checks.append(('a system object keeps its group address and gateway',
                   rep['system_objects']['matched'] == 2 and len(sga) == 1 and sga[0][14] == '100/0/1'
                   and sga[0][21:23] == ['1', '1'] and any(l.startswith('11001|6|') and l in sysrows for l in o.lines)))

    # system objects by datatype, value fields and role
    rep = {'problems': []}
    o = Objects(sysrows, [_rt_object(1, '2', 1), _rt_object(2, '2', 14, lo='5', hi='9'), slots], {}, rep, sysrows)
    o.build({})
    checks.append(('system object with other value fields is not taken as the template one',
                   o.src_of_rt.get('2') != '6' and rep['system_objects']['matched'] == 1))
    rep = {'problems': []}
    o = Objects(sysrows, good, {}, rep, sysrows)
    lines = o.build({'3': '5'}, reserved={'20003'})
    ids = [l.split('|')[1] for l in lines]
    checks += [('system objects with equal fields and role matched', rep['system_objects']['matched'] == 2),
               ('preferred ID equal to a system ID: no duplicate, reported', len(ids) == len(set(ids)) and o.collisions),
               ('an ID linked by the QuadClient is never allocated to another object', '20003' not in ids)]
    try:
        placeholder_lines([ids[-1]], b'<project><devices/></project>', lines, o)
        checks.append(('placeholder colliding with an object refused', False))
    except GenerateError:
        checks.append(('placeholder colliding with an object refused', True))

    tmp = pathlib.Path(tempfile.mkdtemp(prefix='prg_to_hs3_test_'))
    try:
        header = ['# FILENAME: base.hs3', '# SIGN:     x', '<@HEADER 1>', 'x', '<@START>']
        (tmp / 'base').mkdir()
        (tmp / 'base.hs3').write_bytes(hs3_source.write(header, ['1001|x'] + sysrows + ['99999|base.hs3'], 'base.hs3'))
        records = ['1005|"20151001"'] + good + ['4002|9|"1/1/9"']          # an alias whose owner does not exist
        prg = prg_decode.build_prg(records, {'D1024V/ICON.PNG': b'\x89PNG'})
        (tmp / 'in.dat').write_bytes(prg)
        rep = generate(tmp / 'in.dat', tmp / 'base.hs3', tmp / 'out', 'ok')
        written = (tmp / 'out' / 'ok.hs3').read_bytes()
        (tmp / 'iga.dat').write_bytes(prg_decode.build_prg(['1005|"20151001"'] + good[:3] + [_rt_object(4, '2', 1, '100/0/1')] + good[3:], {}))
        generate(tmp / 'iga.dat', tmp / 'base.hs3', tmp / 'out', 'iga')
        iga = hs3_source.read((tmp / 'out' / 'iga.hs3').read_bytes())[1]
        # what the input needs: a design that is not installed and a logic module, supplied or not
        (tmp / 'need.dat').write_bytes(prg_decode.build_prg(
            ['1005|"20151001"'] + good + ['8012|1|"XDES"|"X design"|1|1|1|1', '6001|1|90001|0|0',
             '5001|90001|1|1|0|0|1', '5002|90001|1|0'], {}))
        nd = requirements(tmp / 'need.dat')
        (tmp / 'des' / 'Other').mkdir(parents=True)
        (tmp / 'des' / 'Other' / 'client.hsc').write_bytes(b'0|1.2\r\n1|XDES|X design|999|1|1|999|999|1\r\n')
        (tmp / 'hsl').mkdir()
        (tmp / 'hsl' / '90001_Mine.hsl').write_bytes(b'5000|"M"|0|1|"E1"|1|"A1"|""\r\n5001|1|1|0|0|1\r\n5002|1|0\r\n')
        nd2 = requirements(tmp / 'need.dat', None, [tmp / 'des'], [tmp / 'hsl'])
        checks.append(('needs: design and logic modules listed, supplied ones found by their content',
                       nd['design']['name'] == 'XDES' and nd['logic_modules'][0]['module'] == '90001'
                       and nd2['logic_modules'][0]['supplied'] == '90001_Mine.hsl'
                       and nd2['logic_modules'][0]['supplied_matches_input'] is True
                       and visu_design.supplied_design('xdes', [tmp / 'des']) == tmp / 'des' / 'Other' / 'client.hsc'
                       and visu_design.supplied_design('XDES2', [tmp / 'des']) is None
                       and 'nothing to supply' in needs_text({'design': None, 'logic_modules': [], 'asks': []})))
        checks.append(('an internal object keeps its group address',
                       any(l.startswith('11001|') and l.split('|')[14] == '100/0/1' for l in iga)))
        checks += [('source digest and integrity in the report', rep['source']['integrity_ok'] is True
                    and rep['source']['sha256'] == prg_decode.sha256(prg)),
                   ('decoder diagnostics carried into the report',
                    any(d['kind'] == 'alias_owner_missing' for d in rep['source']['diagnostics'])
                    and any('diagnostic' in p for p in rep['problems'])),
                   ('stage generated passed, later stages not done', rep['stages']['generated']['status'] == 'passed'
                    and all(rep['stages'][s]['status'] == 'not done' for s in recon_checks.STAGES[1:])),
                   ('generated project passes the ID check', rep['id_check'] == []),
                   ('written HS3 has a valid integrity value', hs3_source.verify(written)[0]),
                   ('missing original assets inventoried', rep['assets']['input_not_in_project'] == ['D1024V/ICON.PNG']),
                   ('version assumption stated', rep['version']['verified_profile'] and rep['assumptions']),
                   ('profile selected by the version detection', rep['profile'] == {'version': '4.4', 'verified': True}),
                   ('coverage per record family', rep['coverage']['4000']['state'] == 'reconstructed'
                    and rep['coverage']['4000']['confidence'] == 'round_trip_confirmed'
                    and rep['coverage']['1005']['state'] == 'left out'
                    and rep['coverage']['_summary']['records'] == len(records)),
                   ('unknown records kept with meaning and impact', rep['unknown_records']['1005']['lines'] == [records[0]]
                    and rep['unknown_records']['1005']['impact'] == 'none')]
        damaged = bytearray(prg)
        damaged[0] ^= 0xff
        (tmp / 'bad.dat').write_bytes(bytes(damaged))
        try:
            generate(tmp / 'bad.dat', tmp / 'base.hs3', tmp / 'out', 'bad')
            refused = False
        except GenerateError:
            refused = True
        rep = generate(tmp / 'bad.dat', tmp / 'base.hs3', tmp / 'out', 'bad', allow_damaged_input=True)
        checks.append(('damaged input refused, or generated with the damage reported',
                       refused and not rep['source']['integrity_ok'] and any('integrity' in p for p in rep['problems'])))
        (tmp / 'fw.dat').write_bytes(prg_decode.build_prg(records, {'VERSION.DAT': b'999'}))
        try:
            generate(tmp / 'fw.dat', tmp / 'base.hs3', tmp / 'out', 'fw')
            refused = False
        except GenerateError:
            refused = True
        try:
            generate(tmp / 'fw.dat', tmp / 'base.hs3', tmp / 'out', 'fw2')
        except ResearchCase as exc:
            research = exc.research
        rep = generate(tmp / 'fw.dat', tmp / 'base.hs3', tmp / 'out', 'fw', allow_unverified_version=True)
        checks.append(('unverified firmware refused, or generated with it reported',
                       refused and not rep['version']['verified_profile'] and any('unverified' in p for p in rep['problems'])))
        checks.append(('unsupported version is a research case with its evidence',
                       research['version']['firmware'] == '999' and research['record_families'].get('4000') == 3))
        conf = {v['confidence'] for c, v in rep['coverage'].items() if c != '_summary' and v['state'] != 'left out'}
        checks.append(('rules applied to an unverified version count as hypotheses',
                       rep['profile']['verified'] is False and conf == {'hypothesis'}))
        lay = [r if not r.startswith('4005|') else '4005|1|2' for r in records]
        (tmp / 'lay.dat').write_bytes(prg_decode.build_prg(lay))
        try:
            generate(tmp / 'lay.dat', tmp / 'base.hs3', tmp / 'out', 'lay')
            checks.append(('other record layout refused', False))
        except GenerateError as exc:
            checks.append(('other record layout refused', 'layout' in str(exc)))
        # a module that this "installation" does not have is rebuilt as a candidate, never as recovered fact
        expert = tmp / 'expert'
        (expert / 'dat').mkdir(parents=True)
        (expert / 'dat' / 'logik.dat').write_bytes(b'')
        logic = ['5001|9001|1|1|0|0|0', '5002|9001|1|0', '5004|9001|1|0|1|1', '5012|9001|0|""|"EN[1]"|""|1|0|0|0',
                 '6001|1|9001|1|0', '6003|1|1|0|2|1', '6004|1|1|3']
        (tmp / 'lg.dat').write_bytes(prg_decode.build_prg(records + logic))
        rep = generate(tmp / 'lg.dat', tmp / 'base.hs3', tmp / 'out', 'lg', expert_root=expert)
        rec = rep.get('recovered_logic_modules') or [{}]
        checks.append(('rebuilt logic module marked as candidate', rec[0].get('module') == '9001'
                       and rec[0].get('status') == 'candidate' and rep['logic_module_check']['missing'] == ['9001']))
        # Naming policies change names only: every binding and the QuadConfig project stay byte-identical.
        sem_templates, sem_expert = quad_semantics._fixture(tmp / 'sem')
        (sem_expert / 'dat' / 'logik.dat').write_bytes(b'')
        client = (b'<project><rooms><floor uid="10" parent="0" txt="Ground"/><room uid="11" id="11" parent="10" '
                  b'txt="Kitchen" device_group="21"/></rooms><device_groups><device_group id="21" title="">'
                  b'<device id="100" text="Ceiling light"/></device_group></device_groups><devices>'
                  b'<device id="100" txt="Ceiling" template="9-1"><connect slot="sw" tag="5003"/>'
                  b'<connect slot="fb" tag="5003"/><set parameter="par_mode" value="1"/></device></devices></project>')
        qfiles = {'OPT/QUAD/CLIENT/CLIENT_PROJECT.XML': client, 'OPT/QUAD/SYSTEM/TRANS_KO.TXT': b'5003|3\n',
                  'OPT/QUAD/SYSTEM/USER_KO.TXT': b'5003|1|1\n',
                  'OPT/QUAD/SYSTEM/USER_STAMM.TXT': b'"admin"|"pw"|1|1|0|0|0\r\n'}
        sem_logic = ['5001|9002|2|1|0|0|0', '5002|9002|1|0', '5002|9002|2|0', '5004|9002|1|0|1|1',
                     '5012|9002|0|""|"EN[1] and EN[2]"|""|1|0|0|0', '6001|1|9002|1|0', '6003|1|1|0|2|3',
                     '6003|1|2|0|1|"1"', '6004|1|1|4']
        sem_records = records[:-1] + [_rt_object(4, '2', 1)] + sem_logic
        (tmp / 'sem.dat').write_bytes(prg_decode.build_prg(sem_records, qfiles))
        bodies, quads, reps = {}, {}, {}
        for policy in NAME_POLICIES:
            reps[policy] = generate(tmp / 'sem.dat', tmp / 'base.hs3', tmp / 'out', 'n' + policy, expert_root=sem_expert,
                                    templates_dir=sem_templates, names=policy)
            bodies[policy] = hs3_source.read((tmp / 'out' / ('n%s.hs3' % policy)).read_bytes())[1]
            qdir = tmp / 'out' / ('n' + policy) / 'quadconfig'
            quads[policy] = {p.relative_to(qdir).as_posix(): p.read_bytes() for p in qdir.rglob('*') if p.is_file()}
        name_field = {'11001': 2, '11002': 2, '20100': 4, '20101': 4, '20107': 4, '20109': 4, '20110': 4,
                      '99999': 2, '99996': 8}

        def masked(body):
            out = []
            for l in body:
                f = l.split('|')
                if f[0] in name_field and len(f) > name_field[f[0]]:
                    f[name_field[f[0]]] = '*'
                out.append('|'.join(f))
            return out
        names_of = lambda b: {l.split('|')[1]: l.split('|')[2] for l in b if l.startswith(('11001|', '11002|'))}
        sheets_of = lambda b: [l.split('|')[4] for l in b if l.startswith('20100|')]
        checks += [
            ('naming policies change no binding (HS3 identical outside name fields)',
             masked(bodies['legacy']) == masked(bodies['observed']) == masked(bodies['inferred'])),
            ('naming policies leave the QuadConfig project byte-identical',
             quads['legacy'] == quads['observed'] == quads['inferred']),
            ('observed policy: object named from its QuadClient function and place',
             names_of(bodies['observed']).get('5003') ==
             'Recovered\\QuadClient\\Ground\\Kitchen\\Ceiling light - Switching / Feedback (KO 3, 1/1/1)'),
            ('observed policy: inferred names are not written',
             not any('(inferred)' in v for v in names_of(bodies['observed']).values())),
            ('inferred policy: logic-only object named, marked as inferred',
             any(v.startswith('Recovered (inferred)\\') for v in names_of(bodies['inferred']).values())),
            ('legacy policy keeps the v0.2.0 names', names_of(bodies['legacy']).get('5003', '').startswith('Recovered KNX\\1\\')),
            ('worksheet titled from the objects it reads and writes',
             sheets_of(bodies['observed'])[0].startswith('Recovered logic\\Ground\\Kitchen\\Ceiling light (group 01)')
             and sheets_of(bodies['legacy'])[0].startswith('Recovered logic\\Group 01')),
            ('logic block named by its installed module name',
             any('Gate AND, 2 Inpt (module 9002)' in l for l in bodies['observed'] if l.startswith('20101|'))),
            ('semantic summary in the report', reps['observed']['semantics']['objects_named_observed'] == 1
             and reps['legacy']['semantics']['names_written'] == 0)]
        # diagram plug-in lines link objects by 'tag'; archive references are linked by the family of the ID
        # they name (as QuadConfig's links.xml lists them), or reported when the project does not hold it
        plug = {'0-3_248.xml': b'<project><line tag="14668"><archiv_hour id="1467603"/></line></project>',
                '0-4_247.xml': b'<project><x archid="14677"/><x archid="999"/></project>'}
        qf, qrep, _ = quad_project.build(b'<project/>', None, plug, '"a"|"b"|1|1|0|0|0', None, (0,), None,
                                         {'14676': '16200', '14677': '16300'})
        lx = qf['plugins/links.xml']
        checks.append(('plug-in links: diagram object, archive series 16201, message archive 16300; unknown reported',
                       b'<link plugin_id="248" id="14668" type="911001" />' in lx
                       and b'<link plugin_id="248" id="1467603" type="16201" />' in lx
                       and b'<link plugin_id="247" id="14677" type="16300" />' in lx and b'"999"' not in lx
                       and any('999' in w for w in qrep['warnings'])))
        # MyTouch buttons as a controlled QuadConfig experiment showed them compiled (synthetic values)
        mt = (b'<project><mytouches><mytouch multi="0" bg_img="b.jpg" group="3">'
              b'<btn pos="0" ico_up="i.xaml" ico_down="i_down.xaml" text="One" close="0"><cmd type="3" room="5" /></btn>'
              b'<btn pos="0" ico_up="j.xaml" text="Two" close="1">'
              b'<cmd type="6" urlmode="1" key="77" sb="1" url0="http://a.invalid/" /></btn>'
              b'</mytouch></mytouches><browsers timeout="3600"><browser text="V" key="88" urlmode="1" group="3" '
              b'sb="0" url0="http://b.invalid/" /></browsers></project>')
        qf, qrep, _ = quad_project.build(mt, None, {}, '"a"|"b"|1|1|0|0|0', None, (0,))
        px = qf['project.xml'].decode('utf-8')
        checks.append(('MyTouch group and buttons rebuilt: mode, order as position, close, room, URL key',
                       'mode="0"' in px and 'bg="b.jpg"' in px and 'usergrps="3"' in px
                       and re.search(r'<mytouchbtn id="\d+" caption="One" img="i.xaml" imgc="mytouch4" pos="1" '
                                     r'close="False" list="2" room="5"', px) is not None
                       and '<mytouchbtn id="77" caption="Two" img="j.xaml" imgc="mytouch4" pos="2" close="True"' in px
                       and 'urlmode="1"' in px and 'sb="True"' in px))
        checks.append(('browser and time-out (seconds in the client file, minutes in QuadConfig) rebuilt',
                       '<qcbrowser id="' in px and re.search(r'<qcbrowser id="\d+" timeout="60"', px) is not None
                       and '<browser id="88" path="" caption="V" usergrps="3" urlmode="1" url0="http://b.invalid/" '
                           'url1="" url2="" url3="" url4="" url5="" sb="False" />' in px))
        # design images: from the input when missing or another version, under the installed file's spelling
        (tmp / 'ico').mkdir()
        (tmp / 'ico' / 'XA.gif').write_bytes(b'old')
        (tmp / 'ico' / 'XB.gif').write_bytes(b'same')
        drep = {'problems': [], 'reconstructed': {}}
        got = design_images({'1': 'D/XA.GIF', '2': 'D/XB.GIF', '3': 'D/XC.GIF', '4': 'D/XD.GIF'},
                            {'D/XA.GIF': b'new', 'D/XB.GIF': b'same', 'D/XC.GIF': b'c'}, tmp / 'ico', drep)
        checks.append(('design images: another version and missing ones from the input, absent ones reported',
                       got == {'XA.gif': b'new', 'XC.GIF': b'c'} and drep['reconstructed']['design_images_from_input'] == 1
                       and len(drep['problems']) == 1 and 'XD.GIF' in drep['problems'][0]))
        # Expert 4.13 source (.hs4): no header sections, the 99999 line first, signed by MD5 of "DC", a backslash, "n" and the lines
        first = '99999|1|t.hs4|2026-01-01|4.13|2026-01-01|4.13.0.250731|1|8'
        lines4 = [first, '1001|x', '99008|1']
        raw4 = ('\r\n'.join(lines4) + '\r\n99991|' + hs3_source.checksum4(lines4) + '\r\n').encode('cp1252')
        h4, b4 = hs3_source.read(raw4)
        renamed = hs3_source.write(h4, b4 + ['1002|y'], 'n.hs4')
        bad = raw4.replace(b'1001|x', b'1001|z')
        checks.append(('4.13 source: read keeps the 99999 line first, write re-signs, a changed line fails',
                       hs3_source.is_hs4(h4) and b4 == lines4[1:] and hs3_source.write(h4, b4) == raw4
                       and hs3_source.verify(raw4)[0] and not hs3_source.verify(bad)[0]
                       and hs3_source.verify(renamed)[0] and renamed.startswith(b'99999|1|n.hs4|')
                       and hashlib.md5(('DC\\n' + ''.join(l + '\r\n' for l in lines4)).encode()).hexdigest().upper()
                       == hs3_source.checksum4(lines4)))
        # Expert 4.13 designs: icons packed in ico.zip count as installed and are unpacked into ico/
        zd = tmp / 'd413'
        zd.mkdir()
        with zipfile.ZipFile(zd / 'ico.zip', 'w') as z:
            z.writestr('ZA.gif', b'za')
            z.writestr('ZB.gif', b'zb')
        zrep = {'problems': [], 'reconstructed': {}}
        zgot = design_images({'1': 'D/ZA.GIF', '2': 'D/ZB.GIF'}, {'D/ZA.GIF': b'za', 'D/ZB.GIF': b'new'},
                             zd / 'ico', zrep)
        (zd / 'ico').mkdir()
        (zd / 'ico' / 'ZB.gif').write_bytes(b'kept')
        n = unpack_design_icons(zd, zrep)
        checks.append(('4.13 design: ico.zip icons count as installed, unpacked into ico/ without overwriting',
                       zgot == {'ZB.gif': b'new'} and not zrep['problems'] and n == 1
                       and not (zd / 'ico.zip').exists() and (zd / 'ico' / 'ZA.gif').read_bytes() == b'za'
                       and (zd / 'ico' / 'ZB.gif').read_bytes() == b'kept'))
        # status slots: 4005 position -> 10002 slot by the measured table; swapped pair, a new object, trailing empty
        srep = {'problems': [], 'reconstructed': {}}
        sl = status_slot_line('10002|0|5|6|7|9|90', ['1', '2', '3'] + ['0'] * 30 + ['44', '9'],
                              {'1': '5', '2': '6', '3': '7', '44': '500'}, {'5', '6', '7', '9'}, srep)
        checks.append(('status slots rebuilt from 4005: table order, new object, empty slot 0, trailing left out',
                       sl.startswith('10002|0|5|6|7|0|90|') and sl.split('|')[2 + 34] == '500'
                       and len(sl.split('|')) == 2 + 35 and len(srep['problems']) == 1))
        hsc = b'!HSCLIENT\r\n\r\n0|1.2\r\n1|DX|New title|999|1\r\n2|1|1|1\r\n'
        checks.append(('design title written back into the copied client.hsc, nothing else changed',
                       design_title(hsc, 'DX', 'Old title') == hsc.replace(b'New title', b'Old title')
                       and design_title(hsc, 'DY', 'Old') == hsc))
        # 14020 from 1072 (experiments.py calendar_14020); the template's own 14020 records are replaced
        cbody = ['10000|1|x', '14020|7|Template|1', '14030|9|List']
        crep = {'problems': [], 'reconstructed': {}}
        cdone = apply_settings(cbody, ['1072|2|9', '1072|1|258'], type('O', (), {'tables': DEFAULT_TABLES})(), crep, None)
        checks.append(('14020 rebuilt from 1072 in runtime order, template entry replaced, before 14030',
                       '1072' in cdone and cbody == ['10000|1|x', '14020|10|Recovered entry 1|258',
                                                     '14020|11|Recovered entry 2|9', '14030|9|List']))
        checks.append(('status list entries placed after their header and its 16403 records',
                       place_status_entries(['16400|82|S', '16403|83|82|x', '16600|1', '11001|5'],
                                            ['16401|0|82|a', '16401|0|82|b'])
                       == ['16400|82|S', '16403|83|82|x', '16401|0|82|a', '16401|0|82|b', '16600|1', '11001|5']))
        # object gateway address entries (two independent vendor projects) and an input without a design
        grep_ = {'problems': [], 'assumptions': [], 'reconstructed': {}}
        gbody = ['10044|0|0|0||0|7003||']
        gdone = apply_settings(gbody, ['8180|7003|"192.0.2.1"|"192.0.2.2"|"123"' + '|""' * 12],
                               type('O', (), {'src_of_rt': {}, 'tables': DEFAULT_TABLES})(), grep_, None)
        gf = gbody[0].split('|')
        nodes = apply_design(['10005|x', '17101|y', '11001|5'], [], {}, grep_, None, 0, None)[0]
        nouser = user_lines({'hs_users': project_model.read(['8005|1|"a"|"a"|"a"|1|0|1|300|0|0|1|1|0|1|0|0|0|"1"|1|0|1|1|1|0'])['hs_users']},
                            '0', 500, grep_)
        checks.append(('object gateway entries rebuilt; no design in the input removes the template design and '
                       'users get no start page',
                       '8180' in gdone and gf[5] == '1' and gf[9:14] == ['1', '192.0.2.1', '192.0.2.2', '123', '0']
                       and gf[7] == gf[8] == gf[29] == '1'
                       and nodes == ['11001|5'] and len(nouser) == 1 and nouser[0].split('|')[30:32] == ['0', '0']))
        # every content family a mapping rule writes is first removed from the template, so a template that holds
        # such content (an IP telegram, a camera, ...) cannot leave duplicates; settings (10xxx), the status list and
        # the design/visu families are replaced in place by their own code
        written = {c for r in mapping_profiles.get('4.4')['rules'] for c in r['source'] if c.isdigit()}
        content = {c for c in written if not 10000 <= int(c) < 11000 and c not in ('16400', '16401', '16403')
                   and not c.startswith(('17', '18'))}
        checks.append(('every content family the rules write is removed from the template first',
                       content <= set(SAMPLE_CONTENT) and {'22000', '22500'} <= content))
        # IP telegrams (experiments.py ip_telegram): the demo layout (numbers grow by 1 + parts) keeps each
        # telegram with its parts; list entries and logic commands name them by reference
        irep = {'problems': [], 'reconstructed': {}}
        im = project_model.read(['4010|1|0', '4011|1|2|0|8|5|3',
                                 '8140|1|"192.0.2.1"|55555|2|0', '8141|1|1|"414243"|0|0',
                                 '8140|3|"192.0.2.2"|4000|1|0', '8141|3|1|"7C"|0|0', '8141|3|2|"%.1f"|3|1',
                                 '8150|1|55554|2|"192.0.2.0"|"255.255.255.0"|""|0', '8151|1|4|""|4|0|0|0|1',
                                 '8153|1|""'])
        iobj = type('O', (), {'src_of_rt': {'3': '900', '4': '901'}})()
        il, iref, idone = ip_telegram_lines(im, iobj, irep, 70000)
        ilist = list_lines(im, iobj, irep, SourceIds(80000, set(), {}))
        iref_all = {'ip_telegrams': iref, 'lists': {'1': im['lists'][0]['_source_id']}}
        icmd = resolve_archive_refs(
            ['20200|7|0|11|0|' + ARCHIVE_REF % ('ip_send', '3', '') + '|0',
             '20200|8|0|7|' + ARCHIVE_REF % ('run_list', '1', '') + '|0'] + ilist, iref_all, irep)
        checks.append(('IP telegrams to send and receive rebuilt, each followed by its parts; commands and list '
                       'entries resolved',
                       il == ['22500|70001|0|0|Recovered IP telegram 1|0|1|192.0.2.1|55555|0',
                              '22501|1|70001|0||2|414243|0|0',
                              '22500|70002|0|0|Recovered IP telegram 3|0|0|192.0.2.2|4000|0',
                              '22501|1|70002|0||2|7C|0|0', '22501|1|70002|0||4|1|900|1',
                              '22000|70003|0|0|Recovered IP receive 1|0|1|1|55554|192.0.2.0|255.255.255.0|||0',
                              '22004|2|70003|0||4|0|901|0|0|0|1']
                       and icmd[0] == '20200|7|0|11|0|70002|0' and icmd[1] == '20200|8|0|7|%s|0' % iref_all['lists']['1']
                       and icmd[3] == '19002|%s|0|11|2|0|0|0|70002|0' % iref_all['lists']['1']
                       and {'8140', '8141', '8150', '8151', '8153'} <= idone and not irep['problems']))
        # command lists from 8115/8116/8117 (experiments.py command_list)
        crep = {'problems': [], 'reconstructed': {}}
        cm = project_model.read(['8115|1|259|0', '8116|1|1|"Up"', '8116|1|2|"Down"', '8117|1|1|1|1|3|1',
                                 '8117|1|2|1|2|3|4', '8115|2|5|4', '8117|2|1|1|7|3'])
        cobj = type('O', (), {'src_of_rt': {'3': '900', '4': '901'}})()
        cl = command_list_lines(cm, cobj, crep, 50000)
        checks.append(('command lists: 14030 with mode/object, texts by position, set and copy commands; '
                       'unconfirmed kind reported',
                       cl == ['14030|50000|0|0|Recovered command list 1|259|0|0', '14031|50001|50000|0|Up|1|1',
                              '14032|50001|0|0|900|0|1|1', '14031|50002|50000|0|Down|1|2',
                              '14032|50002|0|0|900|1|901|1', '14030|50003|0|0|Recovered command list 2|5|1|901',
                              '14031|50004|50003|0||1|1']
                       and len(crep['problems']) == 2))
        # cameras, camera archives and a camera command (experiments.py cameras)
        cm = project_model.read(['1040|1|"CAM2700"|"h.invalid"|"/a.jpg"|1|0|200|640|480|80|3|"u"|"p"',
                                 '1040|2|"X"|"g.invalid"|"/b.jpg"|2|1|200|575|324|80|10|""|""',
                                 '8024|1|"CAMA900"|"CAMA900"|""|2|110|48|20|512000', '8024|2|"K"|"K"|""|7|111|1|2|3'])
        crep = {'problems': [], 'reconstructed': {}}
        crefs = {}
        cl, cdone = archive_lines(cm, type('O', (), {'src_of_rt': {}})(), crep, 60000, [], set(), {}, crefs)
        cam_lines = [l for l in cl if l.startswith(('15000|', '16100|'))]
        cmd = resolve_archive_refs(['20200|7|0|2|' + ARCHIVE_REF % ('camera_archive', '1', '')], crefs, crep)
        checks.append(('cameras and camera archives rebuilt; IDs from the keys; mode one lower; user data flag; '
                       'camera command resolved; archive on an unknown camera reported',
                       cam_lines == ['15000|2700|Recovered camera 1|h.invalid|/a.jpg|0|0|CAM2700|200|640|480|80|3|1|u|p',
                                     '15000|60000|Recovered camera 2|g.invalid|/b.jpg|1|1|X|200|575|324|80|10|0||',
                                     '16100|900|Recovered camera archive 1|60000|48|20|CAMA900|CAMA900||110|512000']
                       and cmd == ['20200|7|0|2|900'] and {'1040', '8024'} <= cdone
                       and any('camera 7' in p for p in crep['problems'])))
        # diagram from 8090-8094 (experiments.py diagram), synthetic values
        drt = ['8090|1|1|1|2|0|0|0|0|0|1' + '|0' * 15, '8091|1|"t1"|""|""|""|"Line one"|""|""|""|""|""',
               '8092|1|800|600|0.7|60|"%H:%M"|2|2' + '|"6x13"|"010000"' + '|"6x10"|"000000"' * 6,
               '8093|1|"FFFFFF"|"000000"|"FF8080"|"FF8080"|"0080FF"|"00C400"|"C000C0"|"C08040"|"FFFF80"|""|""|""|1|0|0|1',
               '8094|1|0|0|0|0|0|0|1|1|0|0|0|0|0']
        drep = {'problems': [], 'reconstructed': {}}
        dl = diagram_lines(project_model.read(drt), {'1': '777'}, drep, 900)[0].split('|')
        checks.append(('diagram rebuilt from 8090-8094: archive, member, colours BGR, size, fonts, flags',
                       len(dl) == 99 and dl[5] == '777' and dl[17] == '2' and dl[19] == '8421631'
                       and dl[20] == 'Line one' and dl[58] == 't1' and dl[61:64] == ['800', '600', '6']
                       and dl[70] == '1' and dl[69] == '1' and dl[22] == '1' and dl[83] == '16777215'
                       and drep['problems'] == []))
        # sequences and archives keep the source ID their QuadClient register names, unless it is taken
        reg = quad_source_ids({QC + 'SYSTEM/TRANS_SEQUENZ.TXT': b'1280|7\r\n900|8\r\n'}, 'TRANS_SEQUENZ')
        ids = SourceIds(60000, {900}, reg)
        checks.append(('source IDs from the QuadClient registers kept when free, else new',
                       reg == {'7': '1280', '8': '900'} and [ids.get('7'), ids.get('8'), ids.get('9')]
                       == ['1280', '60000', '60001'] and ids.kept == 1))
        try:
            generate(tmp / 'in.dat', tmp / 'base.hs3', tmp / 'out', 'nx', names='guess')
            checks.append(('unknown naming policy refused', False))
        except GenerateError:
            checks.append(('unknown naming policy refused', True))
        try:
            generate(tmp / 'in.dat', tmp / 'base.hs3', tmp / 'out', 'ph', placeholders='invent')
            checks.append(('unknown placeholder policy refused', False))
        except GenerateError:
            checks.append(('unknown placeholder policy refused', True))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    names = {'prg_to_hs3: ' + n for n, _ in checks}
    missing = [t for r in mapping_profiles.get('4.4')['rules'] for t in r['tests'] if t.startswith('prg_to_hs3: ')
               and t not in names]
    checks.append(('every test named by a mapping rule exists', not missing))
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    if missing:
        print('     missing:', missing)
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('source', help='prg_decode output folder (or its projection.json), or a PRG.DAT')
    ap.add_argument('--needs', action='store_true',
                    help='only list what the input needs from outside (design, logic modules) and stop')
    ap.add_argument('--design-dir', action='append', default=[],
                    help='folder with a design the user supplies (client.hsc, ico/, visubg/), or a folder of such '
                         'folders; used before an installed design (repeatable)')
    ap.add_argument('--hsl-dir', action='append', default=[],
                    help='folder with logic module files <ID>_<name>.hsl the user supplies (repeatable)')
    ap.add_argument('--catalogue', default='default',
                    help='dependency catalogue (default: catalogue/catalogue.json; "none" for none). It classifies '
                         'the dependencies; it never changes what is generated')
    ap.add_argument('--interactive', action='store_true',
                    help='before generating, show the checklist of source files and ask: supply a folder, rescan, '
                         'continue, experimental reconstruction or cancel')
    ap.add_argument('--decisions', help='write the outcome of --interactive to this JSON file')
    ap.add_argument('--base', help='HS3 of a project created by Expert from the sample template')
    ap.add_argument('--out', help='folder for the new project')
    ap.add_argument('--name', default='Recovered', help='project name (default %(default)s)')
    ap.add_argument('--report', help='write the JSON report to this new file')
    ap.add_argument('--expert', help='Expert program folder (for tz.dat, the logic library and QuadConfig templates)')
    ap.add_argument('--templates', help='QuadConfig template folder (quad/templates/data), if not found via --expert')
    ap.add_argument('--blank', help='HS3 of an empty project created by Expert 4.4 (source of the system objects)')
    ap.add_argument('--placeholders', choices=PLACEHOLDER_POLICIES, default='create',
                    help='objects for QuadClient links the program never contained: create neutral placeholders '
                         '(default; QuadConfig needs them) or omit them')
    ap.add_argument('--names', choices=NAME_POLICIES, default='observed',
                    help='object, worksheet and block names: from observed QuadClient semantics (default), also from '
                         'inferred semantics (marked "Recovered (inferred)"), or the v0.2.0 neutral names')
    ap.add_argument('--lang', default='en', help='language of template and logic-module texts (default %(default)s)')
    ap.add_argument('--semantics', help='write the QuadClient semantic model (JSON) to this new file; it holds '
                                        'installation data, keep it local')
    ap.add_argument('--allow-damaged-input', action='store_true',
                    help='generate even if the input fails its integrity checks (reported)')
    ap.add_argument('--allow-unverified-version', action='store_true',
                    help='generate even if the input was compiled by an unverified Expert version (reported)')
    ap.add_argument('--self-test', action='store_true', help='run the synthetic regression tests')
    if argv is None and '--self-test' in sys.argv[1:] or argv and '--self-test' in argv:
        return run_self_test()
    args = ap.parse_args(argv)
    dec = None
    if args.interactive:
        try:
            dec = resolve_dependencies(args.source, args.expert, args.design_dir, args.hsl_dir, args.templates,
                                       args.catalogue, args.decisions)
        except (GenerateError, prg_decode.DecodeError, OSError, ValueError) as exc:
            print('ERROR:', exc, file=sys.stderr)
            return 1
        except (EOFError, KeyboardInterrupt):
            print('\ncancelled', file=sys.stderr)
            return 2
        if dec['decision'] == 'cancel':
            print('cancelled: nothing generated')
            return 2
        if args.needs or not (args.base and args.out):
            print('decision: %s' % dec['decision'])
            return 0
        args.design_dir, args.hsl_dir, args.templates = dec['design_dirs'], dec['hsl_dirs'], dec['templates']
    elif args.needs:
        try:
            need = requirements(args.source, args.expert, args.design_dir, args.hsl_dir, args.templates,
                                args.catalogue)
        except (GenerateError, prg_decode.DecodeError, OSError, ValueError) as exc:
            print('ERROR:', exc, file=sys.stderr)
            return 1
        if args.report:
            with open(args.report, 'x', encoding='utf-8') as fh:
                fh.write(json.dumps(need, indent=1, ensure_ascii=False) + '\n')
        print(needs_text(need))
        return 2 if need['asks'] else 0
    if not args.base or not args.out:
        ap.error('--base and --out are required unless --needs is given')
    try:
        report = generate(args.source, args.base, args.out, args.name, args.expert, args.templates, args.blank,
                          args.allow_damaged_input, args.allow_unverified_version, args.placeholders, args.names,
                          args.lang, args.design_dir, args.hsl_dir,
                          dec['rejected_supplied'] if dec else (), dec['use_input_definitions'] if dec else (), dec)
    except ResearchCase as exc:
        print('RESEARCH CASE:', exc, file=sys.stderr)
        if args.report:
            with open(args.report, 'x', encoding='utf-8') as fh:
                fh.write(json.dumps({'tool': TOOL, 'tool_version': TOOL_VERSION, 'research_case': exc.research},
                                    indent=1, ensure_ascii=False) + '\n')
            print('research report written to', args.report, file=sys.stderr)
        return 3
    except (GenerateError, prg_decode.DecodeError, hs3_source.SourceError, quad_project.QuadError, OSError) as exc:
        print('ERROR:', exc, file=sys.stderr)
        return 1
    model = report.pop('semantics_model', None)
    if args.semantics and model is not None:
        with open(args.semantics, 'x', encoding='utf-8') as fh:
            json.dump(model, fh, indent=1, ensure_ascii=False)
    text = json.dumps(report, indent=1, ensure_ascii=False)
    if args.report:
        with open(args.report, 'x', encoding='utf-8') as fh:
            fh.write(text + '\n')
    print(json.dumps({k: report[k] for k in ('reconstructed', 'left_out_record_types')}, indent=1))
    print('%d problem(s)' % len(report['problems']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
