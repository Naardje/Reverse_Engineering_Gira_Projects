#!/usr/bin/env python3
"""PRG.DAT decoder v0.1.0 (experimental) - offline, read-only.

Turns a compiled Gira HomeServer program download (PRG.DAT, as retrieved by step 01) into a
versioned JSON projection: container integrity, embedded file directory, runtime records,
communication objects, aliases, logic, and the QuadClient layer (registers, functions,
connections, navigation).

Usage:
    python3 prg_decode.py --self-test
    python3 prg_decode.py prg.dat -o projection.json [--records records.txt] [--extract DIR]

Nothing is executed from the input. The pickle blocks are read with a primitive-only opcode
allowlist, XML is parsed without DTDs or entities, and every offset and size is bounded.
Standard library only; Python 3.8 or newer.

The output describes YOUR installation. Keep it local: do not publish it.
"""
import argparse
import collections
import hashlib
import io
import json
import os
import pathlib
import pickle
import pickletools
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib

TOOL = 'prg_decode'
TOOL_VERSION = '0.1.0'
SCHEMA = 'gira-prg-projection'
SCHEMA_VERSION = 1

MAX_INPUT = 64 * 1024 * 1024        # largest accepted PRG.DAT
MAX_INFLATED = 64 * 1024 * 1024     # largest accepted decompressed block
MAX_PICKLE_OPS = 2000000
HEADER_SIZE = 29                    # 16-byte digest, 1 byte, three uint32 at offset 17

# Primitive pickle opcodes only: strings, numbers, lists, tuples, dicts, memo. No globals,
# reduce, build, object construction or persistent IDs.
SAFE_PICKLE_OPS = frozenset("""
    PROTO FRAME STOP MARK POP POP_MARK DUP
    NONE NEWTRUE NEWFALSE INT BININT BININT1 BININT2 LONG LONG1 LONG4 FLOAT BINFLOAT
    STRING BINSTRING SHORT_BINSTRING UNICODE BINUNICODE SHORT_BINUNICODE BINUNICODE8
    BINBYTES SHORT_BINBYTES BINBYTES8
    EMPTY_LIST APPEND APPENDS LIST EMPTY_TUPLE TUPLE TUPLE1 TUPLE2 TUPLE3
    EMPTY_DICT DICT SETITEM SETITEMS
    PUT BINPUT LONG_BINPUT GET BINGET LONG_BINGET MEMOIZE
""".split())

GA_RE = re.compile(r'^\d{1,2}/\d{1,2}/\d{1,3}$')
INT_RE = re.compile(r'^-?\d+$')

QUAD = 'OPT/QUAD/'
QUAD_FILES = {
    'project': QUAD + 'CLIENT/CLIENT_PROJECT.XML',
    'translations': QUAD + 'SYSTEM/TRANS_KO.TXT',
    'rights': QUAD + 'SYSTEM/USER_KO.TXT',
    'users': QUAD + 'SYSTEM/USER_STAMM.TXT',
}

# Interpretation level of each record family handled below. Everything else is reported
# under unresolved_record_types and kept verbatim in --records output.
INTERPRETED = {
    '4000': 'communication object',
    '4002': 'alias (additional group address of an object)',
    '5001': 'logic module definition',
    '5002': 'logic module input',
    '5003': 'logic module memory',
    '5004': 'logic module output',
    '5012': 'logic module formula (inert text)',
    '6001': 'logic block instance',
    '6003': 'logic instance input binding',
    '6004': 'logic instance output to object',
    '6005': 'logic instance output command',
    '8005': 'HomeServer user (raw fields, partly interpreted)',
    '8006': 'HomeServer user IP release (raw fields)',
    '8013': 'HomeServer user flags (raw fields)',
}


class DecodeError(ValueError):
    """The input is not a PRG.DAT layout this tool understands. Nothing is guessed."""


def require(ok, message):
    if not ok:
        raise DecodeError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- container

class _PrimitiveUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        raise DecodeError('pickle tried to load a class; refused')

    def persistent_load(self, pid):
        raise DecodeError('pickle tried a persistent lookup; refused')


def _check_primitive(value, depth=0):
    require(depth < 64, 'pickle nesting too deep')
    if isinstance(value, (str, bytes, int, float, bool)) or value is None:
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _check_primitive(item, depth + 1)
        return
    if isinstance(value, dict):
        for k, v in value.items():
            _check_primitive(k, depth + 1)
            _check_primitive(v, depth + 1)
        return
    raise DecodeError('pickle produced a non-primitive value')


def unpack_block(data, max_inflated=MAX_INFLATED):
    """gzip-compressed pickle of primitive values -> Python value."""
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        raw = inflater.decompress(data, max_inflated + 1)
    except zlib.error as exc:
        raise DecodeError('block is not valid gzip: %s' % exc)
    require(len(raw) <= max_inflated and not inflater.unconsumed_tail, 'block inflates beyond the size limit')
    require(inflater.eof and not inflater.unused_data, 'gzip block truncated or followed by extra bytes')
    try:
        ops = []
        for op, _arg, pos in pickletools.genops(raw):
            require(op.name in SAFE_PICKLE_OPS, 'pickle opcode %s is not allowed' % op.name)
            ops.append(pos)
            require(len(ops) <= MAX_PICKLE_OPS, 'pickle has too many operations')
    except DecodeError:
        raise
    except Exception as exc:
        raise DecodeError('pickle stream is malformed: %s' % exc)
    require(ops and ops[-1] == len(raw) - 1, 'bytes after the pickle STOP opcode')
    try:
        value = _PrimitiveUnpickler(io.BytesIO(raw), encoding='latin1').load()
    except DecodeError:
        raise
    except Exception as exc:
        raise DecodeError('pickle could not be read: %s' % exc)
    _check_primitive(value)
    return value


