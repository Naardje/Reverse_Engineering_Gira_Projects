#!/usr/bin/env python3
"""PRG.DAT decoder v0.3.0 (experimental) - offline, read-only.

Turns a compiled Gira HomeServer program download (PRG.DAT, as retrieved by step 01) into a
versioned JSON projection: container integrity, embedded file directory, runtime records,
communication objects, aliases, logic, and the QuadClient layer (registers, functions,
connections, navigation).

Usage:
    python3 prg_decode.py --self-test
    python3 prg_decode.py prg.dat -o projection.json [--records records.txt] [--extract DIR]

Nothing is executed from the input. The pickle blocks are read with a primitive-only opcode
allowlist, XML is parsed without DTDs or entities, every offset and size is bounded, and
cumulative limits (see Limits) bound the total work across all blocks, records and files.
Standard library only; Python 3.8 or newer.

The output describes YOUR installation. Keep it local: do not publish it. --redact removes the
categories listed in SENSITIVE_RECORDS and the user data; it does not make output safe to publish.
"""
import argparse
import collections
import contextlib
import hashlib
import io
import json
import os
import pathlib
import pickle
import pickletools
import re
import shutil
import struct
import sys
import xml.etree.ElementTree as ET
import xml.parsers.expat
import zlib

TOOL = 'prg_decode'
TOOL_VERSION = '0.3.0'
SCHEMA = 'gira-prg-projection'
SCHEMA_VERSION = 1

MAX_INPUT = 96 * 1024 * 1024        # largest accepted PRG.DAT; equals the extractor's limit (step 01)
MAX_INFLATED = 64 * 1024 * 1024     # largest accepted decompressed block
MAX_PICKLE_OPS = 2000000            # per pickle block
# Cumulative limits over one decode (all blocks, records and embedded files together).
MAX_INFLATED_TOTAL = 128 * 1024 * 1024
MAX_PICKLE_OPS_TOTAL = 4000000
MAX_PICKLE_NODES_TOTAL = 10000000   # values visited while checking the unpickled structures
MAX_RECORDS = 1000000
MAX_RECORD_CHARS = 1024 * 1024      # longest single runtime record
MAX_EMBEDDED_FILES = 100000
MAX_EMBEDDED_TOTAL = 256 * 1024 * 1024   # sum of all extents, shared extents counted each time
MAX_XML_ELEMENTS = 1000000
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
GA_RANGES = (31, 7, 255)            # KNX three-level group address: main 0-31, middle 0-7, sub 0-255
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


# Records that carry credentials, addresses or user data. --redact replaces them by "CODE|<redacted>".
# Field positions inside runtime records are not all confirmed, so whole records are withheld.
# This list is not exhaustive: unknown record types and embedded files may hold more (see README).
SENSITIVE_RECORDS = {
    '4047': 'device-portal server and name',
    '4048': 'time servers',
    '8005': 'HomeServer user (name, password, PIN)',
    '8006': 'HomeServer user IP release',
    '8007': 'network settings (IP addresses, gateway, DNS)',
    '8013': 'HomeServer user flags',
    '8130': 'IP endpoint (host and port)',
    '8131': 'IP endpoint message segment (may contain credentials or tokens)',
    '8132': 'IP endpoint message segment (may contain credentials or tokens)',
    '8220': 'TK-IP gateway (IP address, user name, password)',
}

REDACTION_WARNING = ('Redaction removes only the categories listed here. The output still describes your '
                     'installation (structure, names, group addresses, logic, embedded files, unknown record '
                     'types). It is not automatically safe to publish: review it before sharing.')


class DecodeError(ValueError):
    """The input is not a PRG.DAT layout this tool understands. Nothing is guessed."""


class Limits:
    """Resource limits for one decode. Per-item limits plus cumulative budgets over the whole input."""

    def __init__(self, input_bytes=MAX_INPUT, inflated_block=MAX_INFLATED, inflated_total=MAX_INFLATED_TOTAL,
                 pickle_ops_block=MAX_PICKLE_OPS, pickle_ops_total=MAX_PICKLE_OPS_TOTAL,
                 pickle_nodes_total=MAX_PICKLE_NODES_TOTAL, records=MAX_RECORDS, record_chars=MAX_RECORD_CHARS,
                 embedded_files=MAX_EMBEDDED_FILES, embedded_total=MAX_EMBEDDED_TOTAL, xml_elements=MAX_XML_ELEMENTS):
        self.input_bytes = input_bytes
        self.inflated_block = inflated_block
        self.pickle_ops_block = pickle_ops_block
        self.records = records
        self.record_chars = record_chars
        self.xml_elements = xml_elements
        self.remaining = {'inflated bytes': inflated_total, 'pickle operations': pickle_ops_total,
                          'pickle values': pickle_nodes_total, 'embedded files': embedded_files,
                          'embedded bytes': embedded_total}

    def charge(self, budget, amount):
        self.remaining[budget] -= amount
        require(self.remaining[budget] >= 0, 'cumulative limit exceeded: too many %s' % budget)


