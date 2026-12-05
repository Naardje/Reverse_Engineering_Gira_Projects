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
import json
import pathlib
import re
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / '02-decoding'))
import hs3_source  # noqa: E402
import visu_design  # noqa: E402
import quad_project  # noqa: E402
import logic_library  # noqa: E402
import recon_checks  # noqa: E402
import quad_semantics  # noqa: E402
import prg_decode  # noqa: E402

TOOL = 'prg_to_hs3'
TOOL_VERSION = '0.3.0'
GENERATED_MIN = 1000000000          # runtime IDs from QuadConfig template logic; regenerated, never written

# Source datatype code -> runtime datatype code (controlled compilations, see FORMAT-NOTES.md).
SOURCE_TO_RUNTIME_TYPE = {0: 1, 1: 2, 3: 4, 4: 10, 8: 14, 10: 22, 13: 16}
RUNTIME_TO_SOURCE_TYPE = {v: k for k, v in SOURCE_TO_RUNTIME_TYPE.items()}

# Base-template record families that hold sample content and are replaced or dropped.
SAMPLE_CONTENT = ('11001', '11002', '11003', '11004', '12001', '12101', '13001', '14020', '14030', '14031',
                  '14032', '15000', '16100', '16200', '16201', '16300', '16301', '18001', '18002', '18004',
                  '18005', '18101', '19001', '19002', '20100', '20101', '20105', '20107', '20108', '20109',
                  '20110', '20111', '20200', '22700', '22701', '25201', '99002', '99008')


class GenerateError(RuntimeError):
    pass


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
    def __init__(self, base_body, records, quad_names, report, system_body=None, semantic_names=None):
        self.report = report
        rt = [fields(l) for l in records if l.startswith('4000|')]
        rt = [f for f in rt if int(f[1]) < GENERATED_MIN]
        rt.sort(key=lambda f: int(f[1]))
        ids = [int(f[1]) for f in rt]
        if ids != list(range(1, len(ids) + 1)):
            raise GenerateError('runtime object IDs are not 1..N; this layout is not supported yet')
        self.runtime = rt
        self.system = [f for f in hs3_source.records(system_body or base_body, '11001')
                       if f[1].isdigit() and int(f[1]) < 1000 and f[2].startswith('System\\')]
        slots = next((l for l in (system_body or base_body) if l.startswith('10002|')), '')
        self.src_roles = set(slots.split('|')[2:]) - {'', '0'}
        self.rt_roles = set(next((l for l in records if l.startswith('4005|')), '').split('|')[1:]) - {'', '0'}
        self.quad_names = quad_names
        self.semantic_names = semantic_names           # runtime ID -> semantic name entry, or None (legacy names)
        self.src_of_rt = {}
        self.kind_of_src = {}
        self.lines = []

    def build(self, preferred_ids, reserved=()):
        """preferred_ids: runtime ID -> source ID the QuadClient registers use (tags). reserved: IDs the QuadClient
        project links to; a newly allocated ID never takes one, so a link cannot silently reach another object."""
        # A template system object stands for the runtime object at the same position only if datatype, value
        # fields and status-slot role agree (recon_checks.system_object_mismatch); the first mismatch ends them.
        n_sys, why = 0, None
        for sysrec, rt in zip(self.system, self.runtime):
            why = recon_checks.system_object_mismatch(sysrec, rt, self.src_roles, self.rt_roles, SOURCE_TO_RUNTIME_TYPE)
            if why:
                break
            n_sys += 1
        self.report['system_objects'] = {'template': len(self.system), 'matched': n_sys,
                                         'first_mismatch': None if n_sys == len(self.system) else
                                         {'template_id': self.system[n_sys][1], 'reason': why or 'fewer runtime objects'}}
        if n_sys < len(self.system):
            self.report['problems'].append('only %d of %d template system objects match the first runtime objects '
                                           '(template object %s: %s); the rest are rebuilt as ordinary objects'
                                           % (n_sys, len(self.system), self.system[n_sys][1], why or 'no runtime object'))
        taken = set()
        for sysrec, rt in zip(self.system[:n_sys], self.runtime):
            self.src_of_rt[rt[1]] = sysrec[1]
            self.kind_of_src[sysrec[1]] = '11001'
            taken.add(int(sysrec[1]))
            self.lines.append('|'.join(sysrec))
        # A preferred ID (QuadClient tag) is used only when it is unique and not a system object's ID; otherwise
        # the object gets a free ID and the QuadClient link to it is reported as broken.
        self.collisions = []
        system_ids = set(taken)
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
        for rt in self.runtime[n_sys:]:
            rid = rt[1]
            sid = allocate(rid)
            external = rt[2] == '1'
            ga = unq(rt[4])
            rtype = int(rt[3])
            stype = RUNTIME_TO_SOURCE_TYPE.get(rtype)
            if stype is None:
                unknown_types.setdefault(rtype, []).append(int(rid))
                continue
            entry = self.semantic_names.get(int(rid)) if self.semantic_names is not None else None
            if entry:
                name = semantic_object_name(entry, rid, ga, external)
            else:
                label = self.quad_names.get(sid, '') if self.semantic_names is None else ''
                folder = ('Recovered KNX\\%s\\' % ga.split('/')[0]) if external else 'Recovered internal\\'
                name = '%s%s KO %s%s' % (folder, ga if external else '', rid, (' ' + label) if label else '')
                name = name.replace('|', '/').replace('\r', ' ').replace('\n', ' ')
            key = rt[19]
            src = ['11002' if external else '11001', sid, name, str(stype),
                   unq(rt[5]), unq(rt[6]), unq(rt[7]), unq(rt[8]), unq(rt[9]).replace('_', ','), 'COBJ' + sid, 'COBJ' + sid, '', '', '1',
                   ga if external else '', rt[10], rt[11], rt[12], rt[13],
                   '1' if key not in ('0', '') else '0', key if key not in ('', '0') else '0', rt[20], rt[21]]
            for i in (14, 15, 16, 17):
                if unq(rt[i]) != '':
                    self.report['problems'].append('object %s: runtime field %d (%r) has no known source field' % (rid, i, rt[i]))
            if rt[18] != '0':
                self.report['problems'].append('object %s: runtime field 18 (%r) has no known source field' % (rid, rt[18]))
            self.src_of_rt[rid] = sid
            self.kind_of_src[sid] = src[0]
            self.lines.append('|'.join(src))
        for t, rids in unknown_types.items():
            self.report['problems'].append('runtime datatype %d has no known source code; %d object(s) left out: %s'
                                           % (t, len(rids), rids[:10]))
        return self.lines