def read_container(raw, max_inflated=MAX_INFLATED):
    """Validate the PRG.DAT container and return (container_report, files, records)."""
    require(HEADER_SIZE <= len(raw) <= MAX_INPUT, 'unexpected file size %d' % len(raw))
    digest_ok = hashlib.md5(raw[16:]).digest() == raw[:16]
    # Not fatal: other firmware versions may use the first bytes differently. Damage is still caught by
    # the gzip checks and by the per-extent MD5 below; the mismatch is reported as a problem.
    index_at, records_at, end = struct.unpack_from('<III', raw, 17)
    require(HEADER_SIZE <= index_at < records_at < end == len(raw),
            'header offsets do not describe this file (index %d, records %d, end %d, size %d)'
            % (index_at, records_at, end, len(raw)))

    index = unpack_block(raw[index_at:records_at], max_inflated)
    # Four groups were observed (4.4); any number of groups with the same entry layout is accepted.
    require(isinstance(index, list) and 1 <= len(index) <= 64 and all(isinstance(g, dict) for g in index),
            'unsupported directory layout (expected a list of dictionaries)')

    files = collections.OrderedDict()
    entries = []
    extent_users = collections.Counter()
    for group_no, group in enumerate(index):
        for path, extent in group.items():
            require(isinstance(path, str) and path and len(path) <= 1024, 'invalid embedded file name')
            require(isinstance(extent, tuple) and len(extent) == 3, 'invalid extent for %r' % path)
            offset, length, tag = extent
            require(type(offset) is int and type(length) is int and isinstance(tag, str),
                    'invalid extent types for %r' % path)
            require(HEADER_SIZE <= offset and 0 <= length and offset + length <= index_at,
                    'extent of %r lies outside the data area' % path)
            digest, sep, size_text = tag.rpartition('_')
            require(sep == '_' and len(digest) == 16 and size_text.isdigit(), 'unexpected extent tag for %r' % path)
            try:
                digest_bytes = digest.encode('latin1')
            except UnicodeEncodeError:
                raise DecodeError('unexpected extent tag for %r' % path)
            data = raw[offset:offset + length]
            md5_ok = hashlib.md5(data).digest() == digest_bytes and int(size_text) == length
            key = path.upper()
            require(key not in files, 'embedded file %r listed twice' % path)
            files[key] = data
            extent_users[(offset, length)] += 1
            entries.append({'group': group_no, 'path': path, 'offset': offset, 'length': length,
                            'md5_ok': md5_ok, 'sha256': sha256(data)})
    for e in entries:
        e['shared_extent'] = extent_users[(e['offset'], e['length'])] > 1

    block = unpack_block(raw[records_at:end], max_inflated)
    require(isinstance(block, list) and len(block) == 1 and isinstance(block[0], list)
            and all(isinstance(r, str) for r in block[0]), 'unsupported record block layout')
    records = block[0]

    report = {
        'header_md5_ok': digest_ok,
        'header_byte_16': raw[16],
        'index_offset': index_at,
        'records_offset': records_at,
        'directory_groups': [len(g) for g in index],
        'embedded_files': len(entries),
        'embedded_md5_failures': sum(not e['md5_ok'] for e in entries),
        'shared_extents': sum(1 for n in extent_users.values() if n > 1),
        'entries': entries,
    }
    return report, files, records


# --------------------------------------------------------------------------- records

def split_record(line):
    """Split a record on '|' outside double quotes. Returns (fields, quotes_balanced)."""
    fields, cur, quoted = [], [], False
    for ch in line:
        if ch == '"':
            quoted = not quoted
            cur.append(ch)
        elif ch == '|' and not quoted:
            fields.append(''.join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append(''.join(cur))
    return fields, not quoted


def unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1]
    return value


def as_int(value):
    value = value.strip()
    return int(value) if INT_RE.match(value) else None