def require(ok, message):
    if not ok:
        raise DecodeError(message)


def valid_group_address(text):
    """True for a three-level KNX group address whose parts lie in their numeric ranges."""
    return bool(GA_RE.match(text)) and all(int(x) <= top for x, top in zip(text.split('/'), GA_RANGES))


def read_input(path, limit=MAX_INPUT):
    """Read a file, refusing it before (by its size) or while (by the bytes read) it exceeds the limit."""
    with open(path, 'rb') as fh:
        try:
            size = os.fstat(fh.fileno()).st_size
        except OSError:
            size = 0
        require(size <= limit, '%s is larger than %d bytes' % (path, limit))
        data = fh.read(limit + 1)      # also bounds pipes and files that grow while being read
    require(len(data) <= limit, '%s is larger than %d bytes' % (path, limit))
    return data


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- container

class _PrimitiveUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        raise DecodeError('pickle tried to load a class; refused')

    def persistent_load(self, pid):
        raise DecodeError('pickle tried a persistent lookup; refused')


def _check_primitive(value, depth=0, limits=None):
    """Only primitive values, bounded nesting, and a bounded number of visited values.

    The memo opcodes let a tiny pickle reference one list many times, so the visit count (not the
    pickle size) bounds this walk and everything after it.
    """
    limits = limits or Limits()
    stack = [(value, depth)]
    while stack:
        value, depth = stack.pop()
        require(depth < 64, 'pickle nesting too deep')
        limits.charge('pickle values', 1)
        if isinstance(value, (str, bytes, int, float, bool)) or value is None:
            continue
        if isinstance(value, (list, tuple)):
            stack.extend((item, depth + 1) for item in value)
        elif isinstance(value, dict):
            for k, v in value.items():
                stack.append((k, depth + 1))
                stack.append((v, depth + 1))
        else:
            raise DecodeError('pickle produced a non-primitive value')


def unpack_block(data, max_inflated=MAX_INFLATED, limits=None):
    """gzip-compressed pickle of primitive values -> Python value."""
    limits = limits or Limits(inflated_block=max_inflated)
    max_inflated = min(max_inflated, limits.inflated_block)
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        raw = inflater.decompress(data, max_inflated + 1)
    except zlib.error as exc:
        raise DecodeError('block is not valid gzip: %s' % exc)
    require(len(raw) <= max_inflated and not inflater.unconsumed_tail, 'block inflates beyond the size limit')
    require(inflater.eof and not inflater.unused_data, 'gzip block truncated or followed by extra bytes')
    limits.charge('inflated bytes', len(raw))
    try:
        count, last = 0, None
        for op, _arg, pos in pickletools.genops(raw):
            require(op.name in SAFE_PICKLE_OPS, 'pickle opcode %s is not allowed' % op.name)
            count += 1
            last = pos
            require(count <= limits.pickle_ops_block, 'pickle has too many operations')
        limits.charge('pickle operations', count)
    except DecodeError:
        raise
    except Exception as exc:
        raise DecodeError('pickle stream is malformed: %s' % exc)
    require(last is not None and last == len(raw) - 1, 'bytes after the pickle STOP opcode')
    try:
        value = _PrimitiveUnpickler(io.BytesIO(raw), encoding='latin1').load()
    except DecodeError:
        raise
    except Exception as exc:
        raise DecodeError('pickle could not be read: %s' % exc)
    _check_primitive(value, limits=limits)
    return value


def read_container(raw, max_inflated=MAX_INFLATED, limits=None):
    """Validate the PRG.DAT container and return (container_report, files, records)."""
    limits = limits or Limits(inflated_block=max_inflated)
    require(HEADER_SIZE <= len(raw) <= limits.input_bytes, 'unexpected file size %d' % len(raw))
    digest_ok = hashlib.md5(raw[16:]).digest() == raw[:16]
    # Not fatal: other firmware versions may use the first bytes differently. Damage is still caught by
    # the gzip checks and by the per-extent MD5 below; the mismatch is reported as a problem.
    index_at, records_at, end = struct.unpack_from('<III', raw, 17)
    require(HEADER_SIZE <= index_at < records_at < end == len(raw),
            'header offsets do not describe this file (index %d, records %d, end %d, size %d)'
            % (index_at, records_at, end, len(raw)))

    index = unpack_block(raw[index_at:records_at], max_inflated, limits)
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
            limits.charge('embedded files', 1)
            offset, length, tag = extent
            require(type(offset) is int and type(length) is int and isinstance(tag, str),
                    'invalid extent types for %r' % path)
            require(HEADER_SIZE <= offset and 0 <= length and offset + length <= index_at,
                    'extent of %r lies outside the data area' % path)
            limits.charge('embedded bytes', length)     # shared extents are hashed and extracted each time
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

    block = unpack_block(raw[records_at:end], max_inflated, limits)
    require(isinstance(block, list) and len(block) == 1 and isinstance(block[0], list)
            and all(isinstance(r, str) for r in block[0]), 'unsupported record block layout')
    records = block[0]
    check_records(records, limits)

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