# Runtime 8005 field -> source 13001 field, from controlled compiles (one source field changed at a time).
USER_FIELDS = {5: 6, 6: 7, 7: 8, 8: 9, 9: 10, 10: 11, 11: 12, 12: 13, 13: 14, 14: 15, 15: 16,
               16: 23, 17: 24, 19: 26, 20: 27, 21: 28, 22: 29, 23: 22}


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


def user_lines(records, page_id, first_id, report):
    """HomeServer users (runtime 8005) -> source 13001, with the template's start page.

    Names, password, PIN and the permission flags are restored. Two runtime flags (8005 last field and 8013
    field 7) follow from no user field and come out as Expert sets them."""
    rows = [fields(l) for l in records if l.startswith('8005|')]
    if not rows:
        return []
    if page_id is None:
        report['problems'].append('%d HomeServer user(s) left out: the template has no start page' % len(rows))
        return []
    out = []
    for n, r in enumerate(rows):
        if len(r) < 25:
            report['problems'].append('HomeServer user %s: unexpected record length, left out' % r[1])
            continue
        login, name, password, pin = unq(r[2]), unq(r[3]), unq(r[4]), unq(r[18])
        if any('|' in v for v in (login, name, password, pin)):
            report['problems'].append('HomeServer user %s: "|" in a text field, left out' % r[1])
            continue
        f = ['13001', str(first_id + n), login, login, name, password] + ['0'] * 31
        f[17] = f[18] = '.'
        for rt, src in USER_FIELDS.items():
            f[src] = r[rt]
        f[25] = pin
        f[30] = '2'                                       # start point: visu page
        f[31] = page_id
        out.append('|'.join(f))
    report['reconstructed']['hs_users'] = len(out)
    return out