def decode_records(records, problems):
    rows = []
    unparsed = []
    for line_no, line in enumerate(records, 1):
        fields, balanced = split_record(line)
        code = fields[0].strip()
        if not code.isdigit() or not balanced:
            unparsed.append({'line': line_no, 'reason': 'no numeric record code' if balanced else 'unbalanced quotes'})
            continue
        rows.append((line_no, code, fields))
    counts = collections.Counter(code for _, code, _ in rows)

    objects = collections.OrderedDict()
    aliases = []
    for line_no, code, f in rows:
        if code == '4000':
            oid = as_int(f[1]) if len(f) > 4 else None
            if oid is None:
                problems.append({'kind': 'malformed_object', 'line': line_no})
                continue
            if oid in objects:
                problems.append({'kind': 'duplicate_object_id', 'id': oid, 'line': line_no})
                continue
            ga = unquote(f[4])
            if ga and not GA_RE.match(ga):
                problems.append({'kind': 'unexpected_group_address', 'id': oid, 'value': ga})
            objects[oid] = {'id': oid, 'class_code': as_int(f[2]), 'type_code': as_int(f[3]),
                            'group_address': ga or None, 'line': line_no, 'field_count': len(f),
                            'fields': f, 'aliases': [], 'quad_ids': []}
        elif code == '4002':
            owner = as_int(f[1]) if len(f) >= 3 else None
            target = unquote(f[2]) if len(f) >= 3 else ''
            if owner is None or not GA_RE.match(target):
                problems.append({'kind': 'malformed_alias', 'line': line_no})
                continue
            aliases.append({'owner_id': owner, 'group_address': target, 'line': line_no})
    for a in aliases:
        o = objects.get(a['owner_id'])
        if o is None:
            problems.append({'kind': 'alias_owner_missing', 'owner_id': a['owner_id'], 'line': a['line']})
        else:
            o['aliases'].append(a['group_address'])
            a['owner_group_address'] = o['group_address']

    modules = collections.OrderedDict()
    instances = collections.OrderedDict()
    part = {'5002': 'inputs', '5003': 'memory', '5004': 'outputs', '5012': 'formulas'}
    for line_no, code, f in rows:
        if code == '5001':
            mid = as_int(f[1]) if len(f) > 1 else None
            if mid is None or mid in modules:
                problems.append({'kind': 'malformed_or_duplicate_module', 'line': line_no})
                continue
            modules[mid] = {'id': mid, 'line': line_no, 'fields': f, 'inputs': [], 'memory': [], 'outputs': [], 'formulas': []}
    for line_no, code, f in rows:
        if code in part:
            mid = as_int(f[1]) if len(f) > 1 else None
            if mid not in modules:
                problems.append({'kind': 'module_part_without_definition', 'record': code, 'line': line_no})
                continue
            modules[mid][part[code]].append(f[2:])
        elif code == '6001':
            iid = as_int(f[1]) if len(f) > 1 else None
            if iid is None or iid in instances or len(f) < 4:
                problems.append({'kind': 'malformed_or_duplicate_instance', 'line': line_no})
                continue
            instances[iid] = {'id': iid, 'module_id': as_int(f[2]), 'key': as_int(f[3]), 'line': line_no,
                              'fields': f, 'inputs': [], 'outputs': [], 'commands': []}
    for line_no, code, f in rows:
        if code not in ('6003', '6004', '6005'):
            continue
        iid = as_int(f[1]) if len(f) > 1 else None
        inst = instances.get(iid)
        if inst is None:
            problems.append({'kind': 'binding_without_instance', 'record': code, 'line': line_no})
            continue
        if code == '6003' and len(f) >= 6:
            kind = {'1': 'constant', '2': 'object', '3': 'instance_output'}.get(f[4].strip(), 'unknown')
            entry = {'input': as_int(f[2]), 'kind': kind, 'fields': f[2:]}
            if kind == 'constant':
                entry['value'] = unquote(f[5])
            elif kind == 'object':
                entry['object_id'] = as_int(f[5])
            elif kind == 'instance_output':
                entry['source_instance'] = as_int(f[5])
                entry['source_output'] = as_int(f[6]) if len(f) > 6 else None
            inst['inputs'].append(entry)
        elif code == '6004' and len(f) >= 4:
            inst['outputs'].append({'output': as_int(f[2]), 'object_id': as_int(f[3]), 'fields': f[2:]})
        elif code == '6005' and len(f) >= 7:
            # fields 3 and 4 are not yet interpreted; kept verbatim in 'fields'
            inst['commands'].append({'output': as_int(f[2]), 'object_id': as_int(f[5]), 'send_flag': as_int(f[6]), 'fields': f[2:]})
        else:
            problems.append({'kind': 'malformed_binding', 'record': code, 'line': line_no})
    for inst in instances.values():
        if inst['module_id'] not in modules:
            problems.append({'kind': 'instance_module_missing', 'instance': inst['id'], 'module_id': inst['module_id']})
        refs = [x.get('object_id') for x in inst['inputs'] + inst['outputs'] + inst['commands'] if x.get('object_id') is not None]
        for r in refs:
            if r not in objects:
                problems.append({'kind': 'logic_object_missing', 'instance': inst['id'], 'object_id': r})
        for x in inst['inputs']:
            if x['kind'] == 'instance_output' and x.get('source_instance') not in instances:
                problems.append({'kind': 'logic_source_instance_missing', 'instance': inst['id'], 'source': x.get('source_instance')})

    unresolved = {c: n for c, n in sorted(counts.items(), key=lambda kv: int(kv[0])) if c not in INTERPRETED}
    return {
        'counts': dict(sorted(counts.items(), key=lambda kv: int(kv[0]))),
        'objects': objects,
        'aliases': aliases,
        'modules': modules,
        'instances': instances,
        'unresolved_record_types': unresolved,
        'unparsed_lines': unparsed,
    }


# --------------------------------------------------------------------------- QuadClient

def parse_register(data, name, columns, problems):
    """Lines 'id|a[|b]' of integers -> {id: [a, b]}. Malformed lines are reported, not guessed."""
    out = collections.OrderedDict()
    try:
        text = data.decode('ascii')
    except UnicodeDecodeError:
        problems.append({'kind': 'register_not_ascii', 'register': name})
        return out
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        f = line.split('|')
        if len(f) != columns or not all(INT_RE.match(x) for x in f):
            problems.append({'kind': 'register_line_malformed', 'register': name, 'line': n})
            continue
        key = int(f[0])
        if key in out:
            problems.append({'kind': 'register_duplicate', 'register': name, 'id': key})
            continue
        out[key] = [int(x) for x in f[1:]]
    return out


def parse_xml(data):
    upper = data.upper()
    require(b'<!DOCTYPE' not in upper and b'<!ENTITY' not in upper, 'XML with DTD or entities refused')
    try:
        return ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError) as exc:     # LookupError: unknown declared encoding
        raise DecodeError('client_project.xml is not well-formed: %s' % exc)


def usergroup_bits(mask):
    """User-group bitmask -> sorted 0-based bit positions (numbering of groups in QuadConfig not asserted)."""
    if mask is None or mask < 0:
        return []
    return [i for i in range(mask.bit_length()) if mask >> i & 1]


