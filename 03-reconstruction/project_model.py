#!/usr/bin/env python3
"""Version-independent model of a compiled HomeServer project: what the project contains, not how one Expert
version encodes it.

    runtime records --(reader of a mapping profile)--> model --(writer of a mapping profile)--> HS3 source

The reader below is the one for Expert 4.4 runtimes. It names what is known (objects, aliases, status slots,
lists, logic, archives, IP requests, users) and keeps what is not understood:
  * values whose meaning is not known are kept under 'unmapped' with their runtime position;
  * records whose form differs from every observed one are not modelled but listed in 'diagnostics';
  * record families the model does not cover yet (settings, design, visualisation, ...) stay in 'records' as
    they are, so nothing is lost; the generator handles those families directly from the records.

Datatype names are descriptive names chosen from the value ranges Expert compiles (not Gira's names).

  python3 project_model.py DECODED|PRG.DAT|HST [-o model.json]     write the model (it holds project data: keep it private)
  python3 project_model.py --self-test
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / '02-decoding'))
import prg_decode  # noqa: E402

SCHEMA = 'gira-project-model'
SCHEMA_VERSION = 1
GENERATED_MIN = 1000000000            # runtime IDs of objects and logic that QuadConfig generates on compile

# Expert 4.4 runtime datatype code -> model datatype (descriptive, from the compiled value ranges).
DATATYPES_44 = {1: 'bit', 2: 'percent8', 4: 'float16', 10: 'uint8', 14: 'uint31', 16: 'dim4', 22: 'text14',
                # Compiled by controlled experiments (experiments.py datatypes): the source code of each is known,
                # its meaning and value ranges are not, so the name says only which runtime code it is.
                3: 'unnamed_3', 5: 'unnamed_5', 9: 'unnamed_9', 11: 'unnamed_11', 12: 'unnamed_12', 13: 'unnamed_13',
                15: 'unnamed_15'}
# Expert 4.4 runtime command kind (6005 field 4) -> model action.
COMMANDS_44 = {'1': 'set_value', '2': 'copy_object', '4': 'valueless_4', '5': 'valueless_5'}
# 6005 target class 5: commands on archives and cameras (field 4 kind; vendor sample, experiments.py
# logic_archive_commands): 1 data archive, 2 message of a message archive, 3 camera image.
ARCHIVE_COMMANDS_44 = {'1': 'data_archive', '2': 'message_archive', '3': 'camera_archive'}

MODELLED_44 = ('4000', '4002', '4005', '4010', '4011', '4100', '4101', '4110', '4111', '4121', '4122',
               '6001', '6003', '6004', '6005', '8005', '8115', '8116', '8117', '8130', '8131', '8132',
               '1040', '8024', '8090', '8091', '8092', '8093', '8094',
               '8140', '8141', '8150', '8151')


def fields(line):
    f, ok = prg_decode.split_record(line)
    if not ok:
        raise ValueError('unbalanced quotes in record %r' % line[:60])
    return f


def unq(v):
    return prg_decode.unquote(v)


def command(f):
    """A runtime command (6005 block|output|class|kind|object|value, 8117 list|position|... alike) -> model dict."""
    c = {'raw': f}
    if len(f) >= 6 and f[3] == '1' and f[4] in COMMANDS_44:
        c.update({'action': COMMANDS_44[f[4]], 'object': f[5]})
        if c['action'] == 'set_value' and len(f) >= 7:
            if f[6].startswith('"'):           # a quoted value: text sent to a text object
                c['action'] = 'set_text'
            c['value'] = unq(f[6])
        elif c['action'] == 'copy_object' and len(f) >= 7:
            c['value_object'] = f[6]
    elif len(f) >= 6 and f[3] == '5' and f[4] in ARCHIVE_COMMANDS_44:
        c['action'] = ARCHIVE_COMMANDS_44[f[4]]
        if c['action'] == 'camera_archive':
            c['camera'] = f[5]
        else:
            c['archive'] = f[5]
        if c['action'] == 'message_archive':
            c['message'] = f[6] if len(f) >= 7 else None
    elif len(f) >= 6 and f[3] == '2' and f[4] == '1':
        # class 2 kind 1: run a list (sequence); the list's runtime number (Gira demo project, experiments.py
        # ip_telegram list_command)
        c.update({'action': 'run_list', 'list': f[5]})
    elif len(f) >= 6 and f[3] == '8' and f[4] == '5':
        # class 8 kind 5: send an IP telegram; the telegram's runtime number (8140; experiments.py ip_telegram)
        c.update({'action': 'ip_send', 'telegram': f[5]})
    else:
        c['action'] = 'unknown'
    return c


def read_44(records):
    """Model of an Expert 4.4 runtime (record lines as decoded by step 02)."""
    rec = {}
    for l in records:
        rec.setdefault(l.split('|', 1)[0], []).append(l)
    diag = []
    m = {'schema': SCHEMA, 'schema_version': SCHEMA_VERSION, 'read_with': 'expert-4.4',
         'objects': [], 'generated_objects': 0, 'status_slots': [], 'aliases': [], 'lists': [],
         'logic': {'instances': [], 'generated_instances': 0}, 'archives': [], 'message_archives': [],
         'status_lists': [], 'ip_requests': [], 'hs_users': [], 'command_lists': [], 'cameras': [], 'camera_archives': [],
         'diagrams': [], 'ip_send': [], 'ip_receive': [], 'diagnostics': diag}

    # --- communication objects
    rows = [fields(l) for l in rec.get('4000', [])]
    for f in sorted(rows, key=lambda f: int(f[1])):
        if int(f[1]) >= GENERATED_MIN:
            m['generated_objects'] += 1
            continue
        m['objects'].append({
            'id': f[1], 'kind': {'1': 'external', '2': 'internal'}.get(f[2], 'unknown:' + f[2]),
            'datatype': DATATYPES_44.get(int(f[3]), 'unknown:' + f[3]), 'group_address': unq(f[4]),
            'initial': unq(f[5]), 'minimum': unq(f[6]), 'maximum': unq(f[7]), 'step': unq(f[8]),
            'value_list': unq(f[9]).split('_') if unq(f[9]) != '' else [],
            'flags': f[10:14], 'remanent_key': f[19], 'gateway': f[20:22],
            'unmapped': {str(k): f[k] for k in range(14, 19) if (unq(f[k]) != '' if k < 18 else f[k] != '0')}})
        if len(f) >= 26:
            # Expert 4.13 layout (26 fields, measured on the vendor sample: 313 of 313 objects): 14 = source field 9,
            # 15 = the object's name (last part of the source name, after its folder), 16 = source field 10,
            # 18 = 1, 22 = the source object number
            o = m['objects'][-1]
            o.update({'name': unq(f[15]), 'source_field_9': unq(f[14]), 'source_field_10': unq(f[16]),
                      'source_id': f[22]})
            for k in ('14', '15', '16'):
                o['unmapped'].pop(k, None)
            if f[18] == '1':
                o['unmapped'].pop('18', None)
    slots = rec.get('4005', [])
    if slots:
        m['status_slots'] = fields(slots[0])[1:]
    for l in rec.get('4002', []):
        f = fields(l)
        m['aliases'].append({'owner': f[1], 'group_address': unq(f[2])})

    # --- lists (header 4010, entries 4011)
    lists = {}
    for l in rec.get('4010', []):
        h = l.split('|')
        if len(h) != 3 or h[2] != '0':
            diag.append('list %s: header %s has an unknown form' % (h[1], l))
        lists[h[1]] = {'id': h[1], 'entries': []}
        m['lists'].append(lists[h[1]])
    for n, l in enumerate(rec.get('4011', [])):
        e = l.split('|')
        # an entry is list|index|0|<command> (the 6005 command layout from the class on): object value
        # commands '1|1|obj|value', or another command such as an IP telegram '8|5|n' (Gira demo project)
        if e[1] in lists and len(e) == 8 and e[3:6] == ['0', '1', '1']:
            lists[e[1]]['entries'].append({'index': e[2], 'object': e[6], 'value': unq(e[7]), 'seq': n})
            continue
        c = command(e[:3] + e[4:]) if len(e) >= 7 and e[3] == '0' else {'action': 'unknown'}
        if e[1] not in lists or c['action'] in ('unknown', 'set_value', 'set_text'):
            diag.append('list entry %s has an unknown form' % l)
            continue
        lists[e[1]]['entries'].append({'index': e[2], 'command': c, 'seq': n})

    # --- logic
    inst = {}
    for code in ('6001', '6003', '6004', '6005'):
        for l in rec.get(code, []):
            f = fields(l)
            if int(f[1]) >= GENERATED_MIN:
                if code == '6001':
                    m['logic']['generated_instances'] += 1
                continue
            if code == '6001':
                inst[f[1]] = {'id': f[1], 'module': f[2], 'unmapped': {str(k): f[k] for k in range(3, len(f))},
                              'inputs': [], 'outputs': [], 'commands': {}}
                m['logic']['instances'].append(inst[f[1]])
                continue
            i = inst.get(f[1])
            if i is None:
                diag.append('logic: %s for unknown block %s' % (code, f[1]))
                continue
            if code == '6003':
                kind = {'1': 'constant', '2': 'object', '3': 'block'}.get(f[4], 'unknown:' + f[4])
                b = {'index': f[2], 'flag': f[3], 'kind': kind, 'raw': f}
                if kind == 'constant':
                    b['value'] = unq(f[5])
                elif kind == 'object':
                    b['object'] = f[5]
                elif kind == 'block':
                    b['block'] = f[5]
                    b['output'] = f[6] if len(f) > 6 else None
                i['inputs'].append(b)
            elif code == '6004':
                i['outputs'].append({'index': f[2], 'object': f[3]})
            else:
                c = command(f)
                c['output'] = f[2]
                i['commands'].setdefault(f[2], []).append(c)

    # --- command lists (8115 header, 8116 texts, 8117 commands; experiments.py command_list). Lists from
    # 1,000,000,000 are QuadConfig's own and are generated again.
    clists = {}
    for code in ('8115', '8116', '8117'):
        for l in rec.get(code, []):
            f = fields(l)
            if not f[1].isdigit() or int(f[1]) >= GENERATED_MIN:
                continue
            if code == '8115':
                clists[f[1]] = {'id': f[1], 'setting': f[2], 'object': f[3] if len(f) > 3 and f[3] != '0' else None,
                                'entries': {}}
                m['command_lists'].append(clists[f[1]])
                continue
            cl = clists.get(f[1])
            if cl is None:
                diag.append('command list: %s for unknown list %s' % (code, f[1]))
                continue
            e = cl['entries'].setdefault(f[2], {'position': f[2], 'text': None, 'commands': []})
            if code == '8116':
                e['text'] = unq(f[3])
            else:
                e['commands'].append(command(f))
    for cl in m['command_lists']:
        cl['entries'] = [cl['entries'][k] for k in sorted(cl['entries'], key=int)]

    # --- cameras (1040) and camera archives (8024; field 5 = the camera's runtime number); experiments.py cameras
    for l in rec.get('1040', []):
        f = fields(l)
        if len(f) < 14:
            diag.append('camera: %s has an unknown form' % l)
            continue
        m['cameras'].append({'id': f[1], 'key': unq(f[2]), 'host': unq(f[3]), 'path': unq(f[4]), 'mode': f[5],
                             'flag': f[6], 'parameter': f[7], 'width': f[8], 'height': f[9], 'quality': f[10],
                             'interval': f[11], 'user': unq(f[12]), 'password': unq(f[13])})
    for l in rec.get('8024', []):
        f = fields(l)
        if len(f) < 10:
            diag.append('camera archive: %s has an unknown form' % l)
            continue
        m['camera_archives'].append({'id': f[1], 'keys': [unq(f[2]), unq(f[3]), unq(f[4])], 'camera': f[5],
                                     'number': f[6], 'parameters': [f[7], f[8]], 'size': f[9]})

    # --- IP telegrams: to send (8140 header, 8141 parts with the same number) and to receive (8150, 8151); raw
    # fields, the source mapping is in prg_to_hs3.ip_telegram_lines (experiments.py ip_telegram)
    for head, part, key in (('8140', '8141', 'ip_send'), ('8150', '8151', 'ip_receive')):
        tel = {}
        for l in rec.get(head, []):
            f = fields(l)
            tel[f[1]] = {'id': f[1], 'fields': f, 'parts': []}
            m[key].append(tel[f[1]])
        for l in rec.get(part, []):
            f = fields(l)
            if f[1] not in tel:
                diag.append('IP telegram part %s without its telegram' % l)
                continue
            tel[f[1]]['parts'].append(f)

    # --- diagrams: one diagram is five runtime records 8090-8094 with the same number (raw fields; the source
    # mapping is in prg_to_hs3.DIAGRAM_FIELDS)
    diagrams = {}
    for code in ('8090', '8091', '8092', '8093', '8094'):
        for l in rec.get(code, []):
            f = fields(l)
            d = diagrams.setdefault(f[1], {'id': f[1]})
            d[code] = f
    for k in sorted(diagrams, key=lambda k: int(k) if k.isdigit() else 0):
        if len(diagrams[k]) != 6:
            diag.append('diagram %s: not all of 8090-8094 present' % k)
            continue
        m['diagrams'].append(diagrams[k])

    # --- archives
    rows = {c: [fields(l) for l in rec.get(c, [])] for c in ('4100', '4101', '4110', '4111', '4121', '4122')}
    arch = {}
    for r in rows['4100']:
        arch[r[1]] = {'id': r[1], 'parameters': r[2:6], 'members': []}
        m['archives'].append(arch[r[1]])
    for n, r in enumerate(rows['4101']):
        if r[1] in arch:
            arch[r[1]]['members'].append({'name': unq(r[2]), 'object': r[4], 'format': unq(r[5]),
                                          'parameter': unq(r[3]), 'flag': r[6], 'seq': n})
        else:
            diag.append('archive member of unknown archive %s (object %s)' % (r[1], r[4]))
    marc = {}
    for r in rows['4121']:
        marc[r[1]] = {'id': r[1], 'parameters': r[2:4], 'messages': []}
        m['message_archives'].append(marc[r[1]])
    for n, r in enumerate(rows['4122']):
        if r[1] in marc:
            marc[r[1]]['messages'].append({'number': r[2], 'texts': [unq(r[3]), unq(r[4]), unq(r[5])],
                                           'parameters': r[6:8], 'seq': n})
        else:
            diag.append('message of unknown message archive %s' % r[1])
    if rows['4110']:
        m['status_lists'] = [{'id': r[1], 'entries': []} for r in rows['4110']]
        for n, r in enumerate(rows['4111']):
            m['status_lists'][0]['entries'].append({'name': unq(r[2]), 'object': r[3], 'format': unq(r[4]),
                                                    'parameter': unq(r[5]), 'list': r[1], 'seq': n})

    # --- IP requests
    segs = {}
    for l in records:                                  # segments in record order (send and receive interleaved)
        if l.startswith(('8131|', '8132|')):
            f = fields(l)
            segs.setdefault(f[1], []).append(f)
    for l in rec.get('8130', []):
        e = fields(l)
        req = {'id': e[1], 'host': unq(e[2]) if len(e) > 2 else '', 'port': unq(e[3]) if len(e) > 3 else '',
               'unmapped': {str(k): e[k] for k in range(4, len(e))}, 'raw': e, 'segments': []}
        for f in segs.get(e[1], []):
            req['segments'].append({'direction': 'send' if f[0] == '8131' else 'receive', 'kind': f[2],
                                    'data': unq(f[3]) if len(f) > 3 else '', 'tail': f[4:], 'raw': f})
        m['ip_requests'].append(req)

    # --- HomeServer users (permission fields keyed by their Expert 4.4 runtime position: semantics partly unknown)
    # Expert 4.13 exports a user's password apart, in stammpw.dat (8010|user|"password"), and leaves 8005 field 4 empty
    separate_pw = {fields(l)[1]: unq(fields(l)[2]) for l in rec.get('8010', []) if len(fields(l)) >= 3}
    for l in rec.get('8005', []):
        r = fields(l)
        u = {'id': r[1], 'raw_length': len(r)}
        if len(r) >= 25:
            u.update({'login': unq(r[2]), 'name': unq(r[3]), 'password': unq(r[4]) or separate_pw.get(r[1], ''),
                      'pin': unq(r[18]), 'fields_44': {str(k): r[k] for k in range(5, len(r)) if k != 18}})
        m['hs_users'].append(u)

    m['records'] = [l for l in records if l.split('|', 1)[0] not in MODELLED_44]
    return m


READERS = {'4.4': read_44}


def read(records, version='4.4'):
    if version not in READERS:
        raise KeyError('no model reader for Expert %s' % version)
    return READERS[version](records)


def summary(m):
    return {'objects': len(m['objects']), 'generated_objects': m['generated_objects'], 'aliases': len(m['aliases']),
            'lists': len(m['lists']), 'logic_instances': len(m['logic']['instances']),
            'archives': len(m['archives']), 'message_archives': len(m['message_archives']),
            'ip_requests': len(m['ip_requests']), 'hs_users': len(m['hs_users']),
            'records_not_modelled': len(m['records']), 'diagnostics': len(m['diagnostics'])}


def run_self_test():
    """Synthetic records only."""
    obj = lambda i, k, t, ga='', vl='', key='0': '|'.join(
        ['4000', str(i), k, str(t), '"%s"' % ga, '"0"', '"0"', '"1"', '"0"', '"%s"' % vl, '0', '0', '0', '1',
         '""', '""', '""', '""', '0', key, '1', '1'])
    records = [obj(2, '1', 1, '1/1/1', 'a_b', '7'), obj(1, '2', 14), obj(1000000001, '2', 1),
               '4002|2|"1/1/9"', '4005|1|2|0',
               '4010|1|0', '4011|1|1|0|1|1|2|"5"', '4011|1|2|9|9|9|2|"x"',
               '6001|10|9001|0|0', '6003|10|1|0|2|2', '6003|10|2|1|1|"3"', '6001|11|9001|0|0', '6003|11|1|0|3|10|1',
               '6004|10|1|1', '6005|10|1|1|1|2|4', '6005|10|1|1|2|2|1', '6005|10|1|1|7|2', '6005|10|1|1|1|2|"Hi"', '6005|10|1|5|1|3',
               '6005|10|1|5|2|1|4', '6005|10|1|5|3|2', '6001|1000000005|9|0|0',
               '8130|1|"h"|"80"|500000', '8131|1|1|"GET"|0', '8005|3|"u"|"n"|"p"' + '|0' * 13 + '|"1234"' + '|0' * 7,
               '1040|1|"CAM5"|"h.invalid"|"/a.jpg"|1|0|200|640|480|80|3|""|""', '8024|1|"K"|"K"|""|1|110|48|20|512000',
               '8115|1|259|0', '8116|1|1|"A"', '8117|1|1|1|1|2|1', '8117|1|2|1|2|2|1', '8115|1000000007|1000000007|0',
               '8999|1|2']
    m = read(records)
    o = {x['id']: x for x in m['objects']}
    i10 = m['logic']['instances'][0]
    cmds = i10['commands']['1']
    cl = m['command_lists']
    checks = [
        ('cameras and camera archives', m['cameras'][0]['key'] == 'CAM5' and m['cameras'][0]['host'] == 'h.invalid'
         and m['camera_archives'][0]['camera'] == '1' and m['camera_archives'][0]['size'] == '512000'),
        ('command lists: header, text, commands by position; QuadConfig lists left out',
         len(cl) == 1 and cl[0]['setting'] == '259' and cl[0]['object'] is None
         and [(e['position'], e['text'], [c['action'] for c in e['commands']]) for e in cl[0]['entries']]
         == [('1', 'A', ['set_value']), ('2', None, ['copy_object'])]),
        ('objects in runtime-ID order, generated ones counted apart', [x['id'] for x in m['objects']] == ['1', '2']
         and m['generated_objects'] == 1),
        ('datatype and kind named', o['2']['kind'] == 'external' and o['2']['datatype'] == 'bit'
         and o['1']['datatype'] == 'uint31'),
        ('value list and remanent key', o['2']['value_list'] == ['a', 'b'] and o['2']['remanent_key'] == '7'),
        ('alias and status slots', m['aliases'] == [{'owner': '2', 'group_address': '1/1/9'}]
         and m['status_slots'] == ['1', '2', '0']),
        ('list entry of unknown form is a diagnostic, not modelled', len(m['lists'][0]['entries']) == 1
         and any('unknown form' in d for d in m['diagnostics'])),
        ('logic inputs: object, constant, block', [b['kind'] for b in i10['inputs']] == ['object', 'constant']
         and m['logic']['instances'][1]['inputs'][0]['block'] == '10' and m['logic']['generated_instances'] == 1),
        ('commands: set, copy, unknown kind kept; a quoted value is set_text; archive and camera targets',
         [c['action'] for c in cmds] == ['set_value', 'copy_object', 'unknown', 'set_text', 'data_archive',
                                         'message_archive', 'camera_archive']
         and cmds[0]['value'] == '4' and cmds[1]['value_object'] == '1' and cmds[4]['archive'] == '3'
         and (cmds[5]['archive'], cmds[5]['message']) == ('1', '4') and cmds[6]['camera'] == '2'),
        ('IP request with its segment', m['ip_requests'][0]['host'] == 'h'
         and m['ip_requests'][0]['segments'][0]['direction'] == 'send'),
        ('user with PIN', m['hs_users'][0]['pin'] == '1234' and m['hs_users'][0]['login'] == 'u'),
        ('families not modelled kept as records', m['records'] == ['8999|1|2']),
        ('Expert 4.13 object layout: name, source fields 9 and 10, source number; nothing left unmapped',
         [(x['name'], x['source_field_9'], x['source_field_10'], x['source_id'], x['unmapped'])
          for x in read(['4000|7|2|1|""|"0"|"0"|"1"|"0"|""|0|0|0|1|"S9"|"Leaf"|""|""|1|0|0|0|1234|0|1|0'])
          ['objects']] == [('Leaf', 'S9', '', '1234', {})]),
        ('Expert 4.13: an empty 8005 password comes from stammpw.dat (8010 user "password")',
         [u['password'] for u in read(['8005|4|"v"|"w"|""' + '|0' * 13 + '|""' + '|0' * 7, '8010|4|"pw4"',
                                       '8005|5|"x"|"y"|"own"' + '|0' * 13 + '|""' + '|0' * 7, '8010|5|"other"'])
          ['hs_users']] == ['pw4', 'own']),
    ]
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('source', nargs='?')
    ap.add_argument('-o', '--output', help='write the model as JSON (holds project data: keep it private)')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return run_self_test()
    if not a.source:
        ap.error('source required')
    import prg_to_hs3
    records, files, info = prg_to_hs3.load_source(a.source)
    m = read(records)
    if a.output:
        with open(a.output, 'x', encoding='utf-8') as fh:
            json.dump(m, fh, indent=1, ensure_ascii=False)
    print(json.dumps(summary(m), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