def alias_lines(records, objects, report):
    by_ga = {}
    for rt in objects.runtime:
        if rt[2] == '1':
            by_ga.setdefault(unq(rt[4]), rt[1])
    out = []
    for l in records:
        if not l.startswith('4002|'):
            continue
        f = fields(l)
        owner = objects.src_of_rt.get(f[1])
        target_rt = by_ga.get(unq(f[2]))
        target = objects.src_of_rt.get(target_rt) if target_rt else None
        if not owner or not target:
            report['problems'].append('alias %s -> %s: owner or target object not found; left out' % (f[1], unq(f[2])))
            continue
        out.append('11004|0|%s|%s' % (owner, target))
    return out


# --------------------------------------------------------------------------- logic

class Logic:
    """Runtime logic (6001/6003/6004/6005) -> worksheets (20100-20111, 20200), one sheet per connected group."""

    def __init__(self, records, objects, report, first_id, labels=None):
        # labels (names only, never bindings): {'sheets': {first instance: title}, 'modules': {id: name},
        # 'objects': {runtime ID: short label}}
        self.labels = labels or {}
        self.report = report
        self.objects = objects
        self.next_id = first_id
        self.inst = {}
        self.inputs = {}
        self.outputs = {}
        self.commands = {}
        for l in records:
            code = l.split('|', 1)[0]
            if code not in ('6001', '6003', '6004', '6005'):
                continue
            f = fields(l)
            if int(f[1]) >= GENERATED_MIN:
                continue                                     # QuadConfig template logic, regenerated
            if code == '6001':
                self.inst[f[1]] = f
            elif code == '6003':
                self.inputs.setdefault(f[1], []).append(f)
            elif code == '6004':
                self.outputs.setdefault(f[1], []).append(f)
            else:
                self.commands.setdefault((f[1], f[2]), []).append(f)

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
        for i, ins in self.inputs.items():
            for f in ins:
                if f[4] == '3' and f[5] in parent and i in parent:
                    parent[find(i)] = find(f[5])
        out = {}
        for i in sorted(self.inst, key=int):
            out.setdefault(find(i), []).append(i)
        return sorted(out.values(), key=lambda g: int(g[0]))

    def obj(self, rid, what):
        sid = self.objects.src_of_rt.get(rid)
        if sid is None:
            self.report['problems'].append('logic: %s refers to object %s, which is not reconstructed' % (what, rid))
        return sid

    # Runtime 6005 command kind (field 4) -> source 20200 (operation, entry type). Pairs taken from
    # the vendor sample project: 1 = set a fixed value, 2 = copy the value of another object,
    # 4/5 = value-less operations (entry type 4).
    COMMANDS = {'1': ('0', '2'), '2': ('1', '2'), '4': ('3', '4'), '5': ('4', '4')}

    def command_line(self, entry, c, block):
        """One runtime command record -> a 20200 line, or None (reported)."""
        text = '|'.join(c)
        if len(c) < 6 or c[3] != '1' or c[4] not in self.COMMANDS:
            self.report['problems'].append('logic: command %s has an unknown form' % text)
            return None
        sid = self.obj(c[5], 'command of block %s' % block)
        if sid is None:
            return None
        op, kind = self.COMMANDS[c[4]]
        if kind == '4':
            value = ''
        elif len(c) < 7:
            self.report['problems'].append('logic: command %s has no value' % text)
            return None
        elif c[4] == '2':
            value = self.obj(c[6], 'value source of a command of block %s' % block)
            if value is None:
                return None
        else:
            value = unq(c[6])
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
                mname = self.labels.get('modules', {}).get(f[2])
                block = ('Runtime %s - %s (module %s)' % (i, mname, f[2])) if mname else ('Runtime %s - module %s' % (i, f[2]))
                lines.append('20101|%s|%s|0|%s|500|%d|%s|0|0|0|0' % (ids[i], ws, _encodable(block[:120]), y, f[2]))
                ko_inputs = [b for b in self.inputs.get(i, []) if b[4] == '2']
                if ko_inputs:
                    box = self.new_id()
                    lines.append('20107|%s|%s|0|KO inputs %s|30|%d|%d|0' % (box, ws, i, y, len(ko_inputs)))
                    for pos, b in enumerate(ko_inputs, 1):
                        sid = self.obj(b[5], 'input %s of block %s' % (b[2], i))
                        if sid is None:
                            continue
                        lines.append('20108|0|%s|%s||%d|2|%s' % (ws, box, pos, sid))
                        lines.append('20105|0|%s|0|%s|%d|%s|%d|%s' % (ws, ids[i], int(b[2]) - 1, box, pos - 1, b[3]))
                for b in self.inputs.get(i, []):
                    # field 3 is the connection flag that the source keeps in the last 20105 field
                    if b[3] not in ('0', '1') or (b[3] == '1' and b[4] == '1'):
                        self.report['problems'].append('logic: block %s input %s has field 3 = %s (unknown meaning)' % (i, b[2], b[3]))
                    if b[4] == '1':
                        value = unq(b[5])
                        if '|' in value:
                            self.report['problems'].append('logic: constant with "|" for block %s left out' % i)
                            continue
                        lines.append('20111|0|%s|%s||%d|%s' % (ws, ids[i], int(b[2]) - 1, value))   # input index from 0
                    elif b[4] == '3':
                        src = ids.get(b[5])
                        if src is None or len(b) < 7:
                            self.report['problems'].append('logic: block %s input %s from unknown block %s' % (i, b[2], b[5]))
                            continue
                        lines.append('20105|0|%s|0|%s|%d|%s|%d|%s' % (ws, ids[i], int(b[2]) - 1, src, int(b[6]) - 1, b[3]))
                    elif b[4] != '2':
                        self.report['problems'].append('logic: block %s input %s has unknown kind %s' % (i, b[2], b[4]))
                outs = self.outputs.get(i, [])
                cmds = sorted({k[1] for k in self.commands if k[0] == i}, key=int)
                if outs or cmds:
                    box = self.new_id()
                    lines.append('20109|%s|%s|0|KO outputs %s|1050|%d|%d|0' % (box, ws, i, y, len(outs) + len(cmds)))
                    pos = 0
                    for o in outs:
                        sid = self.obj(o[3], 'output %s of block %s' % (o[2], i))
                        if sid is None:
                            continue
                        pos += 1
                        olabel = self.labels.get('objects', {}).get(int(o[3]))
                        entry_name = ('KO %s %s' % (o[3], olabel)) if olabel else 'KO %s' % o[3]
                        lines.append('20110|%s|%s|%s|%s|%d|1|%s|0' % (self.new_id(), ws, box,
                                                                      _encodable(entry_name[:80]), pos, sid))
                        lines.append('20105|0|%s|0|%s|%d|%s|%d|0' % (ws, box, pos - 1, ids[i], int(o[2]) - 1))
                    for out in cmds:
                        pos += 1
                        entry = self.new_id()
                        lines.append('20110|%s|%s|%s|Commands %s:%s|%d|1|0|1' % (entry, ws, box, i, out, pos))
                        lines.append('20105|0|%s|0|%s|%d|%s|%d|0' % (ws, box, pos - 1, ids[i], int(out) - 1))
                        for c in self.commands[(i, out)]:
                            line = self.command_line(entry, c, i)
                            if line:
                                lines.append(line)
        return lines