def parse_quad_users(data, problems):
    """user_stamm.txt -> list of QuadClient login users.

    Layout per line: "name"|"password"|usergroups|su|rsu|rsy|rno, the order in which QuadConfig's converter
    writes it (see the reconstruction format notes). su is the superuser flag; rsu, rsy and rno are kept as
    numbers without interpretation.
    """
    users = []
    for n, line in enumerate(data.decode('latin1').splitlines(), 1):
        if not line.strip():
            continue
        f, balanced = split_record(line)
        nums = [as_int(x) for x in f[2:]]
        if not balanced or len(f) != 7 or any(x is None for x in nums):
            problems.append({'kind': 'quad_user_line_malformed', 'line': n})
            continue
        users.append({'name': unquote(f[0]), 'password': unquote(f[1]), 'usergroups': nums[0],
                      'usergroup_bits': usergroup_bits(nums[0]), 'superuser': nums[1] == 1,
                      'rsu': nums[2], 'rsy': nums[3], 'rno': nums[4]})
    names = collections.Counter(u['name'] for u in users)
    for name, count in names.items():
        if count > 1:
            problems.append({'kind': 'quad_user_duplicate', 'count': count})
    return users


def visibility(el):
    return {'qc': el.get('visibleinqc') == '1', 'iphone': el.get('visibleiniphone') == '1',
            'android': el.get('visibleinandroid') == '1'}


def decode_quadclient(files, objects, problems):
    present = {k: (v in files) for k, v in QUAD_FILES.items()}
    if not present['project']:
        return None
    root = parse_xml(files[QUAD_FILES['project']])
    trans = parse_register(files.get(QUAD_FILES['translations'], b''), 'TRANS_KO', 2, problems)
    rights = parse_register(files.get(QUAD_FILES['rights'], b''), 'USER_KO', 3, problems)

    tags = collections.OrderedDict()
    tags_el = root.find('tags')
    for t in (tags_el if tags_el is not None else []):
        tid, ko = as_int(t.get('id', '')), as_int(t.get('ko', ''))
        if tid is None or ko is None or tid in tags:
            problems.append({'kind': 'tag_malformed_or_duplicate', 'id': t.get('id')})
            continue
        tags[tid] = ko
    for qc, target in trans.items():
        o = objects.get(target[0])
        if o is None:
            problems.append({'kind': 'translation_target_missing', 'quad_id': qc, 'object_id': target[0]})
        else:
            o['quad_ids'].append(qc)

    def resolve(tag):
        ko = tags.get(tag)
        oid = trans[ko][0] if ko in trans else None
        o = objects.get(oid)
        return {'quad_id': tag, 'tag_registered': tag in tags, 'translation_registered': ko in trans,
                'rights_registered': ko in rights, 'object_id': oid,
                'group_address': o['group_address'] if o else None,
                'status': 'mapped' if (o is not None and ko in rights) else 'unmapped'}

    groups_el = root.find('device_groups')
    groups = collections.OrderedDict()
    membership = collections.defaultdict(list)
    for g in (groups_el if groups_el is not None else []):
        gid = g.get('id')
        items = []
        for d in g.findall('device'):
            items.append({'device_id': as_int(d.get('id', '')), 'caption': d.get('text'), 'usergroups': d.get('group'),
                          'header': d.get('id') == '0', **visibility(d)})
            if d.get('id') != '0':
                membership[as_int(d.get('id', ''))].append(as_int(gid or ''))
        groups[gid] = {'id': as_int(gid or ''), 'title': g.get('title'), 'devices': items}

    floors, rooms = [], []
    room_groups = set()
    rooms_el = root.find('rooms')
    for e in (rooms_el if rooms_el is not None else []):
        item = {'uid': as_int(e.get('uid', '')), 'parent': as_int(e.get('parent', '')), 'caption': e.get('txt'),
                'usergroups': e.get('group'), 'visible': e.get('visible') == 'True', **visibility(e)}
        if e.tag == 'floor':
            floors.append(item)
        elif e.tag == 'room':
            item['device_group'] = as_int(e.get('device_group', ''))
            room_groups.add(e.get('device_group'))
            if e.get('device_group') not in groups:
                problems.append({'kind': 'room_device_group_missing', 'room': item['uid']})
            rooms.append(item)
        else:
            problems.append({'kind': 'unknown_navigation_element', 'tag': e.tag})
    function_groups = [g['id'] for k, g in groups.items() if k not in room_groups]

    menu = []
    menu_el = root.find('menu')
    for m in (menu_el if menu_el is not None else []):
        cmds = m.findall('cmd')
        entry = {'line1': m.get('txt1'), 'line2': m.get('txt2'), 'icon': m.get('ico'), 'usergroups': m.get('group'),
                 **visibility(m), 'commands': [dict(c.attrib) for c in cmds]}
        menu.append(entry)

    devices = []
    devices_el = root.find('devices')
    device_ids = set()
    for d in (devices_el if devices_el is not None else []):
        did = as_int(d.get('id', ''))
        if did is None or did in device_ids:
            problems.append({'kind': 'function_malformed_or_duplicate', 'id': d.get('id')})
            continue
        device_ids.add(did)
        links = []
        for c in d.findall('connect'):
            tag = as_int(c.get('tag', ''))
            link = {'slot': c.get('slot')}
            if tag is None:
                link.update({'quad_id': None, 'status': 'unconnected'})
            else:
                link.update(resolve(tag))
            links.append(link)
        devices.append({'id': did, 'name': d.get('txt'), 'template': d.get('template'),
                        'groups': membership.get(did, []), 'in_navigation': bool(membership.get(did)),
                        'connections': links,
                        'parameters': [{'parameter': s.get('parameter'), 'value': s.get('value')} for s in d.findall('set')]})
    for gid, g in groups.items():
        for item in g['devices']:
            if not item['header'] and item['device_id'] not in device_ids:
                problems.append({'kind': 'navigation_device_missing', 'group': g['id'], 'device_id': item['device_id']})

    header = {}
    header_el = root.find('header')
    for h in (header_el if header_el is not None else []):
        tag = as_int(h.get('tag', ''))
        header[h.tag] = resolve(tag) if tag is not None else None

    all_links = [l for d in devices for l in d['connections'] if l.get('quad_id') is not None]
    registers = {
        'tags': len(tags), 'translations': len(trans), 'rights': len(rights),
        'sets_equal': set(tags.values()) == set(trans) == set(rights),
        'tags_without_translation': sorted(set(tags.values()) - set(trans)),
        'translations_without_tag': sorted(set(trans) - set(tags.values())),
        'translations_without_rights': sorted(set(trans) - set(rights)),
    }
    users = files.get(QUAD_FILES['users'])
    return {
        'files_present': present,
        'registers': registers,
        'functions': devices,
        'navigation': {'floors': floors, 'rooms': rooms, 'device_groups': list(groups.values()),
                       'function_groups': function_groups, 'menu': menu},
        'header': header,
        'summary': {
            'functions': len(devices),
            'functions_in_navigation': sum(d['in_navigation'] for d in devices),
            'connections': len(all_links),
            'mapped_connections': sum(l['status'] == 'mapped' for l in all_links),
            'unmapped_connections': sum(l['status'] != 'mapped' for l in all_links),
            'floors': len(floors), 'rooms': len(rooms), 'function_groups': len(function_groups), 'menu_items': len(menu),
        },
        'users_file': None if users is None else {'bytes': len(users), 'sha256': sha256(users)},
        # Login users of the QuadClient app, including passwords: needed to rebuild the project.
        'users': [] if users is None else parse_quad_users(users, problems),
    }