def check_records(records, limits=None):
    """Bound the number and the length of runtime records before they are split into fields."""
    limits = limits or Limits()
    require(len(records) <= limits.records, 'too many runtime records (%d)' % len(records))
    for line in records:
        require(len(line) <= limits.record_chars, 'runtime record longer than %d characters' % limits.record_chars)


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
            if ga and not valid_group_address(ga):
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
            if not valid_group_address(target):
                problems.append({'kind': 'unexpected_group_address', 'alias_owner': owner, 'value': target})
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
        elif code == '6005' and len(f) >= 6:
            # field 3 target class (1 object, 5 archive or camera), field 4 kind, field 5 target, field 6 value
            # (absent for valueless kinds and most archive and camera commands); see 03-reconstruction/project_model.py
            cmd = {'output': as_int(f[2]), 'target_class': as_int(f[3]), 'kind': as_int(f[4]), 'fields': f[2:]}
            if f[3].strip() == '1':
                cmd['object_id'] = as_int(f[5])
                if f[4].strip() == '2' and len(f) >= 7:
                    cmd['value_object_id'] = as_int(f[6])
            else:
                cmd['target_id'] = as_int(f[5])
            if len(f) >= 7:
                cmd['value'] = unquote(f[6])
            inst['commands'].append(cmd)
        else:
            problems.append({'kind': 'malformed_binding', 'record': code, 'line': line_no})
    for inst in instances.values():
        if inst['module_id'] not in modules:
            problems.append({'kind': 'instance_module_missing', 'instance': inst['id'], 'module_id': inst['module_id']})
        refs = [x.get(k) for x in inst['inputs'] + inst['outputs'] + inst['commands'] for k in ('object_id', 'value_object_id')
                if x.get(k) is not None]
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


def scan_xml(data, max_elements=MAX_XML_ELEMENTS, name='client_project.xml'):
    """Refuse DTDs, entity declarations and oversized documents in any encoding expat accepts.

    The parser itself reports a DOCTYPE or an entity declaration after decoding, so the check does not
    depend on how the document is encoded (a byte search misses, for example, UTF-16).
    """
    parser = xml.parsers.expat.ParserCreate()
    count = [0]

    def refuse(*_args):
        raise DecodeError('%s: XML with DTD or entities refused' % name)

    def element(*_args):
        count[0] += 1
        require(count[0] <= max_elements, '%s has more than %d elements' % (name, max_elements))
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.UnparsedEntityDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    parser.StartElementHandler = element
    try:
        parser.Parse(data, True)
    except DecodeError:
        raise
    except (xml.parsers.expat.ExpatError, LookupError, ValueError) as exc:   # LookupError: unknown encoding
        raise DecodeError('%s is not well-formed: %s' % (name, exc))


def parse_xml(data, max_elements=MAX_XML_ELEMENTS):
    upper = data.upper()
    require(b'<!DOCTYPE' not in upper and b'<!ENTITY' not in upper, 'XML with DTD or entities refused')
    scan_xml(data, max_elements)           # encoding-independent check before any tree is built
    try:
        return ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError) as exc:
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


def record_code(line):
    """Record type of a runtime line ('' when the line has no numeric code)."""
    code = line.split('|', 1)[0].strip()
    return code if code.isdigit() else ''


def redact_record(line):
    """One runtime line -> the line itself, or a placeholder when it may hold sensitive data."""
    code = record_code(line)
    if not code:
        return '<redacted unparsed line>'      # cannot tell what it holds: fail closed
    if code in SENSITIVE_RECORDS:
        return '%s|<redacted>' % code
    return line


def redact(projection, records, files):
    """Copy without user data and the record types in SENSITIVE_RECORDS, for sharing in a bug report.

    This is a reduction, not an anonymisation: names, group addresses, logic, embedded files and
    unknown record types remain. Review the result before sharing; it is not automatically safe to publish.
    """
    projection = json.loads(json.dumps(projection))
    withheld_files = {QUAD_FILES['users']}
    quad = projection.get('quadclient') or {}
    for u in quad.get('users', []):
        u['password'] = None
        u['name'] = None
    if quad.get('users_file'):
        quad['users_file']['sha256'] = None        # a hash of a short file could be brute-forced
    for entry in (projection.get('container') or {}).get('entries', []):
        if entry.get('path', '').upper() in withheld_files:
            entry['sha256'] = None                 # same file, same reason
            entry['withheld'] = True
    projection['homeserver_users'] = [{'id': u['id'], 'records': sorted(k for k in u if k != 'id')}
                                      for u in projection['homeserver_users']]
    redacted_records = [redact_record(r) for r in records]
    counts = collections.Counter(record_code(r) or '?' for r, x in zip(records, redacted_records) if r != x)
    projection['redacted'] = 'user data and sensitive record types removed; not automatically safe to publish'
    projection['redaction'] = {
        'removed': ['QuadClient user names and passwords', 'QuadClient users file and its hashes',
                    'HomeServer user fields'] + ['records %s: %s' % kv for kv in sorted(SENSITIVE_RECORDS.items())]
                   + ['runtime lines without a numeric record code'],
        'records_redacted': dict(sorted(counts.items())),
        'warning': REDACTION_WARNING,
    }
    files = collections.OrderedDict((k, v) for k, v in files.items() if k not in withheld_files)
    return projection, redacted_records, files