# --------------------------------------------------------------------------- project settings

INTERNET_RUNTIME_TO_SOURCE = {3: 6}      # only "router, permanent connection" observed so far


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


# Settings that compile to a copy of fields of one source record: runtime code -> [(source code, first source
# field, first runtime field, number of fields)]. Offsets measured on the vendor sample project.
SETTING_COPIES = {
    '4044': [('10009', 2, 1, 4)],                   # language / display settings
    '4120': [('10016', 2, 1, 10)],                  # message archive column titles
    '8023': [('10020', 2, 1, 2)],
    '8053': [('10014', 2, 1, 1), ('10019', 2, 2, 18)],  # login list: length, column titles
    '8054': [('10015', 2, 1, 4)],
    '8055': [('10017', 2, 1, 3)],
    '8061': [('10018', 2, 1, 23)],                  # bus monitor titles, part 1
    '8068': [('10018', 25, 1, 11)],                 # bus monitor titles, part 2
    '8080': [('10027', 2, 1, 6)],                   # list retrieval page texts
    '8081': [('10026', 2, 1, 7)],                   # login page texts
    '8118': [('10037', 5, 1, 2)],                   # geographic coordinates
    '8121': [('10035', 5, 1, 3)],
}


def apply_settings(body, records, objects, report, expert_root):
    """Confirmed runtime -> source settings (see FORMAT-NOTES.md). Returns the set of runtime codes handled."""
    rec = {}
    for l in records:
        rec.setdefault(l.split('|', 1)[0], []).append(fields(l))
    done = set()
    one = lambda c: rec[c][0] if len(rec.get(c, [])) == 1 else None
    for code, copies in SETTING_COPIES.items():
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
        inet = INTERNET_RUNTIME_TO_SOURCE.get(int(r[1]))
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
    if r and _set(body, '10044', {5: '1', 6: unq(r[1])}, report, 'object gateway'):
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
    return done