# --------------------------------------------------------------------------- users

USER_RECORDS = ('8005', '8006', '8013')


def homeserver_users(records):
    """HomeServer (visualisation) users: records 8005/8006/8013, raw fields.

    Each user is an 8005 record (field 1 = user ID) followed by its 8006 (IP release) and 8013 records.
    8013 field 1 is not the user ID (observed: the same value for every user), so 8006/8013 are attached
    to the preceding 8005 by position. Only some fields are confirmed (see the reconstruction format
    notes), so all fields are kept as written, including name, password and PIN.
    """
    users = []
    for line in records:
        f, _ = split_record(line)
        code = f[0].strip()
        if code not in USER_RECORDS:
            continue
        if code == '8005' or not users:
            users.append({'id': as_int(f[1]) if code == '8005' and len(f) > 1 else None})
        users[-1].setdefault(code, []).append(f)
    return users


def redact(projection, records, files):
    """Copy without passwords, PINs and user records, for sharing a projection (e.g. in a bug report)."""
    projection = json.loads(json.dumps(projection))
    quad = projection.get('quadclient') or {}
    for u in quad.get('users', []):
        u['password'] = None
        u['name'] = None
    if quad.get('users_file'):
        quad['users_file']['sha256'] = None        # a hash of a short file could be brute-forced
    projection['homeserver_users'] = [{'id': u['id'], 'records': sorted(k for k in u if k != 'id')}
                                      for u in projection['homeserver_users']]
    projection['redacted'] = 'user names, passwords, PINs and user records removed'
    records = [r if split_record(r)[0][0].strip() not in USER_RECORDS else '%s|<redacted>' % split_record(r)[0][0]
               for r in records]
    files = collections.OrderedDict((k, v) for k, v in files.items() if k != QUAD_FILES['users'])
    return projection, records, files


# --------------------------------------------------------------------------- projection

def decode(raw, max_inflated=MAX_INFLATED):
    container, files, records = read_container(raw, max_inflated)
    problems = []
    if not container['header_md5_ok']:
        problems.append({'kind': 'header_md5_mismatch',
                         'note': 'first 16 bytes are not the MD5 of the rest (other firmware layout, or damage)'})
    if container['embedded_md5_failures']:
        problems.append({'kind': 'embedded_md5_failures', 'count': container['embedded_md5_failures']})
    rec = decode_records(records, problems)
    quad = decode_quadclient(files, rec['objects'], problems)
    objects = list(rec['objects'].values())
    hs_users = homeserver_users(records)
    summary = {
        'records': len(records),
        'record_types': len(rec['counts']),
        'objects': len(objects),
        'objects_with_group_address': sum(o['group_address'] is not None for o in objects),
        'aliases': len(rec['aliases']),
        'logic_modules': len(rec['modules']),
        'logic_instances': len(rec['instances']),
        'embedded_files': container['embedded_files'],
        'embedded_md5_failures': container['embedded_md5_failures'],
        'unresolved_record_types': len(rec['unresolved_record_types']),
        'problems': len(problems),
        'homeserver_users': len(hs_users),
    }
    if quad:
        summary.update({'quad_' + k: v for k, v in quad['summary'].items()})
        summary['quad_registers_consistent'] = quad['registers']['sets_equal']
        summary['quad_users'] = len(quad['users'])
    return {
        'schema': SCHEMA, 'schema_version': SCHEMA_VERSION, 'tool': TOOL, 'tool_version': TOOL_VERSION,
        'source': {'sha256': sha256(raw), 'bytes': len(raw)},
        'summary': summary,
        'container': container,
        'record_types': rec['counts'],
        'interpreted_record_types': {k: v for k, v in INTERPRETED.items() if k in rec['counts']},
        'unresolved_record_types': rec['unresolved_record_types'],
        'unparsed_lines': rec['unparsed_lines'],
        'objects': objects,
        'aliases': rec['aliases'],
        'logic': {'modules': list(rec['modules'].values()), 'instances': list(rec['instances'].values())},
        'quadclient': quad,
        'homeserver_users': hs_users,
        'problems': problems,
        'note': 'Structural projection of a compiled program. Interpretations marked in the format notes as '
                'provisional remain provisional; unknown records are reported, not interpreted.',
    }, records, files


