#!/usr/bin/env python3
"""QuadClient semantic relationship model (experimental).

The QuadClient configuration compiled into a PRG.DAT (opt/quad/client/client_project.xml and the registers in
opt/quad/system/) is more than a list of communication-object labels. It still states, as the engineer built it:

  * the building: floors, rooms and their nesting;
  * the functions (QuadClient "devices"), their captions, templates, subtemplates and parameter values;
  * which communication object fills which template slot, and where each function is placed;
  * menu entries, header values, plug-in values and timers that refer to objects.

The installed QuadConfig template library adds the vendor's meaning of each template, slot and parameter
(captions, slot types, parameter choices, generated-logic nodes). The runtime records add datatypes, group
addresses, aliases and the logic graph. This module joins the three into one relationship graph and uses it to
propose object names, object hierarchies and logic worksheet descriptions, and to investigate references that
do not resolve.

Every relationship carries its evidence:

  observed  stated by the compiled program (records, client_project.xml, registers), or vendor metadata of the
            installed template/module for an identifier that the compiled program states;
  derived   computed only from observed relationships (for example a worksheet summary); it assumes nothing
            about data that is not there;
  inferred  a rule-based interpretation that the compiled program does not state (for example a name taken
            over from an object that shares a group address); it carries a confidence and the rule.

The model never changes a binding. It only proposes names and lists findings; prg_to_hs3.py uses the names
under an explicit naming policy, and the self-test checks that the bindings stay identical under every policy.
No external KNX/ETS inventory is used. Vendor metadata is read from the user's own Expert installation at run
time and is never stored in this repository.
"""
import argparse
import collections
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / '02-decoding'))
import prg_decode  # noqa: E402

TOOL = 'quad_semantics'
TOOL_VERSION = '0.1.0'
GENERATED_MIN = 1000000000              # runtime IDs / tags of logic and objects that QuadConfig generates
QC = 'OPT/QUAD/'
REGISTERS = {                            # register file -> what its first column numbers
    'TRANS_KO': 'object', 'TRANS_ARCH': 'archive', 'TRANS_CAMARCH': 'camera archive', 'TRANS_MSG': 'message archive',
    'TRANS_SZENE': 'scene', 'TRANS_SEQUENZ': 'sequence',
}
RIGHTS = ('USER_KO', 'USER_ARCH', 'USER_CAMARCH', 'USER_MSG', 'USER_SZENE', 'USER_SEQUENZ', 'USER_UHR')

# Runtime datatype code -> (short name, value range seen in compiled defaults). The ranges are what the compiler
# writes for these codes (see FORMAT-NOTES.md and prg_to_hs3.placeholder_lines); the KNX/EIS names are an
# interpretation of those ranges and are labelled as such in the model.
DATATYPES = {
    1: ('1-bit', 'EIS 1 (switch)'), 2: ('8-bit 0..100', 'EIS 6 (percent)'), 4: ('2-byte float', 'EIS 5'),
    10: ('8-bit 0..255', 'EIS 14'), 14: ('4-byte integer', 'EIS 11'), 16: ('4-bit', 'EIS 2 (dimming)'),
    22: ('14-byte text', 'EIS 15'),
}
TEXT_TYPE = 22
SLOT_REFERS = {'SCENE': 'TRANS_SZENE', 'SEQ': 'TRANS_SEQUENZ'}   # slot types whose connect id is not an object

# Plug-in elements whose 'tag' attribute names a communication object (besides 'dpt' everywhere): the
# diagram plug-in's lines. Observed in the vendor sample project, whose quadconfig/plugins/links.xml lists them.
PLUGIN_TAG_ELEMENTS = {'0-3': ('line',)}

MAX_NAME = 180                           # proposed object names are shortened to this many characters


class SemanticsError(ValueError):
    pass


# --------------------------------------------------------------------------- small helpers

def _xml(data, what):
    """Parse untrusted XML: DTDs and entity declarations are refused (in any encoding), size is bounded."""
    if data is None:
        return None
    if isinstance(data, str):
        data = data.encode('utf-8')
    try:
        prg_decode.scan_xml(data, name=what)
        return ET.fromstring(data)
    except (prg_decode.DecodeError, ET.ParseError, ValueError, LookupError) as exc:
        raise SemanticsError('%s: %s' % (what, exc))


def _int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _children(root, tag):
    el = root.find(tag)
    return list(el) if el is not None else []


def _split_caption(text):
    """A caption the engineer structured with backslashes ('Building\\Floor\\Room\\Lamp') -> its parts."""
    return [p.strip() for p in (text or '').split('\\') if p.strip()]


def _fields(line):
    f, ok = prg_decode.split_record(line)
    return f if ok else None


def _unq(v):
    return prg_decode.unquote(v)


def _file(files, name):
    """Case-insensitive lookup of a member (PRG.DAT keeps upper-case names, HST exports lower case)."""
    want = name.upper().replace('\\', '/')
    for k, v in files.items():
        if k.upper().replace('\\', '/') == want:
            return v
    return None


def _register(files, name, columns):
    data = _file(files, QC + 'SYSTEM/%s.TXT' % name)
    if data is None:
        return None, []
    problems = []
    out = prg_decode.parse_register(data, name, columns, problems)
    return out, problems


# --------------------------------------------------------------------------- vendor metadata

def _language(paths, lang):
    """language.xml / config_lang.xml files -> {key: text in lang, falling back to the default text}."""
    out = {}
    for p in paths:
        p = pathlib.Path(p)
        if not p.is_file():
            continue
        try:
            root = _xml(p.read_bytes(), p.name)
        except SemanticsError:
            continue
        for t in root.iter('text'):
            key = t.get('key')
            if not key or key in out:
                continue
            value = next((l.get('value') for l in t.findall('lang') if l.get('id') == lang), None)
            out[key] = value if value is not None else t.get('default')
    return out


def find_global_language(expert_root):
    """QuadConfig's shared texts ('#tpl.*', '#ON', ...): <Expert program>/quad_config/config/language.xml."""
    if not expert_root:
        return []
    p = pathlib.Path(expert_root, 'quad_config', 'config', 'language.xml')
    return [p] if p.is_file() else []


def load_template_library(folder, lang='en', extra_language=()):
    """Installed QuadConfig function templates (quad/templates/data/<id>/) -> {template id: metadata}.

    Read from interface.xml (slots, parameters, subtemplates, generated logic), version.xml (version, name key)
    and the template's config_lang.xml / language.xml texts (plus QuadConfig's shared texts in extra_language).
    Disabled elements (_slot, _parameter, _entry, _dependency, _node) are skipped, as QuadConfig does.
    Text keys that resolve nowhere are kept as the key and counted in 'unresolved_texts'.
    """
    shared = _language(extra_language, lang)
    out = {}
    for iface in sorted(pathlib.Path(folder).glob('*/interface.xml')):
        tdir = iface.parent
        try:
            root = _xml(iface.read_bytes(), str(iface))
        except SemanticsError:
            continue
        texts = dict(shared)
        texts.update(_language([tdir / 'config_lang.xml', tdir / 'language.xml'], lang))
        unresolved = set()

        def text(key):
            if not key:
                return ''
            if not key.startswith('#'):
                return key
            if key in texts and texts[key] is not None:
                return texts[key]
            unresolved.add(key)
            return key
        version = name_key = None
        vfile = tdir / 'version.xml'
        if vfile.is_file():
            try:
                v = _xml(vfile.read_bytes(), str(vfile))
                version = (v.findtext('./header/version') or '').strip() or None
                name_key = (v.findtext('./header/name') or '').strip() or None
            except SemanticsError:
                pass
        slots = collections.OrderedDict()
        for el in root.iter('slot'):
            if el.get('id'):
                slots[el.get('id')] = {'caption': text(el.get('text')), 'help': text(el.get('help')),
                                       'type': el.get('type', ''), 'required': el.get('required', 'true') != 'false',
                                       'internal': False}
        for el in root.iter('internal'):
            if el.get('id'):
                slots[el.get('id')] = {'caption': el.get('id'), 'help': '', 'type': 'INTERNAL', 'required': False,
                                       'internal': True, 'dtype': _int(el.get('dtype')), 'connect': el.get('connect')}
        params = collections.OrderedDict()
        for el in root.iter('parameter'):
            if not el.get('id'):
                continue
            entries = collections.OrderedDict((e.get('id'), text(e.get('name'))) for e in el.findall('entry'))
            deps = []
            for d in el.findall('dependency'):
                for kind in ('visible_selection', 'visible_on', 'follow'):
                    if d.get(kind) is not None:
                        deps.append({'target': d.get('id'), 'kind': kind, 'value': d.get(kind)})
            params[el.get('id')] = {'caption': text(el.get('text')), 'type': el.get('type', ''),
                                    'default': el.get('default'), 'entries': entries, 'dependencies': deps}
        subs = [text(s.get('text')) for st in root.findall('.//subtemplates') for s in st.findall('subtemplate')]
        logic = []
        for h in root.iter('hslogic'):
            logic.append({'id': h.get('id'), 'co_min': _int(h.get('co_min')), 'co_max': _int(h.get('co_max')),
                          'nodes': [{'logic': n.get('logic', '').strip(), 'slot': n.get('slot')}
                                    for n in h.iter('node')]})
        out[tdir.name] = {
            'id': tdir.name, 'version': version, 'name': text(name_key) if name_key else tdir.name,
            'family': root.get('function_key'), 'folder': root.get('folder'),
            'has_timer': root.get('has_timer') == 'true', 'slots': slots, 'parameters': params,
            'subtemplates': subs, 'generated_logic': logic, 'unresolved_texts': sorted(unresolved),
        }
    return out