# --------------------------------------------------------------------------- network requests

SEGMENT_TYPE = {('8131', '1'): '2', ('8132', '1'): '2', ('8132', '2'): '0'}   # runtime -> source segment type


def network_lines(records, report, next_id):
    """IP requests: runtime 8130 (endpoint) with 8131 (send) / 8132 (receive) segments -> 22700 / 22701."""
    ends, segs = [], {}
    for l in records:
        code = l.split('|', 1)[0]
        if code == '8130':
            ends.append(fields(l))
        elif code in ('8131', '8132'):
            f = fields(l)
            segs.setdefault(f[1], []).append((code, f))
    out = []
    for e in ends:
        if len(e) != 5 or e[4] != '500000':
            report['problems'].append('IP request %s: layout %r not seen before; left out' % (e[1], '|'.join(e)[:60]))
            continue
        rid = str(next_id)
        next_id += 1
        host, port = unq(e[2]), unq(e[3])
        out.append('22700|%s|0|0|Recovered request %s|%s|%s|0||http://%s:%s/||0|||0|0||0|0' % (rid, e[1], host, port, host, port))
        for code, f in segs.get(e[1], []):
            typ = SEGMENT_TYPE.get((code, f[2]))
            tail = f[4:]
            if typ is None or any(t != '0' for t in tail):
                report['problems'].append('IP request %s: segment %r not supported; left out' % (e[1], '|'.join(f)[:60]))
                continue
            data = unq(f[3]) or '0'
            if code == '8131':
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
    designs = sorted(int(m.group(1)) for k in files for m in [re.match(QC + r'CLIENT/DESIGN_(\d)/', k)] if m)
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
        rtype = SOURCE_TO_RUNTIME_TYPE[int(typ)]
        lo, hi, step = {1: ('0', '1', '0'), 2: ('0', '100', '0'), 4: ('-671088', '670760', '0'),
                        10: ('0', '255', '0'), 14: ('0', '2147483647', '0'), 16: ('0', '15', '0')}.get(rtype, ('0', '1', '0'))
        out.append('|'.join(['11001', tag, 'Recovered internal\\Placeholder for QuadClient tag %s' % tag, typ,
                             '' if rtype == 22 else '0', lo, hi, step, '', 'COBJ' + tag, 'COBJ' + tag, '', '', '1', '',
                             '0', '0', '0', '0', '0', '0', '0', '0']))
        objects.kind_of_src[tag] = '11001'
    return out


# --------------------------------------------------------------------------- project

def list_lines(records, objects, report, first_id):
    """Runtime lists 4010 (header) / 4011 (entry: object + value) -> source 19001 / 19002. The pairing is one
    to one in the vendor sample project; the list names are not compiled, so neutral names are written."""
    heads = [l.split('|') for l in records if l.startswith('4010|')]
    entries = [l.split('|') for l in records if l.startswith('4011|')]
    ids, lines, next_id = {}, [], first_id
    for h in heads:
        if len(h) != 3 or h[2] != '0':
            report['problems'].append('list %s: header %s has an unknown form' % (h[1], '|'.join(h)))
        ids[h[1]] = str(next_id)
        lines.append('19001|%d|Recovered lists\\List %s|0' % (next_id, h[1]))
        next_id += 1
    for e in entries:
        lid = ids.get(e[1])
        if lid is None or len(e) != 8 or e[3:6] != ['0', '1', '1']:
            report['problems'].append('list entry %s has an unknown form' % '|'.join(e))
            continue
        sid = objects.src_of_rt.get(e[6])
        if sid is None:
            report['problems'].append('list %s refers to object %s, which is not reconstructed' % (e[1], e[6]))
            continue
        lines.append('19002|%s|0|0|%s|0|0|%s|0|%s|1' % (lid, e[2], sid, unq(e[7])))
    return lines