def safe_relative_path(name):
    """Embedded name -> safe relative path, or None when it could escape the target directory."""
    parts = name.replace('\\', '/').split('/')
    if not parts or any(p in ('', '.', '..') for p in parts):
        return None
    if any(':' in p or p != p.strip() or any(ord(ch) < 32 for ch in p) for p in parts):
        return None
    if parts[0].upper() in ('CON', 'PRN', 'AUX', 'NUL') or re.match(r'^(COM|LPT)\d$', parts[0].upper()):
        return None
    return pathlib.Path(*parts)


def extract(files, target):
    target = pathlib.Path(target)
    require(not target.exists(), 'extraction directory %s already exists; choose a new one' % target)
    target.mkdir(parents=True)
    root = target.resolve()
    written = 0
    for name, data in files.items():
        rel = safe_relative_path(name)
        require(rel is not None, 'refusing unsafe embedded file name %r' % name)
        dest = (root / rel).resolve()
        require(root in dest.parents, 'refusing path outside the extraction directory: %r' % name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, 'xb') as fh:
            fh.write(data)
        written += 1
    return written


def write_new(path, text):
    with open(path, 'x', encoding='utf-8', newline='\n') as fh:
        fh.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Offline, read-only PRG.DAT decoder (experimental).')
    parser.add_argument('prg', nargs='?', help='PRG.DAT retrieved from your own HomeServer')
    parser.add_argument('-o', '--output', help='write the JSON projection to this new file')
    parser.add_argument('--records', help='write the runtime records, one per line, to this new file')
    parser.add_argument('--extract', metavar='DIR', help='write every embedded file into this new directory')
    parser.add_argument('--redact', action='store_true',
                        help='leave out user names, passwords, PINs and user records (for sharing output)')
    parser.add_argument('--auto', action='store_true',
                        help='write projection.json, records.txt and files/ into a new PRG-Decode-<time> folder next to the input')
    parser.add_argument('--self-test', action='store_true', help='run the offline tests and exit')
    args = parser.parse_args(argv)
    if args.self_test:
        return run_self_test()
    if not args.prg:
        parser.error('a PRG.DAT path is required (or --self-test)')
    src = pathlib.Path(args.prg)
    if args.auto:
        if args.output or args.records or args.extract:
            parser.error('--auto cannot be combined with -o, --records or --extract')
        import time
        folder = src.resolve().parent / time.strftime('PRG-Decode-%Y%m%d-%H%M%S')
        args.output, args.records, args.extract = (str(folder / 'projection.json'), str(folder / 'records.txt'),
                                                   str(folder / 'files'))
    for out in (args.output, args.records, args.extract):
        if out and pathlib.Path(out).resolve() == src.resolve():
            parser.error('refusing to overwrite the input file')
    try:
        raw = src.read_bytes()
        projection, records, files = decode(raw)
        if args.redact:
            projection, records, files = redact(projection, records, files)
        if args.auto:
            pathlib.Path(args.output).parent.mkdir()
        if args.output:
            write_new(args.output, json.dumps(projection, ensure_ascii=False, indent=1) + '\n')
        if args.records:
            write_new(args.records, ''.join(r + '\n' for r in records))
        if args.extract:
            extract(files, args.extract)
    except (DecodeError, OSError) as exc:
        print('ERROR: %s' % exc, file=sys.stderr)
        return 1
    print(json.dumps(projection['summary'], indent=2))
    if projection['problems']:
        print('%d problem(s) reported; see "problems" in the projection.' % len(projection['problems']))
    if args.auto:
        print('Written to %s' % pathlib.Path(args.output).parent)
    elif not args.output:
        print('No JSON written. Use -o projection.json to save the full projection.')
    return 0


# --------------------------------------------------------------------------- self-test

def build_prg(records, files=None, groups=None, protocol=2, header_byte=0):
    """Build a synthetic PRG.DAT with the observed layout (test fixture; no real project data)."""
    import gzip
    files = files or {}
    groups = groups or [{}, {}, {k: k for k in files}, {}]
    body = bytearray()
    extents = {}
    for name, data in files.items():
        offset = HEADER_SIZE + len(body)
        body += data
        extents[name] = (offset, len(data), hashlib.md5(data).digest().decode('latin1') + '_%d' % len(data))
    index = [{path: extents[name] for path, name in g.items()} for g in groups]
    index_block = gzip.compress(pickle.dumps(index, protocol=protocol))
    record_block = gzip.compress(pickle.dumps([list(records)], protocol=protocol))
    index_at = HEADER_SIZE + len(body)
    records_at = index_at + len(index_block)
    end = records_at + len(record_block)
    tail = bytes([header_byte]) + struct.pack('<III', index_at, records_at, end) + bytes(body) + index_block + record_block
    return hashlib.md5(tail).digest() + tail