def load_module_names(expert_root, lang='en'):
    """Names of logic modules and of their inputs/outputs from the Expert installation:
    built-in modules from dat/<lang>/logstruc.txt ('item|name|subname|icon|id|remanent|n|in...|m|out...'),
    HSL modules from the 5000 header of logic/*.hsl ('5000|"name"|remanent|n|in...|m|out...')."""
    out = {}
    if not expert_root:
        return out
    root = pathlib.Path(expert_root)
    for code in (lang, 'en', 'de'):
        p = root / 'dat' / code / 'logstruc.txt'
        if p.is_file():
            for line in p.read_bytes().decode('cp1252', 'replace').splitlines():
                f, ok = prg_decode.split_record(line.strip())
                if not ok or f[0] != 'item' or len(f) < 8:
                    continue
                parsed = _ports(f, 6)
                if parsed and _unq(f[4]).isdigit():
                    name = ' '.join(x for x in (_unq(f[1]), _unq(f[2])) if x)
                    out.setdefault(_unq(f[4]), dict(parsed, name=name, source='logstruc.txt'))
            break
    import logic_library
    try:
        docs = logic_library.documents_dirs(root)
    except OSError:
        docs = []
    for d in [root] + list(docs):
        for hsl in sorted((pathlib.Path(d) / 'logic').glob('*.hsl')) if (pathlib.Path(d) / 'logic').is_dir() else []:
            mid = hsl.name.split('_', 1)[0]
            if not mid.isdigit() or mid in out:
                continue
            for line in hsl.read_bytes().decode('latin-1', 'replace').splitlines():
                if line.startswith('5000|'):
                    f, ok = prg_decode.split_record(line.split('#', 1)[0].strip() if line.count('"') % 2 == 0 else line)
                    parsed = _ports(f, 3) if ok else None
                    out[mid] = dict(parsed or {'inputs': [], 'outputs': []}, name=_unq(f[1]) if len(f) > 1 else mid,
                                    source='logic/' + hsl.name)
                    break
    return out


def _ports(f, at):
    """'n|in1..inN|m|out1..outM' starting at field index at -> {'inputs': [...], 'outputs': [...]}."""
    n = _int(_unq(f[at])) if len(f) > at else None
    if n is None or len(f) < at + 1 + n + 1:
        return None
    ins = [_unq(x) for x in f[at + 1:at + 1 + n]]
    m = _int(_unq(f[at + 1 + n]))
    if m is None:
        return None
    outs = [_unq(x) for x in f[at + 2 + n:at + 2 + n + m]]
    return {'inputs': ins, 'outputs': outs}


# --------------------------------------------------------------------------- the model

class Model:
    """Nodes, relationships and findings. Build it with build_model()."""

    def __init__(self):
        self.nodes = collections.OrderedDict()
        self.relations = []
        self.findings = []
        self._rel_seen = set()
        self._by_s = collections.defaultdict(list)      # indexes for out(); relations are only ever appended
        self._by_o = collections.defaultdict(list)

    def node(self, nid, kind, **attrs):
        n = self.nodes.get(nid)
        if n is None:
            n = self.nodes[nid] = {'id': nid, 'kind': kind}
        n.update({k: v for k, v in attrs.items() if v is not None})
        return n

    def relate(self, s, p, o, evidence, basis, confidence=None, rule=None, **detail):
        assert evidence in ('observed', 'derived', 'inferred')
        key = (s, p, o, evidence, rule, repr(sorted(detail.items())))
        if key in self._rel_seen:
            return
        self._rel_seen.add(key)
        r = {'s': s, 'p': p, 'o': o, 'evidence': evidence, 'basis': basis}
        if evidence == 'inferred':
            r['confidence'] = confidence or 'low'
            r['rule'] = rule
        if detail:
            r['detail'] = detail
        self.relations.append(r)
        self._by_s[s].append(r)
        self._by_o[o].append(r)

    def find(self, kind, severity, message, **detail):
        f = {'kind': kind, 'severity': severity, 'message': message}
        f.update(detail)
        self.findings.append(f)

    def out(self, s=None, p=None, o=None, evidence=None):
        pool = self._by_s.get(s, []) if s is not None else self._by_o.get(o, []) if o is not None else self.relations
        return [r for r in pool if (s is None or r['s'] == s) and (p is None or r['p'] == p)
                and (o is None or r['o'] == o) and (evidence is None or r['evidence'] == evidence)]


def runtime_view(records):
    """Objects, aliases, logic, archive and status-list entries from runtime records (generated IDs included)."""
    objects, aliases = collections.OrderedDict(), []
    inst, ins, outs, cmds = collections.OrderedDict(), collections.defaultdict(list), collections.defaultdict(list), \
        collections.defaultdict(list)
    archive, status = [], []
    for line in records:
        code = line.split('|', 1)[0]
        if code not in ('4000', '4002', '6001', '6003', '6004', '6005', '4100', '4101', '4111'):
            continue
        f = _fields(line)
        if not f or len(f) < 2:
            continue
        if code == '4000' and len(f) > 4 and _int(f[1]) is not None:
            objects[_int(f[1])] = {'id': _int(f[1]), 'external': f[2] == '1', 'type': _int(f[3]),
                                   'ga': _unq(f[4]) or None, 'aliases': []}
        elif code == '4002' and len(f) >= 3:
            aliases.append((_int(f[1]), _unq(f[2])))
        elif code == '6001' and len(f) >= 3:
            inst[_int(f[1])] = {'id': _int(f[1]), 'module': f[2]}
        elif code == '6003' and len(f) >= 6:
            ins[_int(f[1])].append(f)
        elif code == '6004' and len(f) >= 4:
            outs[_int(f[1])].append(f)
        elif code == '6005' and len(f) >= 6:
            cmds[_int(f[1])].append(f)
        elif code == '4101' and len(f) >= 5:
            archive.append({'archive': f[1], 'title': _unq(f[2]), 'object': _int(f[4])})
        elif code == '4111' and len(f) >= 4:
            status.append({'title': _unq(f[2]), 'object': _int(f[3])})
    for owner, ga in aliases:
        if owner in objects:
            objects[owner]['aliases'].append(ga)
    return {'objects': objects, 'aliases': aliases, 'instances': inst, 'inputs': ins, 'outputs': outs,
            'commands': cmds, 'archive': archive, 'status': status}


def build_model(records, files, templates=None, modules=None, lang='en'):
    """Join runtime records, the compiled QuadClient configuration and installed metadata (see module docstring).

    records: runtime record lines (records.txt); files: {member path: bytes} of the program download;
    templates: load_template_library(); modules: load_module_names(). Returns a JSON-serialisable dict.
    """
    m = Model()
    rt = runtime_view(records)
    objects = rt['objects']
    templates = templates or {}
    modules = modules or {}
    sources = {'records': len(records), 'runtime_objects': len(objects), 'templates_installed': len(templates),
               'module_names_installed': len(modules), 'language': lang, 'registers': {}}

    # ---- objects, group addresses, aliases (runtime records: observed)
    by_ga = collections.defaultdict(list)
    for o in objects.values():
        dt = DATATYPES.get(o['type'])
        m.node('object:%d' % o['id'], 'object', runtime_id=o['id'], external=o['external'], datatype=o['type'],
               datatype_name=dt[0] if dt else 'unknown (%s)' % o['type'],
               datatype_interpretation=dt[1] if dt else None, group_address=o['ga'],
               generated=o['id'] >= GENERATED_MIN)
        if o['ga']:
            by_ga[o['ga']].append(o['id'])
            m.node('ga:' + o['ga'], 'group_address', address=o['ga'])
            m.relate('object:%d' % o['id'], 'has_group_address', 'ga:' + o['ga'], 'observed', ['4000'])
    for ga, ids in by_ga.items():
        if len(ids) > 1:
            m.find('group_address_shared', 'info', 'group address %s is the main address of %d objects' % (ga, len(ids)),
                   group_address=ga, objects=ids)
    for owner, ga in rt['aliases']:
        m.node('ga:' + ga, 'group_address', address=ga)
        if owner not in objects:
            m.find('alias_owner_missing', 'error', 'alias %s of object %s: the owner object does not exist' % (ga, owner),
                   object=owner, group_address=ga)
            continue
        m.relate('object:%d' % owner, 'listens_to_alias', 'ga:' + ga, 'observed', ['4002'])
        if ga not in by_ga:
            m.find('alias_group_address_unowned', 'info',
                   'object %s also listens to %s, which is no object\'s main address (the sender is outside the '
                   'HomeServer project)' % (owner, ga), object=owner, group_address=ga)

    # ---- QuadClient configuration
    client = _file(files, QC + 'CLIENT/CLIENT_PROJECT.XML')
    quad = None
    if client is not None:
        quad = _quad(m, client, files, objects, templates, sources)
    else:
        sources['client_project'] = False

    # ---- other compiled labels (observed)
    for a in rt['archive']:
        if a['object'] in objects and a['title']:
            m.relate('object:%d' % a['object'], 'archived_as', 'archive:%s' % a['archive'], 'observed', ['4101'],
                     title=a['title'])
    for s in rt['status']:
        if s['object'] in objects and s['title']:
            m.relate('object:%d' % s['object'], 'status_list_entry', 'statuslist', 'observed', ['4111'], title=s['title'])

    # ---- logic
    _logic(m, rt, modules)

    # ---- generated logic attributed to functions (compiled bindings: observed / derived)
    _generated(m, rt, quad)

    # ---- names, then inferences for what has no observed name
    names = _observed_names(m, objects, quad)
    _infer_names(m, rt, names)
    sheets = _sheets(m, rt, names, modules)
    _orphans(m, rt, names)

    counts = collections.Counter(n['evidence'] for n in names.values())
    summary = {
        'objects': len(objects),
        'objects_named_observed': counts.get('observed', 0),
        'objects_named_inferred': counts.get('inferred', 0),
        'objects_unnamed': len([o for o in objects if o not in names]),
        'relations': collections.Counter(r['evidence'] for r in m.relations),
        'findings': collections.Counter(f['kind'] for f in m.findings),
        'logic_sheets': len(sheets),
    }
    return {
        'schema': 'gira-quad-semantics', 'schema_version': 1, 'tool': TOOL, 'tool_version': TOOL_VERSION,
        'sources': sources, 'summary': summary,
        'names': {str(k): v for k, v in sorted(names.items())},
        'logic_sheets': sheets,
        'nodes': list(m.nodes.values()), 'relations': m.relations, 'findings': m.findings,
    }