def decimals(fmt, report, what):
    """Runtime number format ("%.0f", "%0.1f") -> source number of decimals."""
    m = re.match(r'^%0?\.(\d+)f$', fmt)
    if not m:
        report['problems'].append('%s: number format %r unknown; 0 decimals written' % (what, fmt))
        return '0'
    return m.group(1)


def archive_lines(records, objects, report, first_id, base_body):
    """Runtime archives and lists -> source records (pairs from the vendor sample project):
    4100/4101 data archives -> 16200/16201, 4121/4122 message archives -> 16300/16301,
    4111 entries of the status list -> 16401 (in the template's status list 16400).
    Archive names are not compiled; neutral names are written. Returns (lines, handled codes)."""
    rec = {}
    for l in records:
        rec.setdefault(l.split('|', 1)[0], []).append(fields(l))
    lines, done, next_id = [], set(), first_id
    obj = objects.src_of_rt

    def src_obj(rid, what):
        sid = obj.get(rid)
        if sid is None:
            report['problems'].append('%s refers to object %s, which is not reconstructed' % (what, rid))
        return sid

    ids = {}
    for r in rec.get('4100', []):
        ids[r[1]] = str(next_id)
        lines.append('16200|%d|Recovered archive %s|%s|%s|1|%s|%s' % (next_id, r[1], r[2], r[3], r[4], r[5]))
        next_id += 1
    for r in rec.get('4101', []):
        sid = src_obj(r[4], 'archive %s' % r[1])
        if r[1] in ids and sid:
            lines.append('16201|0|%s|%s|%s|%s|%s|%s' % (ids[r[1]], unq(r[2]), sid,
                                                       decimals(unq(r[5]), report, 'archive %s' % r[1]), unq(r[3]), r[6]))
    ids = {}
    for r in rec.get('4121', []):
        ids[r[1]] = str(next_id)
        lines.append('16300|%d|Recovered message archive %s|%s|%s' % (next_id, r[1], r[2], r[3]))
        next_id += 1
    for r in rec.get('4122', []):
        if r[1] in ids:
            lines.append('16301|%d|%s|%s|%s|%s|%s|%s' % (next_id, ids[r[1]], unq(r[3]), unq(r[4]), unq(r[5]), r[6], r[7]))
            next_id += 1
    done |= {'4100', '4101', '4121', '4122'}
    lists = [f for f in hs3_source.records(base_body, '16400')]
    heads = rec.get('4110', [])
    if heads and len(lists) == len(heads) == 1:
        for r in rec.get('4111', []):
            sid = src_obj(r[3], 'status list entry %s' % unq(r[2]))
            if sid:
                lines.append('16401|0|%s|%s|%s|%s|%s' % (lists[0][1], unq(r[2]), sid,
                                                         decimals(unq(r[4]), report, 'status list'), unq(r[5])))
        done |= {'4110', '4111'}
    elif heads:
        report['problems'].append('%d status lists in the input, %d in the template; status lists kept from the '
                                  'template' % (len(heads), len(lists)))
    return lines, done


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


def apply_design(body, records, files, report, expert_root, first_id, objects):
    """Rebuild the visualisation design from the runtime (see visu_design.py). Returns (body, handled codes,
    (installed design folder, design name, extra image files) or None)."""
    det = visu_design.detect(records, expert_root) if expert_root else None
    if det is None:
        if any(l.startswith('8012|') for l in records):
            report['problems'].append('design: no Expert installation given (--expert); template design kept')
        return body, set(), None
    design, title, lang, lang_name, hsc = det
    if hsc is None:
        report['problems'].append('design %s is not installed in this Expert version; template design kept' % design)
        return body, set(), None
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
    report['reconstructed']['design'] = {'name': design, 'language': lang}
    # images the installed design does not have come from the input (the design folder is in the files)
    have = {f.name.upper() for f in (pathlib.Path(hsc).parent / 'ico').iterdir()} if (pathlib.Path(hsc).parent / 'ico').is_dir() else set()
    extra = {}
    for code, path in used.items():
        name = path.rsplit('/', 1)[-1]
        if name.upper() not in have:
            data = next((v for k, v in files.items() if k.upper() == path.upper()), None)
            if data is None:
                report['problems'].append('design: image %s is neither installed nor in the input' % path)
            else:
                extra[name] = data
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
        return
    why = []
    if not fw_ok:
        why.append('firmware %s' % det['firmware'])
    if not layout_ok:
        why.append('record layout differs from Expert %s' % ', '.join(verified))
    msg = ('input compiled by an unverified Expert version (%s); the record mappings were measured on Expert %s'
           % ('; '.join(why), ', '.join(verified)))
    if not allow_unverified:
        raise GenerateError(msg + '. Use --allow-unverified-version to generate anyway (results unverified)')
    report['problems'].append(msg + '; generated anyway (--allow-unverified-version)')