SAMPLE_RECORDS = [
    '1005|"2000-01-01 00:00:00"',
    '4000|1|1|1|"1/1/1"|0|0|1|0|""|0|0|0|1|""|""|""|""|0|0|1|1',
    '4000|2|1|1|"1/2/1"|0|0|1|0|""|0|0|0|1|""|""|""|""|0|0|1|1',
    '4000|3|2|2|""|0|0|100|0|""|0|0|0|1|""|""|""|""|0|0|1|1',
    '4002|1|"1/1/9"',
    '5001|9001|1|2|0|0|0',
    '5002|9001|1|0',
    '5004|9001|1|0|1|1',
    '5012|9001|0|""|"EN[1]<>0"|""|1|0|0|2',
    '6001|1|9001|1|0',
    '6003|1|1|0|2|1',
    '6003|1|2|0|1|"5"',
    '6004|1|1|3',
    '6005|1|1|1|1|2|0',
    '8999|unknown|record',
]
SAMPLE_PROJECT = b'''<?xml version="1.0" encoding="utf-8"?>
<project><menu><mnu_item txt1="Lights" txt2="" ico="" group="1" visibleinqc="1"><cmd type="4" device_group="20"/></mnu_item></menu>
<rooms><floor uid="10" parent="0" txt="Ground floor" group="1" visible="True" visibleinqc="1"/>
<room uid="11" id="11" parent="10" txt="Room A" group="1" device_group="21" visible="True" visibleinqc="1"/></rooms>
<tags><tag id="5001" ko="5001"/><tag id="5002" ko="5002"/></tags>
<device_groups><device_group id="20" title="Lights"><device id="0" text="Room A"/><device id="100" text="Lamp" group="1" visibleinqc="1"/></device_group>
<device_group id="21" title=""><device id="100" text="Lamp" group="1" visibleinqc="1"/></device_group></device_groups>
<devices><device id="100" txt="Lamp" template="1-100"><connect slot="slot_switch" tag="5001"/><connect slot="slot_feedback" tag="5002"/><set parameter="p" value="1"/></device>
<device id="101" txt="Unplaced" template="1-122"><connect slot="slot_temp" tag="5003"/></device></devices>
<header><temp_in tag="5002"/></header></project>'''
SAMPLE_FILES = {
    QUAD_FILES['project']: SAMPLE_PROJECT,
    QUAD_FILES['translations']: b'5001|1\n5002|2\n',
    QUAD_FILES['rights']: b'5001|1|0\n5002|1|0\n',
    QUAD_FILES['users']: b'"admin"|"secret-pw"|5|1|0|0|0\r\n"guest"|"pw2"|2|0|1|0|0\r\n',
    'D1024V/ICON.PNG': b'\x89PNG fake',
}