# --------------------------------------------------------------------------- QuadClient part

def _quad(m, client, files, objects, templates, sources):
    root = _xml(client, 'client_project.xml')
    sources['client_project'] = True
    regs = {}
    for name in REGISTERS:
        regs[name], probs = _register(files, name, 2)
        sources['registers'][name] = None if regs[name] is None else len(regs[name])
        for p in probs:
            m.find('register_malformed', 'warning', '%s: %s' % (name, p.get('kind')), register=name, line=p.get('line'))
    rights = {}
    for name in RIGHTS:
        rights[name], _ = _register(files, name, 3)
    trans = regs['TRANS_KO'] or {}

    # tag -> ko -> runtime object. Newer projects map tag -> ko in <tags>; without it the tag is the ko.
    tag_ko = {}
    tags_el = root.find('tags')
    for t in (tags_el if tags_el is not None else []):
        tid, ko = _int(t.get('id')), _int(t.get('ko'))
        if tid is not None and ko is not None:
            tag_ko[tid] = ko
    sources['tag_mapping'] = '<tags> element' if tags_el is not None else 'tag = register key'

    def resolve(tag):
        """(runtime object or None, how)."""
        ko = tag_ko.get(tag, tag) if tags_el is not None else tag
        if tags_el is not None and tag not in tag_ko:
            return None, 'tag not in <tags>'
        if ko not in trans:
            return None, 'not in TRANS_KO'
        rid = trans[ko][0]
        if rid not in objects:
            return None, 'TRANS_KO names runtime object %d, which is not in the records' % rid
        return rid, 'TRANS_KO'
    for ko, (rid,) in trans.items():
        m.node('tag:%d' % ko, 'quadclient_tag', tag=ko)
        if rid in objects:
            m.relate('tag:%d' % ko, 'translates_to', 'object:%d' % rid, 'observed', ['TRANS_KO'])
            ur = (rights.get('USER_KO') or {}).get(ko)
            if ur:
                m.node('object:%d' % rid, 'object', quadclient_rights={'read': ur[0], 'write': ur[1]})
        else:
            m.find('translation_target_missing', 'error',
                   'TRANS_KO maps QuadClient object %d to runtime object %d, which does not exist' % (ko, rid),
                   tag=ko, object=rid)

    # ---- building: floors and rooms
    places = collections.OrderedDict()           # room/floor node id -> caption path
    rooms_el = root.find('rooms')
    current_floor = None
    floor_seq = 0
    parents = {}
    elems = list(rooms_el) if rooms_el is not None else []
    for e in elems:
        if e.tag == 'floor':
            uid = e.get('uid') or e.get('id')
            if uid is None:
                floor_seq += 1
                uid = 'pos%d' % floor_seq
            nid = 'floor:%s' % uid
            m.node(nid, 'floor', caption=e.get('txt'), user_groups=_int(e.get('group')),
                   visible=e.get('visible', 'True') != 'False')
            if e.get('parent') not in (None, '0'):
                parents[nid] = ('floor:%s' % e.get('parent'), 'observed')
            current_floor = nid
        elif e.tag == 'room':
            rid = e.get('id') or e.get('uid')
            nid = 'room:%s' % rid
            m.node(nid, 'room', caption=e.get('txt'), device_group=e.get('device_group'),
                   user_groups=_int(e.get('group')), visible=e.get('visible', 'True') != 'False')
            if e.get('parent') not in (None,):
                parents[nid] = ('floor:%s' % e.get('parent'), 'observed') if e.get('parent') != '0' else None
            elif current_floor:
                parents[nid] = (current_floor, 'inferred')
            if e.get('device_group'):
                m.relate(nid, 'shows_device_group', 'group:%s' % e.get('device_group'), 'observed',
                         ['client_project.xml rooms/room@device_group'])
    for nid, link in parents.items():
        if not link:
            continue
        parent, ev = link
        if parent not in m.nodes:
            m.find('navigation_parent_missing', 'warning', '%s names parent %s, which does not exist' % (nid, parent),
                   node=nid)
            continue
        if ev == 'observed':
            m.relate(nid, 'located_in', parent, 'observed', ['client_project.xml rooms@parent'])
        else:
            m.relate(nid, 'located_in', parent, 'inferred', ['client_project.xml rooms (document order)'],
                     confidence='high', rule='room follows its floor in the compiled list (no parent attribute)')

    def path(nid, depth=0):
        n = m.nodes.get(nid)
        if n is None or depth > 32:
            return []
        up = [r['o'] for r in m.out(s=nid, p='located_in')]
        return (path(up[0], depth + 1) if up else []) + [n.get('caption') or '']
    for nid in list(m.nodes):
        if nid.startswith(('room:', 'floor:')):
            m.nodes[nid]['path'] = path(nid)

    # ---- device groups: rooms or functions (lists)
    room_of_group = {m.nodes[n]['device_group']: n for n in m.nodes if n.startswith('room:') and m.nodes[n].get('device_group')}
    member_caption = collections.defaultdict(dict)
    for g in _children(root, 'device_groups'):
        gid = g.get('id')
        gnode = 'group:%s' % gid
        is_room = gid in room_of_group
        m.node(gnode, 'device_group', title=g.get('title'), room=room_of_group.get(gid), function_list=not is_room)
        header = None
        for d in g.findall('device'):
            if d.get('id') == '0':
                header = d.get('text')
                continue
            fn = 'function:%s' % d.get('id')
            member_caption[fn][gnode] = d.get('text')
            m.relate(fn, 'member_of', gnode, 'observed', ['client_project.xml device_groups/device'],
                     caption=d.get('text'), header=header if not is_room else None)
            if is_room:
                m.relate(fn, 'placed_in', room_of_group[gid], 'observed',
                         ['client_project.xml device_groups/device', 'rooms/room@device_group'], caption=d.get('text'))
            if d.get('visible_slot'):
                _slot_object(m, resolve, fn, 'visibility', _int(d.get('visible_slot')), 'controls_visibility_of')

    # ---- functions (devices)
    slot_types = collections.defaultdict(collections.Counter)    # (template, slot) -> runtime datatypes
    funcs = collections.OrderedDict()
    for d in _children(root, 'devices'):
        did = d.get('id')
        fn = 'function:%s' % did
        tpl_full = d.get('template', '')
        mt = re.match(r'^(.*?)(?:_(\d+))?$', tpl_full)
        tid, sub = mt.group(1), _int(mt.group(2)) if mt.group(2) else 0
        tpl = templates.get(tid)
        caption = d.get('txt') or ''
        m.node(fn, 'function', function_id=_int(did), caption=caption, caption_parts=_split_caption(caption),
               template=tid, subtemplate=sub, timer=d.get('uhr'))
        funcs[fn] = {'caption': caption, 'template': tid, 'slots': []}
        m.node('template:' + tid, 'template', template=tid, installed=tpl is not None,
               name=tpl['name'] if tpl else None, family=tpl['family'] if tpl else None,
               version=tpl['version'] if tpl else None)
        m.relate(fn, 'instance_of', 'template:' + tid, 'observed', ['client_project.xml devices/device@template'],
                 subtemplate=sub, subtemplate_name=(tpl['subtemplates'][sub] if tpl and sub < len(tpl['subtemplates'])
                                                    and mt.group(2) else None))
        if tpl is None and templates:
            m.find('template_not_installed', 'warning', 'function %s (%s): template %s is not installed; slot and '
                   'parameter meanings unknown' % (did, caption, tid), function=did, template=tid)
        if d.get('uhr'):
            m.node('timer:%s' % d.get('uhr'), 'timer', timer=d.get('uhr'))
            m.relate(fn, 'has_timer', 'timer:%s' % d.get('uhr'), 'observed', ['client_project.xml devices/device@uhr'])
        if d.get('enable_uhr'):
            _slot_object(m, resolve, fn, 'timer enable', _int(d.get('enable_uhr')), 'enables_timer_of')
        # parameters: values as compiled, meaning from the template
        values = {}
        for s in d.findall('set'):
            pid, val = s.get('parameter'), s.get('value')
            values[pid] = val
            meta = (tpl or {}).get('parameters', {}).get(pid)
            m.relate(fn, 'has_parameter', 'parameter:%s/%s' % (tid, pid), 'observed',
                     ['client_project.xml devices/device/set'] + (['template %s interface.xml' % tid] if meta else []),
                     value=val, caption=meta['caption'] if meta else None,
                     meaning=meta['entries'].get(val) if meta and meta['entries'] else None,
                     default=meta['default'] if meta else None)
            if tpl is not None and meta is None:
                m.find('parameter_not_in_template', 'warning', 'function %s: parameter %s is not declared by the '
                       'installed template %s (another template version?)' % (did, pid, tid), function=did, parameter=pid)
        for c in d.findall('connect'):
            slot = c.get('slot')
            smeta = (tpl or {}).get('slots', {}).get(slot)
            sinfo = {'slot': slot, 'caption': smeta['caption'] if smeta else slot, 'type': smeta['type'] if smeta else None}
            funcs[fn]['slots'].append(sinfo)
            snode = 'slot:%s/%s' % (tid, slot)
            m.node(snode, 'slot', template=tid, slot=slot, caption=sinfo['caption'], slot_type=sinfo['type'],
                   internal=smeta.get('internal') if smeta else None)
            if tpl is not None and smeta is None:
                m.find('slot_not_in_template', 'warning', 'function %s: slot %s is not declared by the installed '
                       'template %s (another template version?)' % (did, slot, tid), function=did, slot=slot)
            if c.get('tag') is None and c.get('id') is not None:
                # scene, sequence, plug-in or navigation reference, not a communication object
                kind = sinfo['type'] or 'reference'
                reg = SLOT_REFERS.get(kind)
                target = _int(c.get('id'))
                rt_no = (regs.get(reg) or {}).get(target) if reg else None
                m.relate(fn, 'refers_to', '%s:%s' % ((kind or 'ref').lower(), c.get('id')), 'observed',
                         ['client_project.xml devices/device/connect@id'] + ([reg] if rt_no else []),
                         slot=slot, runtime_number=rt_no[0] if rt_no else None)
                continue
            tag = _int(c.get('tag'))
            if tag is None:
                continue
            rid, how = resolve(tag)
            if rid is None:
                m.find('slot_object_unresolved', 'error' if tag < GENERATED_MIN else 'info',
                       'function %s (%s) slot %s: QuadClient object %s does not resolve (%s)'
                       % (did, caption, slot, tag, how), function=did, slot=slot, tag=tag, reason=how,
                       slot_caption=sinfo['caption'], template=tid)
                continue
            onode = 'object:%d' % rid
            m.relate(fn, 'uses_slot', snode, 'observed', ['client_project.xml devices/device/connect'])
            m.relate(onode, 'fills_slot', snode, 'observed',
                     ['client_project.xml devices/device/connect', how] + (['template %s interface.xml' % tid] if smeta else []),
                     function=did, tag=tag)
            m.relate(onode, 'serves_function', fn, 'observed', ['client_project.xml devices/device/connect', how],
                     slot=slot, slot_caption=sinfo['caption'])
            otype = objects[rid]['type']
            slot_types[(tid, slot)][otype] += 1
            if smeta:
                st = smeta['type']
                if smeta.get('internal') and smeta.get('dtype') is not None and smeta['dtype'] != otype:
                    m.find('slot_datatype_mismatch', 'warning', 'function %s slot %s: generated slot declares datatype '
                           '%s, object %d has %s' % (did, slot, smeta['dtype'], rid, otype), function=did, slot=slot,
                           object=rid)
                elif st == 'KO_ALPHA' and otype != TEXT_TYPE:
                    m.find('slot_datatype_mismatch', 'warning', 'function %s (%s) slot %s expects a text object; '
                           'object %d is %s' % (did, caption, slot, rid, DATATYPES.get(otype, (otype,))[0]),
                           function=did, slot=slot, object=rid)
                elif st == 'KO_NUM' and otype == TEXT_TYPE:
                    m.find('slot_datatype_mismatch', 'warning', 'function %s (%s) slot %s expects a numeric object; '
                           'object %d is text' % (did, caption, slot, rid), function=did, slot=slot, object=rid)
        # visible but unconnected required slots (template metadata applied to the compiled parameters)
        if tpl is not None:
            connected = {c.get('slot') for c in d.findall('connect')}
            hidden = _hidden(tpl, values)
            for sid, smeta in tpl['slots'].items():
                if sid not in connected and not smeta['internal'] and smeta['required'] and sid not in hidden:
                    m.find('slot_unconnected', 'info', 'function %s (%s): slot %s (%s) is visible but not connected'
                           % (did, caption, sid, smeta['caption']), function=did, slot=sid)
    for (tid, slot), types in slot_types.items():
        if len(types) > 1:
            m.find('slot_datatype_inconsistent', 'info', 'template %s slot %s is filled with objects of different '
                   'datatypes across functions: %s' % (tid, slot, dict(types)), template=tid, slot=slot,
                   datatypes=dict(types))
    for fn in funcs:
        if not m.out(s=fn, p='member_of'):
            m.find('function_not_in_navigation', 'info', '%s (%s) is in no room and no function list'
                   % (fn, funcs[fn]['caption']), function=fn.split(':', 1)[1])

    # ---- header, menu, plug-ins (observed labels)
    header = root.find('header')
    for h in (header if header is not None else []):
        tag = _int(h.get('tag'))
        if tag is not None:
            role = {'temp_in': 'indoor temperature', 'temp_out': 'outdoor temperature'}.get(h.tag, h.tag)
            _slot_object(m, resolve, 'header', role, tag, 'shown_in_header')
    menu = root.find('menu')
    for n, item in enumerate(menu.findall('mnu_item') if menu is not None else [], 1):
        mnode = 'menu:%d' % n
        m.node(mnode, 'menu_item', caption=item.get('txt1'), caption2=item.get('txt2'))
        st = item.find('state')
        if st is not None and st.get('tag'):
            _slot_object(m, resolve, mnode, 'menu state', _int(st.get('tag')), 'state_of_menu')
        for c in item.findall('cmd'):
            t = c.get('type')
            if t == '4' and c.get('device_group'):
                m.relate(mnode, 'opens', 'group:%s' % c.get('device_group'), 'observed', ['client_project.xml menu/cmd'])
            elif t == '3' and c.get('room'):
                m.relate(mnode, 'opens', 'room:%s' % c.get('room'), 'observed', ['client_project.xml menu/cmd'])
            elif t == '5' and c.get('tag'):
                _slot_object(m, resolve, mnode, 'menu command', _int(c.get('tag')), 'set_by_menu')
            elif t == '2' and c.get('plugin_id'):
                m.relate(mnode, 'opens', 'plugin:%s' % c.get('plugin_id'), 'observed', ['client_project.xml menu/cmd'])
    plug = _file(files, QC + 'CLIENT/QUAD_PLUGIN.XML')
    titles = {}
    if plug is not None:
        try:
            proot = _xml(plug, 'quad_plugin.xml')
            for inst in proot.iter('plugin_instance'):
                titles[inst.get('id')] = inst.get('title')
                m.node('plugin:%s' % inst.get('id'), 'plugin', caption=inst.get('title'), plugin_class=inst.get('class'))
        except SemanticsError as exc:
            m.find('plugin_project_unreadable', 'warning', str(exc))
    for name, data in files.items():
        mm = re.match(r'^.*PLUGINS/PROJECT/(\d+-\d+)_(\d+)\.XML$', name.upper())
        if not mm:
            continue
        try:
            proot = _xml(data, name)
        except SemanticsError as exc:
            m.find('plugin_project_unreadable', 'warning', str(exc))
            continue
        for el in proot.iter():
            for attr, kind in (('archid', 'archive'), ('id', 'archive column')):
                aid = _int(el.get(attr))
                if aid and (attr == 'archid' or el.tag.startswith('archiv_')):
                    m.relate('plugin:%s' % mm.group(2), 'shows_archive', '%s:%d' % (kind.replace(' ', '_'), aid),
                             'observed', ['plug-in project %s' % name.rsplit('/', 1)[-1]], element=el.tag)
            tag = _int(el.get('dpt')) or (_int(el.get('tag')) if el.tag in PLUGIN_TAG_ELEMENTS.get(mm.group(1), ()) else None)
            if not tag:
                continue
            label = next((el.get(k) for k in ('title', 'text', 'caption', 'name', 'txt') if el.get(k) not in (None, '', '?')), '')
            role = ' '.join(x for x in (label, ('[%s]' % el.get('unit')) if el.get('unit') else '') if x) or el.tag
            _slot_object(m, resolve, 'plugin:%s' % mm.group(2), role, tag, 'shown_in_plugin',
                         plugin_title=titles.get(mm.group(2)))
    return {'funcs': funcs, 'member_caption': member_caption, 'resolve': resolve, 'titles': titles}