def diagnostics(records, files):
    """Every structural diagnostic the decoder can give for these records and files.

    Returns (decoded records, QuadClient view or None, problems). Unlike decode(), unparsed lines and an
    unreadable QuadClient project are reported as problems instead of separately or as an error.
    """
    problems = []
    rec = decode_records(records, problems)
    for u in rec['unparsed_lines']:
        problems.append({'kind': 'unparsed_record_line', 'line': u['line'], 'reason': u['reason']})
    try:
        quad = decode_quadclient(files, rec['objects'], problems)
    except DecodeError as exc:
        problems.append({'kind': 'quadclient_unreadable', 'error': str(exc)})
        quad = None
    return rec, quad, problems


# --------------------------------------------------------------------------- projection

def decode(raw, max_inflated=MAX_INFLATED, limits=None):
    container, files, records = read_container(raw, max_inflated, limits)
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


WINDOWS_RESERVED = frozenset(['CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$']
                             + ['%s%s' % (d, n) for d in ('COM', 'LPT') for n in '0123456789\u00b9\u00b2\u00b3'])
WINDOWS_FORBIDDEN = set('<>:"|?*')


def safe_relative_path(name):
    """Embedded name -> safe relative path, or None when it could escape the target directory or is not a
    valid file name on Windows (reserved device names in any component and with any extension, forbidden
    characters, trailing dots or spaces, components longer than 255 characters)."""
    parts = name.replace('\\', '/').split('/')
    if not parts or any(p in ('', '.', '..') for p in parts):
        return None
    for p in parts:
        if p != p.strip() or p.endswith('.') or len(p) > 255:
            return None
        if any(ord(ch) < 32 or ch in WINDOWS_FORBIDDEN for ch in p):
            return None
        if p.split('.')[0].rstrip(' ').upper() in WINDOWS_RESERVED:
            return None
    return pathlib.Path(*parts)


def check_extractable(files):
    """Refuse the whole extraction up front when any embedded name is unsafe (nothing is written)."""
    for name in files:
        require(safe_relative_path(name) is not None, 'refusing unsafe embedded file name %r' % name)


def long_path(path, nt=None):
    """On Windows, an absolute path in extended-length form (\\\\?\\C:\\..., \\\\?\\UNC\\server\\share\\...), so that a
    deep folder plus the embedded paths of a PRG.DAT may exceed the 260 characters of MAX_PATH (WinError 206).
    Unchanged elsewhere, and when already in that form."""
    nt = os.name == 'nt' if nt is None else nt
    text = str(path)
    if not nt or text.startswith('\\\\?\\'):
        return text
    text = os.path.abspath(text) if os.name == 'nt' else text
    if text.startswith('\\\\'):
        return '\\\\?\\UNC\\' + text[2:]
    return '\\\\?\\' + text


def _staging_name(path):
    path = pathlib.Path(path)
    return path.with_name('.%s.%s.partial' % (path.name, os.urandom(4).hex()))


def extract(files, target):
    """Write every embedded file into a new directory. The files are written into a hidden staging
    directory next to it, which is renamed only when complete: an interrupted run leaves no partial
    target directory."""
    target = pathlib.Path(target)
    require(not target.exists(), 'extraction directory %s already exists; choose a new one' % target)
    check_extractable(files)
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = _staging_name(target)
    staging.mkdir()
    try:
        root = staging.resolve()
        written = 0
        for name, data in files.items():
            rel = safe_relative_path(name)
            dest = root / rel                 # safe_relative_path refuses '..', so dest stays below root
            require(root in dest.parents, 'refusing path outside the extraction directory: %r' % name)
            os.makedirs(long_path(dest.parent), exist_ok=True)
            with open(long_path(dest), 'xb') as fh:
                fh.write(data)
            written += 1
        require(not target.exists(), 'extraction directory %s appeared while writing' % target)
        os.rename(long_path(staging.resolve()), long_path(target.resolve()))
    except BaseException:
        shutil.rmtree(long_path(staging.resolve()), ignore_errors=True)
        raise
    return written