def run_self_test():
    import gzip
    import tempfile
    import unittest

    class Tests(unittest.TestCase):
        def sample(self, **kw):
            return build_prg(SAMPLE_RECORDS, SAMPLE_FILES, **kw)

        def test_container_and_summary(self):
            p, records, files = decode(self.sample())
            self.assertTrue(p['container']['header_md5_ok'])
            self.assertEqual(p['container']['embedded_md5_failures'], 0)
            self.assertEqual(p['summary']['records'], len(SAMPLE_RECORDS))
            self.assertEqual(p['summary']['objects'], 3)
            self.assertEqual(p['summary']['aliases'], 1)
            self.assertEqual(p['unresolved_record_types'], {'1005': 1, '8999': 1})
            self.assertEqual(p['homeserver_users'], [])
            self.assertEqual(records, SAMPLE_RECORDS)
            self.assertIn('D1024V/ICON.PNG', files)

        def test_python2_style_and_newer_pickles(self):
            for protocol in (0, 1, 2, 4):
                p, _, _ = decode(self.sample(protocol=protocol))
                self.assertEqual(p['summary']['objects'], 3, protocol)

        def test_objects_aliases_logic(self):
            p, _, _ = decode(self.sample())
            o1 = p['objects'][0]
            self.assertEqual((o1['id'], o1['group_address'], o1['aliases'], o1['quad_ids']), (1, '1/1/1', ['1/1/9'], [5001]))
            self.assertIsNone(p['objects'][2]['group_address'])
            inst = p['logic']['instances'][0]
            self.assertEqual([x['kind'] for x in inst['inputs']], ['object', 'constant'])
            self.assertEqual(inst['inputs'][1]['value'], '5')
            self.assertEqual(inst['outputs'][0]['object_id'], 3)
            self.assertEqual(inst['commands'][0]['object_id'], 2)
            self.assertEqual(p['logic']['modules'][0]['formulas'][0][2], '"EN[1]<>0"')
            self.assertEqual(p['problems'], [])

        def test_quadclient(self):
            q, _, _ = decode(self.sample())
            q = q['quadclient']
            self.assertTrue(q['registers']['sets_equal'])
            lamp, unplaced = q['functions']
            self.assertEqual([l['group_address'] for l in lamp['connections']], ['1/1/1', '1/2/1'])
            self.assertTrue(all(l['status'] == 'mapped' for l in lamp['connections']))
            self.assertEqual(lamp['groups'], [20, 21])
            self.assertFalse(unplaced['in_navigation'])
            self.assertEqual(unplaced['connections'][0]['status'], 'unmapped')
            self.assertEqual(q['navigation']['function_groups'], [20])
            self.assertEqual(q['summary']['rooms'], 1)
            self.assertEqual(q['header']['temp_in']['group_address'], '1/2/1')
            self.assertEqual([(u['name'], u['password'], u['usergroup_bits'], u['superuser']) for u in q['users']],
                             [('admin', 'secret-pw', [0, 2], True), ('guest', 'pw2', [1], False)])

        def test_users_and_redaction(self):
            recs = SAMPLE_RECORDS + ['8005|7|"name"|"pw"|"x"|0|"12345"|1', '8006|7|"10.0.0.1"|"10.0.0.9"|0|""', '8013|1|0|1',
                           '8005|8|"n2"|"p2"|"x"|0|""|1', '8006|8|""|""|0|""', '8013|1|0|0']
            p, records, files = decode(build_prg(recs, SAMPLE_FILES))
            self.assertEqual(p['homeserver_users'][0]['id'], 7)
            self.assertEqual([(u['id'], sorted(u)) for u in p['homeserver_users']],
                             [(7, ['8005', '8006', '8013', 'id']), (8, ['8005', '8006', '8013', 'id'])])
            r, rr, rf = redact(p, records, files)
            dump = json.dumps(r) + ''.join(rr) + repr(list(rf))
            for secret in ('secret-pw', 'pw2', '"pw"', '12345', '10.0.0.1', 'admin', 'guest'):
                self.assertNotIn(secret, dump)
            self.assertNotIn(QUAD_FILES['users'], rf)
            self.assertIsNone(r['quadclient']['users_file']['sha256'])
            self.assertIn('8005|<redacted>', rr)
            self.assertEqual(p['quadclient']['users'][0]['password'], 'secret-pw')   # original untouched

        def test_malformed_user_line(self):
            files = dict(SAMPLE_FILES)
            files[QUAD_FILES['users']] = b'"a"|"b"|x\r\n'
            p, _, _ = decode(build_prg(SAMPLE_RECORDS, files))
            self.assertEqual([x['kind'] for x in p['problems']], ['quad_user_line_malformed'])

        def test_header_checksum_is_reported_not_fatal(self):
            raw = bytearray(self.sample())
            raw[0] ^= 1
            p, _, _ = decode(bytes(raw))
            self.assertFalse(p['container']['header_md5_ok'])
            self.assertEqual([x['kind'] for x in p['problems']], ['header_md5_mismatch'])
            raw = bytearray(self.sample())
            raw[-1] ^= 1                      # damaged data is still refused (gzip check)
            with self.assertRaises(DecodeError):
                decode(bytes(raw))

        def test_other_directory_group_counts(self):
            for groups in ([{k: k for k in SAMPLE_FILES}], [{}, {k: k for k in SAMPLE_FILES}, {}, {}, {}, {}]):
                p, _, files = decode(build_prg(SAMPLE_RECORDS, SAMPLE_FILES, groups=groups))
                self.assertEqual(p['container']['directory_groups'], [len(g) for g in groups])
                self.assertIsNotNone(p['quadclient'])

        def test_bad_offsets(self):
            raw = bytearray(self.sample())
            struct.pack_into('<I', raw, 25, len(raw) + 5)
            raw[:16] = hashlib.md5(bytes(raw[16:])).digest()
            with self.assertRaises(DecodeError):
                decode(bytes(raw))

        def test_disallowed_pickle(self):
            evil = gzip.compress(pickle.dumps([[set()]], protocol=2))   # needs a global -> refused
            with self.assertRaises(DecodeError):
                unpack_block(evil)
            with self.assertRaises(DecodeError):
                unpack_block(gzip.compress(pickle.dumps([1], protocol=2) + b'extra'))

        def test_inflate_limit(self):
            block = gzip.compress(pickle.dumps(['x' * 5000], protocol=2))
            with self.assertRaises(DecodeError):
                unpack_block(block, max_inflated=1000)
            with self.assertRaises(DecodeError):
                unpack_block(block[:-4])

        def test_extent_checks(self):
            raw = self.sample(groups=[{}, {}, {'A': 'D1024V/ICON.PNG', 'a': 'D1024V/ICON.PNG'}, {}])
            with self.assertRaises(DecodeError):     # same name twice (case-insensitive)
                decode(raw)

        def test_reference_problems_are_reported(self):
            recs = SAMPLE_RECORDS + ['4000|1|1|1|"1/1/2"', '4002|77|"1/1/3"', '6004|42|1|1', '6003|1|3|0|3|99|1']
            p, _, _ = decode(build_prg(recs, SAMPLE_FILES))
            kinds = sorted({x['kind'] for x in p['problems']})
            self.assertEqual(kinds, ['alias_owner_missing', 'binding_without_instance', 'duplicate_object_id',
                                     'logic_source_instance_missing'])

        def test_quoted_pipes(self):
            fields, ok = split_record('5012|1|0|"a|b"|""')
            self.assertTrue(ok)
            self.assertEqual(fields, ['5012', '1', '0', '"a|b"', '""'])
            self.assertFalse(split_record('5012|"open')[1])

        def test_extract_is_contained(self):
            self.assertIsNone(safe_relative_path('../evil'))
            self.assertIsNone(safe_relative_path('C:/evil'))
            self.assertIsNone(safe_relative_path('/abs'))
            self.assertIsNone(safe_relative_path('NUL'))
            with tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, 'x')
                self.assertEqual(extract({'D1024V/ICON.PNG': b'1', 'OPT/A.TXT': b'2'}, out), 2)
                with self.assertRaises(DecodeError):
                    extract({'../E': b''}, os.path.join(tmp, 'y'))
                with self.assertRaises(DecodeError):
                    extract({}, out)          # existing directory

        def test_cli_never_overwrites(self):
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, 'prg.dat')
                with open(src, 'wb') as fh:
                    fh.write(self.sample())
                out = os.path.join(tmp, 'p.json')
                self.assertEqual(main([src, '-o', out, '--records', os.path.join(tmp, 'r.txt')]), 0)
                with open(out, encoding='utf-8') as fh:
                    self.assertEqual(json.load(fh)['schema'], SCHEMA)
                self.assertEqual(main([src, '-o', out]), 1)    # exists -> refused
                self.assertEqual(main([src, '--auto']), 0)
                auto = [d for d in os.listdir(tmp) if d.startswith('PRG-Decode-')]
                self.assertEqual(len(auto), 1)
                self.assertEqual(sorted(os.listdir(os.path.join(tmp, auto[0]))), ['files', 'projection.json', 'records.txt'])

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