def _slot_object(m, resolve, owner, role, tag, predicate, **detail):
    if tag is None or tag == 0:
        return
    rid, how = resolve(tag)
    if rid is None:
        m.find('reference_unresolved', 'warning' if tag < GENERATED_MIN else 'info',
               '%s (%s): QuadClient object %s does not resolve (%s)' % (owner, role, tag, how), owner=owner, role=role,
               tag=tag, reason=how)
        return
    m.relate('object:%d' % rid, predicate, owner, 'observed', ['client_project.xml', how], role=role, **detail)


def _hidden(tpl, values):
    """Slots hidden by parameter dependencies (QuadConfig's rule, see quad_project.hidden_slots)."""
    hidden = set()
    for pid, p in tpl['parameters'].items():
        value = values.get(pid, p['default'])
        for d in p['dependencies']:
            if p['type'] == 'SELECT' and d['kind'] == 'visible_selection':
                if _int(value) not in {_int(v) for v in d['value'].split(';') if v.strip()}:
                    hidden.add(d['target'])
            elif p['type'] != 'SELECT' and d['kind'] == 'visible_on':
                if (d['value'] or '').strip().lower() != (value or '').strip().lower():
                    hidden.add(d['target'])
    return hidden


# --------------------------------------------------------------------------- logic