def generate(source, base_hs3, out_dir, name, expert_root=None, templates_dir=None, blank_hs3=None,
             allow_damaged_input=False, allow_unverified_version=False, placeholders='create', names='observed',
             lang='en'):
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
    check_version(records, files, report, allow_unverified_version)
    base_hs3 = pathlib.Path(base_hs3)
    base_dir = base_hs3.with_suffix('')
    header, base_body = hs3_source.read(base_hs3.read_bytes())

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
        model = quad_semantics.build_model(records, files, sem_templates,
                                           quad_semantics.load_module_names(expert_root, lang), lang)
    except quad_semantics.SemanticsError as exc:
        raise GenerateError('QuadClient semantic model: %s' % exc)
    model['investigation'] = quad_semantics.investigate(model)
    report['semantics_model'] = model                 # removed from the report by main(); see --semantics
    semantic = None if names == 'legacy' else quad_semantics.name_map(model, names)
    sm = model['summary']
    report['semantics'] = {
        'naming_policy': names, 'language': lang,
        'objects_named_observed': sm['objects_named_observed'], 'objects_named_inferred': sm['objects_named_inferred'],
        'objects_unnamed': sm['objects_unnamed'], 'names_written': 0 if semantic is None else len(semantic),
        'relations': dict(sm['relations']), 'findings': dict(sm['findings']),
        'unresolved_references': len(model['investigation']),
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
    objects = Objects(base_body, records, labels, report, system_body, semantic)
    reserved = set()
    if qin:
        reserved = set(quad_project.build(qin['client'], qin['plugin_xml'], qin['plugins'], qin['users'], {},
                                          qin['designs'], templates)[2])
    object_lines = objects.build(preferred, reserved)
    recovered_objects = len(object_lines)
    aliases = alias_lines(records, objects, report)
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
                       for s in model['logic_sheets'] if (s['title_inferred'] if names == 'inferred' else s['title'])},
            'objects': {rid: e['leaf'] for rid, e in semantic.items()},
        }
    logic = Logic(records, objects, report, (max(used) // 10000 + 1) * 10000, logic_labels)
    logic_lines = logic.build()
    report['reconstructed']['logic_blocks'] = len(logic.inst)
    report['reconstructed']['logic_sheets'] = sum(1 for l in logic_lines if l.startswith('20100|'))
    modules = sorted({f[2] for f in logic.inst.values()}, key=int)
    report['logic_modules_used'] = modules

    net = network_lines(records, report, logic.next_id + 10000)
    report['reconstructed']['ip_requests'] = sum(1 for l in net if l.startswith('22700|'))

    kept = [l for l in base_body if l.split('|', 1)[0] not in SAMPLE_CONTENT]
    page, background = start_page(base_body)
    users = user_lines(records, page.split('|')[1] if page else None, net_next_id(net, logic), report)
    if users:
        kept += [page, background] + users
    used = [int(l.split('|')[1]) for l in object_lines + logic_lines + net + users if l.split('|')[1].isdigit()]
    lists = list_lines(records, objects, report, (max(used) // 10000 + 2) * 10000)
    report['reconstructed']['lists'] = sum(1 for l in lists if l.startswith('19001|'))
    # Object records go where the template had its first object record, so runtime numbering is by file order.
    first = next((i for i, l in enumerate(kept) if l.split('|', 1)[0] > '11000'), len(kept))
    body = kept[:first] + object_lines + aliases + lists + logic_lines + net + kept[first:]
    # 10002 assigns system objects to the status slots of "Status/Steuerung" (runtime 4005, in another slot
    # order); a blank 4.4 project has the standard assignment, the sample template an older one.
    order = next((l for l in (system_body or []) if l.startswith('10002|')), None)
    if order:
        body = [order if l.startswith('10002|') else l for l in body]
    handled_settings = apply_settings(body, records, objects, report, expert_root)
    arch, handled_arch = archive_lines(records, objects, report, (max(used) // 10000 + 3) * 10000, base_body)
    if '4111' in handled_arch:
        body = [l for l in body if not l.startswith('16401|')]
    insert_by_code(body, arch)
    handled_settings |= handled_arch
    handled_settings |= text_settings(body, records, report)
    body, handled_design, design_copy = apply_design(body, records, files, report, expert_root,
                                                     (max(used) // 10000 + 4) * 10000, objects)
    handled_settings |= handled_design
    body = hs3_source.rename_body(body, name + '.hs3')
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
    target_hs3 = out_dir / (name + '.hs3')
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
        for fname, data in extra.items():
            p = target_dir / design / (fname if '/' in fname else 'ico/' + fname)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
    if qin:
        qfiles, qreport, links = quad_project.build(qin['client'], qin['plugin_xml'], qin['plugins'], qin['users'],
                                                    objects.kind_of_src, qin['designs'], templates)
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
        for m in modules:
            if m in present:
                continue
            if state.get(m) == 'differs':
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
    report['assets'] = asset_inventory(files, base_dir, target_dir, report)
    target_hs3.write_bytes(hs3_source.write(header, body, name + '.hs3'))
    recon_checks.set_stage(report, 'generated', 'passed', '%s written; %d problem(s) reported'
                           % (target_hs3.name, len(report['problems'])))
    return report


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


def run_self_test():
    """Synthetic fixtures only (no installation data, no Expert): the regression tests of the maintenance pass."""
    import tempfile
    checks = []
    sysrows = ['10002|0|5|6', '11001|5|System\\Start|0|0|0|1|0||A|A|||1||0|0|0|0|0|0|0|0',
               '11001|6|System\\Size|8|0|0|2147483647|0||B|B|||1||0|0|0|0|0|0|0|0']
    slots = '4005|1|2' + '|0' * 40
    good = [_rt_object(1, '2', 1), _rt_object(2, '2', 14, hi='2147483647'), _rt_object(3, '1', 1, '1/1/1'), slots]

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
                   ('version assumption stated', rep['version']['verified_profile'] and rep['assumptions'])]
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
        rep = generate(tmp / 'fw.dat', tmp / 'base.hs3', tmp / 'out', 'fw', allow_unverified_version=True)
        checks.append(('unverified firmware refused, or generated with it reported',
                       refused and not rep['version']['verified_profile'] and any('unverified' in p for p in rep['problems'])))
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
        # diagram plug-in lines link objects by 'tag' (as QuadConfig's links.xml lists them); archive references
        # cannot be restored (archives are renumbered) and are reported
        _, qrep, _ = quad_project.build(b'<project/>', None, {'0-3_248.xml': b'<project><line tag="14668">'
                                        b'<archiv_hour id="1467603"/></line></project>'}, '"a"|"b"|1|1|0|0|0')
        qf = quad_project.build(b'<project/>', None, {'0-3_248.xml': b'<project><line tag="14668"/></project>'},
                                '"a"|"b"|1|1|0|0|0')[0]
        checks.append(('diagram plug-in object link kept; archive reference reported',
                       b'<link plugin_id="248" id="14668" type="911001" />' in qf['plugins/links.xml']
                       and any('archives by source ID' in w for w in qrep['warnings'])))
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
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('source', help='prg_decode output folder (or its projection.json), or a PRG.DAT')
    ap.add_argument('--base', required=True, help='HS3 of a project created by Expert from the sample template')
    ap.add_argument('--out', required=True, help='folder for the new project')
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
    try:
        report = generate(args.source, args.base, args.out, args.name, args.expert, args.templates, args.blank,
                          args.allow_damaged_input, args.allow_unverified_version, args.placeholders, args.names,
                          args.lang)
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