def write_new(path, data):
    """Create a new file with this content, atomically and without ever overwriting.

    The content goes to a hidden temporary file first. It is then hard-linked to the final name, which
    fails if that name exists. On file systems without hard links the name is reserved with an exclusive
    create and then replaced by the complete file. Readers never see a partially written file.
    """
    path = pathlib.Path(path)
    if isinstance(data, str):
        data = data.encode('utf-8')
    if path.exists():
        raise FileExistsError(17, 'File exists', str(path))
    tmp = _staging_name(path)
    try:
        with open(tmp, 'xb') as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.link(str(tmp), str(path))
        except FileExistsError:
            raise
        except (OSError, NotImplementedError, AttributeError):
            with open(path, 'xb'):
                pass
            os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            tmp.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Offline, read-only PRG.DAT decoder (experimental).')
    parser.add_argument('prg', nargs='?', help='PRG.DAT retrieved from your own HomeServer')
    parser.add_argument('-o', '--output', help='write the JSON projection to this new file')
    parser.add_argument('--records', help='write the runtime records, one per line, to this new file')
    parser.add_argument('--extract', metavar='DIR', help='write every embedded file into this new directory')
    parser.add_argument('--redact', action='store_true',
                        help='leave out user data, credentials and network records; the rest still describes '
                             'your installation, so review output before sharing it')
    parser.add_argument('--auto', action='store_true',
                        help='write projection.json, records.txt and files/ into a new PRG-Decode-<time> folder next to the input')
    parser.add_argument('--auto-in', metavar='DIR',
                        help='like --auto, but make the PRG-Decode-<time> folder in DIR (an existing folder)')
    parser.add_argument('--self-test', action='store_true', help='run the offline tests and exit')
    args = parser.parse_args(argv)
    if args.self_test:
        return run_self_test()
    if not args.prg:
        parser.error('a PRG.DAT path is required (or --self-test)')
    src = pathlib.Path(args.prg)
    folder = staging = None
    if args.auto_in:
        args.auto = True
    if args.auto:
        if args.output or args.records or args.extract:
            parser.error('--auto cannot be combined with -o, --records or --extract')
        import time
        parent = pathlib.Path(args.auto_in).resolve() if args.auto_in else src.resolve().parent
        if not parent.is_dir():
            parser.error('--auto-in: %s is not an existing folder' % parent)
        folder = parent / time.strftime('PRG-Decode-%Y%m%d-%H%M%S')
        staging = _staging_name(folder)       # renamed to the final folder only when complete
        args.output, args.records, args.extract = (str(staging / 'projection.json'), str(staging / 'records.txt'),
                                                   str(staging / 'files'))
    for out in (args.output, args.records, args.extract):
        if out and pathlib.Path(out).resolve() == src.resolve():
            parser.error('refusing to overwrite the input file')
    try:
        raw = read_input(src, MAX_INPUT)
        projection, records, files = decode(raw)
        if args.redact:
            projection, records, files = redact(projection, records, files)
            print('NOTE: ' + REDACTION_WARNING, file=sys.stderr)
        if args.extract:
            check_extractable(files)          # before anything is written
        if folder is not None:
            require(not folder.exists(), 'output folder %s already exists' % folder)
            staging.mkdir()
        try:
            if args.output:
                write_new(args.output, json.dumps(projection, ensure_ascii=False, indent=1) + '\n')
            if args.records:
                write_new(args.records, ''.join(r + '\n' for r in records))
            if args.extract:
                extract(files, args.extract)
            if folder is not None:
                require(not folder.exists(), 'output folder %s appeared while writing' % folder)
                os.rename(long_path(staging), long_path(folder))
        except BaseException:
            if staging is not None:
                shutil.rmtree(long_path(staging), ignore_errors=True)
            raise
    except (DecodeError, OSError) as exc:
        print('ERROR: %s' % exc, file=sys.stderr)
        return 1
    print(json.dumps(projection['summary'], indent=2))
    if projection['problems']:
        print('%d problem(s) reported; see "problems" in the projection.' % len(projection['problems']))
    if args.auto:
        print('Written to %s' % folder)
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
    '6005|1|1|1|1|2|0', '6005|1|1|1|4|2', '6005|1|1|5|1|7', '6005|1|1|5|3|1',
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
            # valueless commands and archive or camera commands (6 fields) are not malformed; an archive number is
            # not an object reference
            self.assertEqual([(c['target_class'], c['kind'], c.get('object_id'), c.get('target_id'))
                              for c in inst['commands']], [(1, 1, 2, None), (1, 4, 2, None), (5, 1, None, 7), (5, 3, None, 1)])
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

        def test_redaction_covers_credentials_and_network_records(self):
            # Regression: --redact left the TK-IP gateway (8220) credentials, network addresses, IP endpoints
            # and the users-file hash in container.entries in the shared output.
            secrets = {'8220': '8220|0|0|1|0|0|"192.168.77.5"|5000|5001|"tkuser"|"tk-secret"',
                       '8007': '8007|3|"192.168.77.2"|"255.255.255.0"|"192.168.77.1"|"192.168.77.53"',
                       '4047': '4047|"portal.example.invalid"|"my-home-name"',
                       '4048': '4048|1|"03:00"|24|"ntp.internal.invalid"|""',
                       '8130': '8130|1|"cam.internal.invalid"|8080',
                       '8131': '8131|1|1|"GET /api?token=tok-secret"',
                       '8132': '8132|1|1|"Authorization: Basic c2VjcmV0"'}
            recs = SAMPLE_RECORDS + list(secrets.values()) + ['"broken line with "pw-unparsed"']
            p, records, files = decode(build_prg(recs, SAMPLE_FILES))
            users_hash = [e['sha256'] for e in p['container']['entries'] if e['path'] == QUAD_FILES['users']][0]
            r, rr, rf = redact(p, records, files)
            dump = json.dumps(r) + '\n'.join(rr) + repr(list(rf))
            for secret in ('192.168.77', 'tkuser', 'tk-secret', 'portal.example', 'my-home-name', 'ntp.internal',
                           'cam.internal', 'tok-secret', 'c2VjcmV0', 'pw-unparsed', users_hash):
                self.assertNotIn(secret, dump)
            for code in secrets:
                self.assertIn('%s|<redacted>' % code, rr)
            self.assertIn('<redacted unparsed line>', rr)
            self.assertEqual(len(rr), len(records))                          # line numbers stay valid
            self.assertEqual(r['redaction']['records_redacted']['8220'], 1)
            self.assertIn('not automatically safe', r['redaction']['warning'])
            entry = [e for e in r['container']['entries'] if e['path'] == QUAD_FILES['users']][0]
            self.assertTrue(entry['withheld'])
            self.assertIn('8999|unknown|record', rr)                        # unknown records are kept

        def test_cli_redact_warns_and_writes_no_credentials(self):
            recs = SAMPLE_RECORDS + ['8220|0|0|1|0|0|"10.9.9.9"|1|2|"u"|"cli-secret"']
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, 'prg.dat')
                with open(src, 'wb') as fh:
                    fh.write(build_prg(recs, SAMPLE_FILES))
                out, rec = os.path.join(tmp, 'p.json'), os.path.join(tmp, 'r.txt')
                err = io.StringIO()
                stdout = io.StringIO()
                old = sys.stderr, sys.stdout
                sys.stderr, sys.stdout = err, stdout
                try:
                    self.assertEqual(main([src, '-o', out, '--records', rec, '--redact']), 0)
                finally:
                    sys.stderr, sys.stdout = old
                self.assertIn('not automatically safe', err.getvalue())
                for path in (out, rec):
                    with open(path, encoding='utf-8') as fh:
                        self.assertNotIn('cli-secret', fh.read())

        def test_cumulative_inflate_limit(self):
            raw = self.sample()
            # Each block fits the per-block limit, but not both together.
            index_size = len(zlib.decompress(raw[struct.unpack_from('<I', raw, 17)[0]:
                                                 struct.unpack_from('<I', raw, 21)[0]], 16 + zlib.MAX_WBITS))
            with self.assertRaisesRegex(DecodeError, 'cumulative limit'):
                decode(raw, limits=Limits(inflated_total=index_size + 10))

        def test_shared_reference_amplification_is_bounded(self):
            # Regression: a 124-byte pickle referencing one list 2**24 times took seconds to check, and
            # a few more levels made the check run practically forever.
            x = ['a']
            for _ in range(60):
                x = [x, x]
            block = gzip.compress(pickle.dumps(x, protocol=2))
            self.assertLess(len(block), 400)
            with self.assertRaisesRegex(DecodeError, 'cumulative limit'):
                unpack_block(block, limits=Limits(pickle_nodes_total=100000))
            with self.assertRaisesRegex(DecodeError, 'cumulative limit'):
                unpack_block(block)                                           # default limits

        def test_cumulative_pickle_ops_limit(self):
            with self.assertRaisesRegex(DecodeError, 'pickle operations'):
                decode(self.sample(), limits=Limits(pickle_ops_total=50))

        def test_record_count_and_length_limits(self):
            with self.assertRaisesRegex(DecodeError, 'too many runtime records'):
                decode(self.sample(), limits=Limits(records=len(SAMPLE_RECORDS) - 1))
            with self.assertRaisesRegex(DecodeError, 'longer than'):
                decode(self.sample(), limits=Limits(record_chars=20))

        def test_shared_extent_amplification_is_bounded(self):
            name = 'D1024V/ICON.PNG'
            groups = [{'A%d' % i: name for i in range(50)}]
            raw = build_prg(SAMPLE_RECORDS, {name: SAMPLE_FILES[name]}, groups=groups)
            p, _, _ = decode(raw)
            self.assertEqual(p['container']['shared_extents'], 1)
            with self.assertRaisesRegex(DecodeError, 'embedded bytes'):
                decode(raw, limits=Limits(embedded_total=len(SAMPLE_FILES[name]) * 10))
            with self.assertRaisesRegex(DecodeError, 'embedded files'):
                decode(raw, limits=Limits(embedded_files=10))

        def test_xml_element_limit(self):
            self.assertEqual(parse_xml(SAMPLE_PROJECT).tag, 'project')
            with self.assertRaisesRegex(DecodeError, 'more than 5 elements'):
                parse_xml(SAMPLE_PROJECT, max_elements=5)
            with self.assertRaises(DecodeError):
                parse_xml(b'')
            with self.assertRaises(DecodeError):
                parse_xml(b'<a><b></a>')

        def test_diagnostics_reports_everything(self):
            files = dict(SAMPLE_FILES)
            files[QUAD_FILES['project']] = b'<project><unclosed></project>'
            _, quad, problems = diagnostics(SAMPLE_RECORDS + ['4000|1|1|1|"1/1/2"', 'junk line'], files)
            self.assertIsNone(quad)
            self.assertEqual(sorted(x['kind'] for x in problems),
                             ['duplicate_object_id', 'quadclient_unreadable', 'unparsed_record_line'])

        # ---- regressions for the v0.3.0 corrective pass

        def test_xml_dtd_refused_in_any_encoding(self):
            # v0.2.0 searched the raw bytes for <!DOCTYPE; a UTF-16 document passed and its entity was expanded.
            doc = '<?xml version="1.0" encoding="%s"?><!DOCTYPE p [<!ENTITY e "X">]><project a="&e;"/>'
            for enc in ('utf-16', 'utf-16-le', 'utf-16-be', 'utf-8-sig', 'iso-8859-1'):
                data = (doc % enc.replace('-sig', '').replace('-le', '').replace('-be', '')).encode(enc)
                if enc in ('utf-16-le', 'utf-16-be'):
                    data = data if data.startswith(('\ufeff').encode(enc)) else ('\ufeff').encode(enc) + data
                with self.assertRaisesRegex(DecodeError, 'DTD or entities', msg=enc):
                    parse_xml(data)
            ok = SAMPLE_PROJECT.decode('utf-8').replace('encoding="utf-8"', 'encoding="utf-16"').encode('utf-16')
            self.assertEqual(parse_xml(ok).find('tags')[0].get('id'), '5001')
            files = dict(SAMPLE_FILES)
            files[QUAD_FILES['project']] = (doc % 'utf-16').encode('utf-16')
            with self.assertRaises(DecodeError):
                decode(build_prg(SAMPLE_RECORDS, files))

        def test_input_size_is_checked_before_and_while_reading(self):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, 'prg.dat')
                with open(path, 'wb') as fh:
                    fh.write(b'x' * 101)
                self.assertEqual(len(read_input(path, 101)), 101)
                with self.assertRaisesRegex(DecodeError, 'larger than 100 bytes'):
                    read_input(path, 100)
                with open(path, 'wb') as fh:
                    fh.write(self.sample())
                old = globals()['MAX_INPUT']
                globals()['MAX_INPUT'] = 100
                try:
                    err = io.StringIO()
                    stderr, sys.stderr = sys.stderr, err
                    try:
                        self.assertEqual(main([path]), 1)
                    finally:
                        sys.stderr = stderr
                finally:
                    globals()['MAX_INPUT'] = old
                self.assertIn('larger than 100 bytes', err.getvalue())

        def test_input_limit_matches_extractor(self):
            # v0.2.0 refused PRG.DAT files of 64-96 MiB that the extractor (step 01) accepts.
            here = os.path.dirname(os.path.abspath(__file__))
            extractor = os.path.join(here, '..', '01-extraction', 'hs_transfer_readonly.py')
            if not os.path.isfile(extractor):
                self.skipTest('extractor not next to this file')
            with open(extractor, encoding='utf-8') as fh:
                m = re.search(r'^MAX_PROGRAM = (\d+) \* 1024 \* 1024', fh.read(), re.M)
            self.assertEqual(int(m.group(1)) * 1024 * 1024, MAX_INPUT)

        def test_group_address_ranges(self):
            for ga in ('0/0/0', '31/7/255', '1/2/3'):
                self.assertTrue(valid_group_address(ga), ga)
            for ga in ('32/0/0', '0/8/0', '0/0/256', '99/99/999', '1/2', 'a/b/c'):
                self.assertFalse(valid_group_address(ga), ga)
            recs = ['4000|1|1|1|"32/1/1"|0', '4000|2|1|1|"1/1/1"|0', '4002|2|"1/8/1"', '4002|2|"x"']
            p, _, _ = decode(build_prg(recs, {}))
            self.assertEqual(sorted((x['kind'], x.get('value')) for x in p['problems']),
                             [('malformed_alias', None), ('unexpected_group_address', '1/8/1'),
                              ('unexpected_group_address', '32/1/1')])
            self.assertEqual(p['objects'][0]['group_address'], '32/1/1')     # kept as written, reported
            self.assertEqual([a['group_address'] for a in p['aliases']], ['1/8/1'])

        def test_windows_reserved_names_refused_for_extraction(self):
            for name in ('D1024V/NUL.PNG', 'OPT/con.txt', 'OPT/COM1.X', 'OPT/LPT9', 'CONIN$', 'OPT/A.',
                         'OPT/A ', 'OPT/a<b', 'OPT/a?b', 'OPT/a*b', 'OPT/a"b', 'OPT/a|b', 'AUX/X',
                         'OPT/COM\u00b9', 'OPT/' + 'x' * 256):
                self.assertIsNone(safe_relative_path(name), name)
            for name in ('OPT/CONSOLE.TXT', 'OPT/NULL', 'OPT/COM10', 'D1024V/ICON.PNG', 'OPT/A.B.C'):
                self.assertIsNotNone(safe_relative_path(name), name)

        def test_no_partial_output_on_failure(self):
            # v0.2.0 wrote projection.json and records.txt, then failed on an unsafe embedded name.
            files = dict(SAMPLE_FILES)
            files['OPT/NUL.TXT'] = b'x'
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, 'prg.dat')
                with open(src, 'wb') as fh:
                    fh.write(build_prg(SAMPLE_RECORDS, files))
                err = io.StringIO()
                stderr, sys.stderr = sys.stderr, err
                try:
                    self.assertEqual(main([src, '-o', os.path.join(tmp, 'p.json'), '--records',
                                           os.path.join(tmp, 'r.txt'), '--extract', os.path.join(tmp, 'x')]), 1)
                    self.assertEqual(main([src, '--auto']), 1)
                finally:
                    sys.stderr = stderr
                self.assertIn('unsafe embedded file name', err.getvalue())
                self.assertEqual(os.listdir(tmp), ['prg.dat'])             # nothing written, no temp left

        def test_long_paths(self):
            # WinError 206: a deep download folder plus the staging folders and the embedded paths exceeded the
            # 260 characters of MAX_PATH on Windows. Extended-length paths lift the limit.
            self.assertEqual(long_path('C:\\a\\b', nt=True), '\\\\?\\C:\\a\\b')
            self.assertEqual(long_path('\\\\srv\\share\\a', nt=True), '\\\\?\\UNC\\srv\\share\\a')
            self.assertEqual(long_path('\\\\?\\C:\\a', nt=True), '\\\\?\\C:\\a')
            self.assertEqual(long_path('/tmp/a', nt=False), '/tmp/a')
            files = dict(SAMPLE_FILES)
            deep = 'OPT/HSRV-GIRA_EN/' + '/'.join(['D' * 60] * 4) + '/script.js'
            files[deep] = b'x'
            with tempfile.TemporaryDirectory() as tmp:
                folder = os.path.join(tmp, *(['Reverse_Engineering_Gira_Projects-main'] * 2), 'HS-Recovery-1', 'prg')
                os.makedirs(long_path(folder))
                src = os.path.join(folder, 'prg.dat')
                with open(long_path(src), 'wb') as fh:
                    fh.write(build_prg(SAMPLE_RECORDS, files))
                out = io.StringIO()
                stdout, sys.stdout = sys.stdout, out
                try:
                    self.assertEqual(main([src, '--auto']), 0)
                finally:
                    sys.stdout = stdout
                made = [n for n in os.listdir(long_path(folder)) if n.startswith('PRG-Decode-')]
                self.assertEqual(len(made), 1)
                target = os.path.join(folder, made[0], 'files', *deep.upper().split('/'))
                self.assertGreater(len(target), 300)
                with open(long_path(target), 'rb') as fh:
                    self.assertEqual(fh.read(), b'x')
                shutil.rmtree(long_path(tmp), ignore_errors=True)

        def test_write_new_is_atomic_and_never_overwrites(self):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, 'out.json')
                write_new(path, 'first\n')
                with self.assertRaises(FileExistsError):
                    write_new(path, 'second\n')
                with open(path, 'rb') as fh:
                    self.assertEqual(fh.read(), b'first\n')
                write_new(os.path.join(tmp, 'b.bin'), b'\x00\x01')
                self.assertEqual(sorted(os.listdir(tmp)), ['b.bin', 'out.json'])
                target = os.path.join(tmp, 'files')
                self.assertEqual(extract({'OPT/A.TXT': b'1'}, target), 1)
                with self.assertRaises(DecodeError):
                    extract({'OPT/B.TXT': b'2'}, target)
                with self.assertRaises(DecodeError):
                    extract({'OPT/OK.TXT': b'1', 'OPT/PRN.TXT': b'2'}, os.path.join(tmp, 'y'))
                self.assertEqual(sorted(os.listdir(tmp)), ['b.bin', 'files', 'out.json'])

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
                out = os.path.join(tmp, 'chosen')
                os.mkdir(out)
                with contextlib.redirect_stdout(io.StringIO()) as said:
                    self.assertEqual(main([src, '--auto-in', out]), 0)
                made = os.listdir(out)
                self.assertEqual(len(made), 1)
                self.assertIn('Written to %s' % os.path.join(os.path.realpath(out), made[0]), said.getvalue())
                self.assertTrue(os.path.isfile(os.path.join(out, made[0], 'projection.json')))

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