def _logic(m, rt, modules):
    for iid, inst in rt['instances'].items():
        mod = modules.get(inst['module'])
        lnode = 'logic:%d' % iid
        m.node(lnode, 'logic_instance', instance=iid, module=inst['module'], module_name=mod['name'] if mod else None,
               generated=iid >= GENERATED_MIN)
        m.relate(lnode, 'instance_of', 'module:%s' % inst['module'], 'observed', ['6001'])
        if mod:
            m.node('module:%s' % inst['module'], 'logic_module', module=inst['module'], name=mod['name'],
                   source=mod['source'])

        def port(kind, n):
            names = (mod or {}).get(kind) or []
            return names[n - 1] if n and 0 < n <= len(names) else None
        for f in rt['inputs'].get(iid, []):
            n = _int(f[2])
            if f[4] == '2':
                m.relate('object:%s' % _int(f[5]), 'feeds', lnode, 'observed', ['6003'], input=n,
                         input_name=port('inputs', n))
            elif f[4] == '3':
                m.relate('logic:%s' % _int(f[5]), 'feeds', lnode, 'observed', ['6003'], input=n,
                         input_name=port('inputs', n), output=_int(f[6]) if len(f) > 6 else None)
        for f in rt['outputs'].get(iid, []):
            n = _int(f[2])
            m.relate(lnode, 'writes', 'object:%s' % _int(f[3]), 'observed', ['6004'], output=n,
                     output_name=port('outputs', n))
        for f in rt['commands'].get(iid, []):
            if f[3] != '1':                 # an archive or camera command (target class 5) names no object
                continue
            m.relate(lnode, 'commands', 'object:%s' % _int(f[5]), 'observed', ['6005'], output=_int(f[2]))
            if f[4] == '2' and len(f) > 6:
                m.relate('object:%s' % _int(f[6]), 'value_source_of_command', lnode, 'observed', ['6005'])
        for r in m.out(o=lnode) + m.out(s=lnode):
            other = r['s'] if r['o'] == lnode else r['o']
            if other.startswith('object:') and other not in m.nodes:
                m.find('logic_object_missing', 'error', 'logic instance %d refers to object %s, which does not exist'
                       % (iid, other.split(':')[1]), instance=iid, object=_int(other.split(':')[1]))


def _logic_groups(rt, generated):
    """Instances joined by instance-to-instance links (the generator's worksheet grouping)."""
    ids = [i for i in rt['instances'] if (i >= GENERATED_MIN) == generated]
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for i in ids:
        for f in rt['inputs'].get(i, []):
            src = _int(f[5])
            if f[4] == '3' and src in parent:
                parent[find(i)] = find(src)
    out = collections.OrderedDict()
    for i in sorted(ids):
        out.setdefault(find(i), []).append(i)
    return sorted(out.values(), key=lambda g: g[0])


def _instance_objects(rt, iid):
    ins = [_int(f[5]) for f in rt['inputs'].get(iid, []) if f[4] == '2']
    outs = [_int(f[3]) for f in rt['outputs'].get(iid, [])] + [_int(f[5]) for f in rt['commands'].get(iid, []) if f[3] == '1']
    return ins, outs


def _generated(m, rt, quad):
    """QuadConfig-generated logic (IDs from 1,000,000,000): which function does it serve? A group of generated
    instances is attributed to the functions whose slots hold objects that the group reads or writes; this is a
    compiled binding (observed). Generated objects that only the group touches belong to it (derived)."""
    for group in _logic_groups(rt, generated=True):
        objs = set()
        for i in group:
            a, b = _instance_objects(rt, i)
            objs.update(a + b)
        functions = collections.Counter()
        for o in objs:
            for r in m.out(s='object:%d' % o, p='serves_function'):
                functions[r['o']] += 1
        gnode = 'generated_logic:%d' % group[0]
        m.node(gnode, 'generated_logic', instances=group, objects=sorted(objs))
        if not functions:
            m.find('generated_logic_unattributed', 'info', 'generated logic %s touches no object of a QuadClient '
                   'function' % group, instances=group)
            continue
        for fn, n in functions.most_common():
            m.relate(gnode, 'implements', fn, 'observed', ['6003/6004', 'client_project.xml devices/device/connect'],
                     shared_objects=n)
        if len(functions) == 1:
            fn = next(iter(functions))
            for o in objs:
                if o >= GENERATED_MIN and not m.out(s='object:%d' % o, p='serves_function'):
                    m.relate('object:%d' % o, 'internal_to', fn, 'derived', ['6003/6004', gnode])


# --------------------------------------------------------------------------- names

def _clean(text):
    return re.sub(r'\s+', ' ', (text or '').replace('|', '/').replace('\\', '/')).strip()


def _function_place(m, fn):
    """(folder parts, display caption, evidence) of a function: its first room, else its caption's own folders,
    else its first function list."""
    n = m.nodes.get(fn, {})
    parts = n.get('caption_parts') or [n.get('caption') or fn]
    rooms = m.out(s=fn, p='placed_in')
    if rooms:
        room = m.nodes.get(rooms[0]['o'], {})
        caption = rooms[0].get('detail', {}).get('caption') or parts[-1]
        return list(room.get('path') or [room.get('caption') or '']), caption, 'observed'
    if len(parts) > 1:
        return parts[:-1], parts[-1], 'observed'
    lists = m.out(s=fn, p='member_of')
    if lists:
        g = m.nodes.get(lists[0]['o'], {})
        return [g.get('title') or 'Function list %s' % lists[0]['o'].split(':')[1]], \
            lists[0].get('detail', {}).get('caption') or parts[-1], 'observed'
    return ['Functions not in navigation'], parts[-1], 'observed'


def _observed_names(m, objects, quad):
    """Runtime object -> proposed name from observed roles only (QuadClient slots, header, menu, plug-ins,
    archive and status-list titles)."""
    names = {}
    for rid in objects:
        onode = 'object:%d' % rid
        roles = m.out(s=onode, p='serves_function')
        if roles:
            by_fn = collections.OrderedDict()
            for r in roles:
                by_fn.setdefault(r['o'], []).append(r['detail'].get('slot_caption') or r['detail'].get('slot'))
            # primary function: one placed in a room first, then the lowest function ID
            order = sorted(by_fn, key=lambda f: (not m.out(s=f, p='placed_in'), _int(f.split(':')[1]) or 0))
            fn = order[0]
            folders, caption, ev = _function_place(m, fn)
            leaf = '%s - %s' % (caption, ' / '.join(dict.fromkeys(_clean(s) for s in by_fn[fn])))
            names[rid] = {'path': ['QuadClient'] + folders, 'leaf': leaf, 'evidence': 'observed',
                          'basis': 'slot of QuadClient function %s' % fn.split(':')[1],
                          'also': [f.split(':')[1] for f in order[1:]]}
            continue
        for pred, base in (('shown_in_header', ['QuadClient', 'Header']), ('state_of_menu', ['QuadClient', 'Menu']),
                           ('set_by_menu', ['QuadClient', 'Menu']), ('shown_in_plugin', ['QuadClient', 'Plug-ins']),
                           ('controls_visibility_of', ['QuadClient', 'Visibility']),
                           ('enables_timer_of', ['QuadClient', 'Timers'])):
            rs = m.out(s=onode, p=pred)
            if rs:
                r = rs[0]
                owner = m.nodes.get(r['o'], {})
                where = owner.get('caption') or r['detail'].get('plugin_title') or ''
                if r['o'].startswith('function:'):
                    folders, where, _ = _function_place(m, r['o'])
                    base = base + folders
                leaf = ' - '.join(x for x in (_clean(where), _clean(r['detail'].get('role'))) if x)
                names[rid] = {'path': base, 'leaf': leaf, 'evidence': 'observed', 'basis': pred}
                break
        if rid in names:
            continue
        for pred, base in (('archived_as', ['Archives']), ('status_list_entry', ['Status list'])):
            rs = m.out(s=onode, p=pred)
            if rs:
                names[rid] = {'path': base, 'leaf': _clean(rs[0]['detail']['title']), 'evidence': 'observed',
                              'basis': '%s title' % pred}
                break
    return names


def _render(entry):
    return '\\'.join([_clean(p) for p in entry['path'] if _clean(p)] + [entry['leaf']])


def _infer_names(m, rt, names):
    """Names for objects without an observed name. Rules, strongest first; each result is 'inferred'."""
    objects = rt['objects']
    by_ga = collections.defaultdict(list)
    for o in objects.values():
        if o['ga']:
            by_ga[o['ga']].append(o['id'])

    def take(rid, src, rule, confidence, basis, relation, suffix):
        e = names[src]
        names[rid] = {'path': e['path'], 'leaf': '%s (%s)' % (e['leaf'], suffix), 'evidence': 'inferred',
                      'confidence': confidence, 'rule': rule, 'basis': basis, 'from_object': src}
        m.relate('object:%d' % rid, relation, 'object:%d' % src, 'inferred', [basis], confidence=confidence, rule=rule)

    # 1. generated objects that belong to one function's generated logic (derived relation)
    for rid in objects:
        if rid in names:
            continue
        rs = m.out(s='object:%d' % rid, p='internal_to')
        if rs:
            folders, caption, _ = _function_place(m, rs[0]['o'])
            names[rid] = {'path': ['QuadClient'] + folders, 'leaf': '%s - generated logic object' % caption,
                          'evidence': 'inferred', 'confidence': 'high', 'basis': 'generated logic of the function',
                          'rule': 'generated object used only by the generated logic of one function'}
    # 2. aliases: the owner listens to a group address that is another object's main address (and vice versa)
    for owner, ga in rt['aliases']:
        targets = [t for t in by_ga.get(ga, []) if t != owner]
        if owner in objects and owner not in names and len(targets) == 1 and targets[0] in names \
                and names[targets[0]]['evidence'] == 'observed':
            take(owner, targets[0], 'alias: the object also listens to the main group address of a named object',
                 'medium', '4002 %s' % ga, 'shares_telegrams_with', 'listens to %s' % ga)
    for owner, ga in rt['aliases']:
        targets = [t for t in by_ga.get(ga, []) if t != owner]
        if owner in names and names[owner]['evidence'] == 'observed':
            for t in targets:
                if t not in names:
                    take(t, owner, 'alias target: a named object also listens to this object\'s group address',
                         'medium', '4002 %s' % ga, 'shares_telegrams_with', 'alias of %s' % ga)
    # 3. same main group address as a named object (both are the same telegram stream)
    for ga, ids in by_ga.items():
        named = [i for i in ids if i in names and names[i]['evidence'] == 'observed']
        if len(named) == 1:
            for i in ids:
                if i not in names:
                    take(i, named[0], 'same main group address as a named object', 'high', '4000 %s' % ga,
                         'shares_telegrams_with', 'same group address')
    # 4. logic neighbourhood: an object that only logic touches, next to objects of a single function
    for rid in objects:
        if rid in names:
            continue
        onode = 'object:%d' % rid
        insts = {r['o'] for r in m.out(s=onode, p='feeds')} | {r['s'] for r in m.out(o=onode, p='writes')} | \
            {r['s'] for r in m.out(o=onode, p='commands')}
        if not insts:
            continue
        neighbours = set()
        for i in insts:
            for r in m.out(o=i, p='feeds') + m.out(s=i, p='writes') + m.out(s=i, p='commands'):
                other = r['s'] if r['o'] == i else r['o']
                if other.startswith('object:') and other != onode:
                    neighbours.add(_int(other.split(':')[1]))
        named = [n for n in neighbours if n in names and names[n]['evidence'] == 'observed']
        places = {tuple(names[n]['path']) for n in named}
        if named and len(places) == 1:
            src = sorted(named)[0]
            mods = sorted({m.nodes[i].get('module_name') or 'module %s' % m.nodes[i]['module'] for i in insts})
            fns = {names[n]['leaf'].split(' - ')[0] for n in named}
            leaf = '%s - logic (%s)' % (fns.pop() if len(fns) == 1 else 'logic', ', '.join(mods))
            names[rid] = {'path': names[src]['path'], 'leaf': leaf, 'evidence': 'inferred',
                          'confidence': 'medium' if len(named) > 1 else 'low',
                          'rule': 'object connected by logic only to objects of one place', 'basis': 'logic neighbourhood',
                          'from_objects': sorted(named)}
            for n in sorted(named):
                m.relate(onode, 'logic_neighbour_of', 'object:%d' % n, 'inferred', ['6003/6004/6005'],
                         confidence=names[rid]['confidence'], rule=names[rid]['rule'])
    # 5. group-address neighbourhood: external objects in the same middle group as objects of a single place
    middle = collections.defaultdict(list)
    for o in objects.values():
        if o['ga'] and o['ga'].count('/') == 2:
            middle[o['ga'].rsplit('/', 1)[0]].append(o['id'])
    for mg, ids in middle.items():
        named = [i for i in ids if i in names and names[i]['evidence'] == 'observed']
        places = {tuple(names[i]['path']) for i in named}
        if len(named) >= 2 and len(places) == 1:
            for i in ids:
                if i not in names:
                    names[i] = {'path': list(places.pop() if len(places) == 1 else names[named[0]]['path']),
                                'leaf': 'object %s/... %s' % (mg, objects[i]['ga']), 'evidence': 'inferred',
                                'confidence': 'low', 'rule': 'group address in a middle group whose named objects all '
                                'belong to one place', 'basis': 'group address %s/*' % mg}
                    places = {tuple(names[named[0]]['path'])}
                    m.relate('object:%d' % i, 'group_address_neighbour_of', 'object:%d' % named[0], 'inferred',
                             ['4000 %s/*' % mg], confidence='low', rule=names[i]['rule'])
    for rid, e in names.items():
        e['name'] = _render(e)


def _sheets(m, rt, names, modules):
    """A description for every worksheet the generator writes (one per connected group of ordinary logic):
    the modules used and the places/functions of the named objects it reads and writes.

    'title' and 'description' use observed names only (evidence 'derived': a summary of observed facts);
    'title_inferred' / 'description_inferred' also use inferred names (evidence 'inferred')."""
    out = []
    observed = {k: v for k, v in names.items() if v['evidence'] == 'observed'}
    for n, group in enumerate(_logic_groups(rt, generated=False), 1):
        ins, outs, mods = [], [], collections.Counter()
        for i in group:
            a, b = _instance_objects(rt, i)
            ins += a
            outs += b
            mod = modules.get(rt['instances'][i]['module'])
            mods[mod['name'] if mod else 'module %s' % rt['instances'][i]['module']] += 1
        objs = list(dict.fromkeys(ins + outs))
        blocks = '%d block(s): %s.' % (len(group), ', '.join('%s x%d' % kv if kv[1] > 1 else kv[0]
                                                              for kv in mods.most_common()))
        sheet = {'group': n, 'first_instance': group[0], 'instances': group, 'modules': dict(mods), 'objects': len(objs)}
        for key, pool in (('', observed), ('_inferred', names)):
            named = [o for o in objs if o in pool]
            places = collections.Counter(tuple(pool[o]['path'][1:] if pool[o]['path'][:1] == ['QuadClient']
                                               else pool[o]['path']) for o in named)
            fns = collections.Counter(pool[o]['leaf'].split(' - ')[0] for o in named)
            title = None
            if named:
                place = [p for p in places.most_common(1)[0][0] if p]
                topic = fns.most_common(1)[0][0]
                title = '\\'.join(['Recovered logic'] + [_clean(p) for p in place] + ['%s (group %02d)' % (_clean(topic), n)])
            desc = [blocks]
            if named:
                desc.append('Reads %s.' % ('; '.join(pool[o]['name'] for o in dict.fromkeys(ins) if o in pool) or 'no named object'))
                desc.append('Writes %s.' % ('; '.join(pool[o]['name'] for o in dict.fromkeys(outs) if o in pool) or 'no named object'))
            unnamed = [o for o in objs if o not in pool]
            if unnamed:
                desc.append('%d object(s) without a name: %s.' % (len(unnamed), ', '.join(map(str, unnamed[:12]))))
            sheet['title' + key] = title
            sheet['description' + key] = ' '.join(desc)
            sheet['evidence' + key] = (None if not named else 'derived' if key == '' else
                                       'derived' if all(pool[o]['evidence'] == 'observed' for o in named) else 'inferred')
            sheet['places' + key] = [list(k) for k, _ in places.most_common()]
            sheet['objects_named' + key] = len(named)
        out.append(sheet)
        m.node('sheet:%d' % n, 'logic_sheet', title=sheet['title'], instances=group)
        for i in group:
            m.relate('logic:%d' % i, 'drawn_on', 'sheet:%d' % n, 'derived', ['generator worksheet grouping'])
    return out


def _orphans(m, rt, names):
    for rid, o in rt['objects'].items():
        if rid >= GENERATED_MIN:
            continue
        uses = [r for r in m.out(s='object:%d' % rid) + m.out(o='object:%d' % rid) if r['p'] != 'has_group_address']
        if not uses:
            m.find('object_unreferenced', 'info', 'object %d (%s) is used by no QuadClient function, logic, alias, '
                   'archive or list' % (rid, o['ga'] or 'internal'), object=rid, group_address=o['ga'])


# --------------------------------------------------------------------------- investigation

def investigate(model):
    """Unresolved references with candidate explanations. Candidates are inferred and are never applied."""
    nodes = {n['id']: n for n in model['nodes']}
    rels = model['relations']
    used = collections.defaultdict(list)
    for r in rels:
        for x in (r['s'], r['o']):
            if x.startswith('object:'):
                used[x].append(r)
    out = []
    for f in model['findings']:
        if f['kind'] != 'slot_object_unresolved' or (f.get('tag') or 0) >= GENERATED_MIN:
            continue
        fn = 'function:%s' % f['function']
        # datatype that the same template slot has elsewhere
        types = collections.Counter()
        for r in rels:
            if r['p'] == 'fills_slot' and r['o'] == 'slot:%s/%s' % (f['template'], f['slot']):
                types[nodes[r['s']].get('datatype')] += 1
        # group-address middle groups of the function's other objects
        mids, own = collections.Counter(), set()
        for r in rels:
            if r['p'] == 'serves_function' and r['o'] == fn:
                ga = nodes[r['s']].get('group_address')
                own.add(ga)
                if ga and ga.count('/') == 2:
                    mids[ga.rsplit('/', 1)[0]] += 1
        cands = []
        for nid, n in nodes.items():
            if n['kind'] != 'object' or n.get('generated'):
                continue
            if any(r['p'] in ('serves_function', 'shown_in_header', 'shown_in_plugin') for r in used.get(nid, [])):
                continue
            if n.get('group_address') and n.get('group_address') in own:
                continue                 # the same telegram stream as an object the function already uses
            score, why = 0, []
            if types and n.get('datatype') in types:
                score += 2
                why.append('datatype %s like this slot elsewhere' % n.get('datatype_name'))
            ga = n.get('group_address')
            if ga and ga.count('/') == 2 and ga.rsplit('/', 1)[0] in mids:
                score += 3
                why.append('group address in %s/*, like the function\'s other objects' % ga.rsplit('/', 1)[0])
            if score >= 3:
                cands.append({'object': n['runtime_id'], 'group_address': ga, 'score': score, 'why': why})
        cands.sort(key=lambda c: (-c['score'], c['object']))
        out.append({'finding': f['message'], 'function': f['function'], 'slot': f['slot'],
                    'slot_caption': f.get('slot_caption'), 'tag': f['tag'], 'evidence': 'inferred',
                    'note': 'candidates only; the binding is not changed', 'candidates': cands[:5]})
    for f in model['findings']:
        if f['kind'] == 'alias_group_address_unowned':
            out.append({'finding': f['message'], 'object': f['object'], 'group_address': f['group_address'],
                        'evidence': 'observed', 'note': 'the sender of this group address is outside the HomeServer '
                        'project (another KNX device); without an ETS inventory its meaning stays open'})
    return out


# --------------------------------------------------------------------------- entry points

def load_input(path):
    """records and files of a decoded folder, a PRG.DAT or an HST (via prg_to_hs3.load_source)."""
    import prg_to_hs3
    records, files, _ = prg_to_hs3.load_source(path)
    return records, files


def name_map(model, policy='observed'):
    """runtime object ID -> proposed name under a naming policy ('observed' or 'inferred')."""
    if policy not in ('observed', 'inferred'):
        raise SemanticsError('naming policy: observed or inferred')
    out = {}
    for rid, e in model['names'].items():
        if e['evidence'] == 'observed' or policy == 'inferred':
            out[int(rid)] = e
    return out


def text_summary(model, unresolved=None):
    s = model['summary']
    lines = ['QuadClient semantic model (%s %s)' % (TOOL, TOOL_VERSION),
             'objects: %d; named from observed roles: %d; inferred: %d; unnamed: %d'
             % (s['objects'], s['objects_named_observed'], s['objects_named_inferred'], s['objects_unnamed']),
             'relations: %s' % ', '.join('%s %d' % kv for kv in sorted(s['relations'].items())),
             'logic sheets: %d (%d with a description from named objects)'
             % (s['logic_sheets'], sum(1 for x in model['logic_sheets'] if x['title']))]
    if s['findings']:
        lines.append('findings: %s' % ', '.join('%s %d' % kv for kv in sorted(s['findings'].items())))
    for u in unresolved or []:
        lines.append('- %s' % u['finding'])
        for c in u.get('candidates', []):
            lines.append('    candidate object %s (%s): %s' % (c['object'], c['group_address'] or 'internal', '; '.join(c['why'])))
    return '\n'.join(lines)


def build_from_paths(source, templates_dir=None, expert_root=None, lang='en'):
    records, files = load_input(source)
    templates = {}
    if templates_dir is None and expert_root:
        import prg_to_hs3
        templates_dir = prg_to_hs3.find_templates(expert_root)
    if templates_dir:
        templates = load_template_library(templates_dir, lang, find_global_language(expert_root))
    return build_model(records, files, templates, load_module_names(expert_root, lang), lang)


# --------------------------------------------------------------------------- self-test

def _fixture(tmp):
    """A synthetic installation: one template, one logic module name file. No vendor content."""
    tpl = tmp / 'templates' / '9-1'
    tpl.mkdir(parents=True)
    (tpl / 'interface.xml').write_text(
        '<?xml version="1.0" encoding="utf-8"?><template has_timer="true" function_key="light" folder="light"><slots>'
        '<slot id="sw" text="#9-1_sw" help="" type="KO_NUM"/><slot id="fb" text="#9-1_fb" help="" type="KO_NUM"/>'
        '<slot id="txt" text="#9-1_txt" help="" type="KO_ALPHA"/><slot id="opt" text="Optional" help="" type="KO_NUM"/>'
        '<_slot id="old" text="x" help="" type="KO_NUM"/>'
        '<internal id="gen" connect="x.y" dtype="14"/>'
        '<parameter id="par_mode" text="#9-1_mode" help="" type="SELECT" default="1">'
        '<entry id="1" name="#9-1_m1"/><entry id="2" name="#9-1_m2"/><dependency id="opt" visible_selection="2"/>'
        '</parameter></slots><subtemplates><subtemplate text="#9-1_s0"/><subtemplate text="#9-1_s1"/></subtemplates>'
        '<hslogic id="cp" co_min="1000001000" co_max="1000999999"><connections><node logic="a.b" slot="sw"/>'
        '</connections></hslogic></template>', 'utf-8')
    (tpl / 'config_lang.xml').write_text(
        '<?xml version="1.0" encoding="utf-8"?><language>'
        + ''.join('<text key="%s" default="%s"><lang id="en" value="%s"/></text>' % (k, d, e) for k, d, e in (
            ('#9-1_sw', 'Schalten', 'Switching'), ('#9-1_fb', 'Rueckmeldung', 'Feedback'), ('#9-1_txt', 'Text', 'Text'),
            ('#9-1_mode', 'Modus', 'Mode'), ('#9-1_m1', 'Eins', 'One'), ('#9-1_m2', 'Zwei', 'Two'),
            ('#9-1_s0', 'Normal', 'Normal'), ('#9-1_s1', 'Invers', 'Inverted'))) + '</language>', 'utf-8')
    (tpl / 'version.xml').write_text('<template><header><id>9-1</id><version>1.0</version><name>#9-1_sw</name>'
                                     '</header></template>', 'utf-8')
    expert = tmp / 'expert'
    (expert / 'dat' / 'en').mkdir(parents=True)
    (expert / 'dat' / 'en' / 'logstruc.txt').write_bytes(
        b'item|"Gate"|"AND, 2 Inpt"|2|9002|0|2|"E1"|"E2"|1|"A1"|"HS commands (A1)"\r\n')
    (expert / 'logic').mkdir()
    (expert / 'logic' / '19001_Test.hsl').write_bytes(b'5000|"Test module"|0|1|"In"|1|"Out"\r\n')
    return tmp / 'templates', expert


CLIENT = b'''<?xml version="1.0" encoding="utf-8"?><project>
<menu><mnu_item txt1="Lights" txt2=""><cmd type="4" device_group="20"/><state type="1" tag="5005"/></mnu_item></menu>
<rooms><floor uid="10" parent="0" txt="Ground"/><room uid="11" id="11" parent="10" txt="Kitchen" device_group="21"/>
<floor txt="Attic"/><room id="12" txt="Bedroom" device_group="22"/></rooms>
<device_groups><device_group id="20" title="Lights"><device id="0" text="Kitchen"/><device id="100" text="Ceiling"/></device_group>
<device_group id="21" title=""><device id="100" text="Ceiling light"/></device_group>
<device_group id="22" title=""><device id="101" text="Lamp"/></device_group></device_groups>
<devices>
<device id="100" txt="House\\Kitchen\\Ceiling" template="9-1_1" uhr="1000000007"><connect slot="sw" tag="5001"/><connect slot="fb" tag="5002"/>
<connect slot="txt" tag="5001"/><connect slot="gen" tag="1000001001"/><set parameter="par_mode" value="1"/></device>
<device id="101" txt="Lamp" template="9-1"><connect slot="sw" tag="5003"/><connect slot="fb" tag="5099"/><set parameter="par_mode" value="2"/></device>
<device id="102" txt="Lost" template="7-7"><connect slot="x" tag="5004"/></device>
</devices><header><temp_in tag="5006"/></header></project>'''


def _records():
    obj = lambda i, ext, typ, ga: '4000|%d|%s|%d|"%s"|"0"|"0"|"1"|"0"|""|0|0|0|1|""|""|""|""|0|0|1|1' % (i, ext, typ, ga)
    return [obj(1, '1', 1, '1/1/1'), obj(2, '1', 1, '1/1/2'), obj(3, '1', 1, '1/2/1'), obj(4, '1', 1, '1/1/3'),
            obj(5, '2', 1, ''), obj(6, '1', 4, '3/0/1'), obj(7, '1', 1, '1/1/9'), obj(8, '1', 1, '1/2/1'),
            obj(9, '2', 1, ''), obj(10, '1', 1, '9/9/9'), obj(11, '1', 1, '1/2/7'), obj(12, '2', 1, ''),
            obj(1000001001, '2', 14, ''), obj(1000001002, '2', 14, ''),
            '4002|7|"1/1/1"', '4002|2|"4/4/4"',
            '6001|1|9002|1|0', '6003|1|1|0|2|1', '6003|1|2|0|2|2', '6004|1|1|9',
            '6001|2|19001|1|0', '6003|2|1|0|3|1|1', '6004|2|1|12',
            '6001|1000000001|9999|1|0', '6003|1000000001|1|0|2|1000001001', '6004|1000000001|1|1000001002',
            '6003|1000000001|2|0|2|1',
            '4101|1|"Kitchen energy"|"%.1f"|6|"%.1f"|0', '4111|1|"Front door"|10|"%.0f"|""']


def run_self_test():
    import shutil
    import tempfile
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='quad_semantics_test_'))
    checks = []
    try:
        tdir, expert = _fixture(tmp)
        templates = load_template_library(tdir, 'en')
        t = templates['9-1']
        checks += [('template texts resolved in the chosen language', t['slots']['sw']['caption'] == 'Switching'
                    and t['parameters']['par_mode']['entries']['2'] == 'Two' and t['subtemplates'][1] == 'Inverted'),
                   ('disabled template elements skipped', 'old' not in t['slots']),
                   ('generated slot and logic nodes read', t['slots']['gen']['internal'] and t['slots']['gen']['dtype'] == 14
                    and t['generated_logic'][0]['nodes'][0]['slot'] == 'sw')]
        de = load_template_library(tdir, 'xx')
        checks.append(('missing language falls back to the default text', de['9-1']['slots']['sw']['caption'] == 'Schalten'))
        modules = load_module_names(expert, 'en')
        checks.append(('module and port names from logstruc.txt and HSL headers',
                       modules['9002']['name'] == 'Gate AND, 2 Inpt' and modules['9002']['inputs'] == ['E1', 'E2']
                       and modules['19001']['name'] == 'Test module' and modules['19001']['outputs'] == ['Out']))
        files = {QC + 'CLIENT/CLIENT_PROJECT.XML': CLIENT,
                 QC + 'SYSTEM/TRANS_KO.TXT': b'5001|1\n5002|2\n5003|3\n5004|4\n5005|5\n5006|6\n1000001001|1000001001\n',
                 QC + 'SYSTEM/USER_KO.TXT': b'5001|3|1\n'}
        records = _records()
        before = list(records)
        model = build_model(records, files, templates, modules, 'en')
        names = model['names']
        kinds = collections.Counter(f['kind'] for f in model['findings'])
        rel = lambda s, p, o: [r for r in model['relations'] if r['s'] == s and r['p'] == p and r['o'] == o]
        checks += [
            ('input records are not modified', records == before),
            ('object named from function place and slot captions (observed)',
             names['1']['name'] == 'QuadClient\\Ground\\Kitchen\\Ceiling light - Switching / Text'
             and names['1']['evidence'] == 'observed'),
            ('room under a floor by parent attribute is observed',
             rel('room:11', 'located_in', 'floor:10')[0]['evidence'] == 'observed'),
            ('room without parent attribute: floor by document order is inferred',
             rel('room:12', 'located_in', 'floor:pos1')[0]['evidence'] == 'inferred'),
            ('parameter value carries its template meaning',
             any(r['p'] == 'has_parameter' and r['detail']['meaning'] == 'One' for r in model['relations'])),
            ('header object named', names['6']['name'] == 'QuadClient\\Header\\indoor temperature'),
            ('menu state object named', names['5']['leaf'] == 'Lights - menu state'),
            ('text slot with a numeric object reported', kinds['slot_datatype_mismatch'] == 1),
            ('unresolved slot reported with template slot caption',
             any(f['kind'] == 'slot_object_unresolved' and f['tag'] == 5099 and f['slot_caption'] == 'Feedback'
                 for f in model['findings'])),
            ('uninstalled template reported', kinds['template_not_installed'] == 1),
            ('slot hidden by a parameter is not reported as unconnected; a visible one is',
             not any(f['kind'] == 'slot_unconnected' and f['function'] == '100' and f['slot'] == 'opt'
                     for f in model['findings'])
             and any(f['kind'] == 'slot_unconnected' and f['function'] == '101' and f['slot'] == 'opt'
                     for f in model['findings'])),
            ('alias owner named by inference, marked as inferred',
             names['7']['evidence'] == 'inferred' and names['7']['from_object'] == 1),
            ('alias to a group address no object owns is a finding', kinds['alias_group_address_unowned'] == 1),
            ('same main group address: inferred with high confidence',
             names['8']['evidence'] == 'inferred' and names['8']['confidence'] == 'high'),
            ('logic-only object named from its neighbours, inferred',
             names['9']['evidence'] == 'inferred' and 'Gate AND, 2 Inpt' in names['9']['leaf']),
            ('generated logic attributed to its function (observed)',
             any(r['p'] == 'implements' and r['o'] == 'function:100' and r['evidence'] == 'observed'
                 for r in model['relations'])),
            ('generated object internal to the function is derived and named as inferred',
             names['1000001002']['evidence'] == 'inferred'
             and rel('object:1000001002', 'internal_to', 'function:100')[0]['evidence'] == 'derived'),
            ('archive and status-list titles name objects (observed)',
             names['10']['name'] == 'Status list\\Front door'),
            ('worksheet described from named objects', model['logic_sheets'][0]['title'] is not None
             and 'Gate AND, 2 Inpt' in model['logic_sheets'][0]['description']),
            ('logic ports carry their installed names', any(r['p'] == 'feeds' and r['detail'].get('input_name') == 'E2'
                                                         for r in model['relations'])),
            ('every inferred relation has a rule and confidence',
             all(r.get('rule') and r.get('confidence') for r in model['relations'] if r['evidence'] == 'inferred')),
            ('policy observed leaves inferred names out', all(e['evidence'] == 'observed'
                                                             for e in name_map(model, 'observed').values())),
            ('model is JSON serialisable', bool(json.dumps(model))),
        ]
        inv = investigate(model)
        cand = next((u for u in inv if u.get('tag') == 5099), {})
        checks.append(('investigation proposes candidates by datatype and group address, never applied',
                       cand.get('candidates') and cand['candidates'][0]['object'] == 11
                       and cand['note'].startswith('candidates only')))
        try:
            build_model([], {QC + 'CLIENT/CLIENT_PROJECT.XML': b'<!DOCTYPE x [<!ENTITY a "b">]><project/>'})
            checks.append(('XML with a DTD refused', False))
        except SemanticsError:
            checks.append(('XML with a DTD refused', True))
        empty = build_model(records, {})
        checks.append(('without a QuadClient project: no observed QuadClient names, model still built',
                       empty['sources']['client_project'] is False and '10' in empty['names']))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('source', nargs='?', help='prg_decode output folder, a PRG.DAT or an HST')
    ap.add_argument('--expert', help='Expert program folder (template library, shared texts, logic module names)')
    ap.add_argument('--templates', help='QuadConfig template folder (quad/templates/data), if not found via --expert')
    ap.add_argument('--lang', default='en', help='language of template and module texts (default %(default)s)')
    ap.add_argument('--out', help='write the model as JSON to this new file (it holds installation data: keep it local)')
    ap.add_argument('--investigate', action='store_true', help='list unresolved references with candidate explanations')
    ap.add_argument('--self-test', action='store_true', help='run the synthetic tests')
    args = ap.parse_args(argv)
    if args.self_test:
        return run_self_test()
    if not args.source:
        ap.error('source is required')
    try:
        model = build_from_paths(args.source, args.templates, args.expert, args.lang)
    except (SemanticsError, prg_decode.DecodeError, OSError) as exc:
        print('ERROR:', exc, file=sys.stderr)
        return 1
    unresolved = investigate(model) if args.investigate else None
    if unresolved is not None:
        model['investigation'] = unresolved
    if args.out:
        with open(args.out, 'x', encoding='utf-8') as fh:
            json.dump(model, fh, indent=1, ensure_ascii=False)
    print(text_summary(model, unresolved))
    return 0


if __name__ == '__main__':
    sys.exit(main())
