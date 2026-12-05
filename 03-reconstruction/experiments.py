#!/usr/bin/env python3
"""Controlled native Expert experiments: change one source property at a time, compile, compare the runtime.

Every experiment starts from a blank project that the user's own Expert creates (expert_env.py new NAME), adds
small synthetic source records written here (no vendor or installation data), and compiles a base and one variant
per property with "In Datei speichern" (offline). The difference between the base runtime and a variant runtime is
the effect of that one property. An experiment that names an expectation compares it with the mapping profile:
  confirmed     the runtime changed exactly as the rule says;
  contradicted  it changed differently (the rule is wrong for this version);
  observed      no expectation given: the difference is recorded as a candidate for a new rule.

Only the differences are stored (experiments/results/<library>-<version>.json): values written here and the
runtime fields they became. learn_mapping.py proposes candidates; this tool decides them.

  python3 experiments.py list
  python3 experiments.py run NAME --blank BLANK.hs3 --home ENV [--version 4.4] [--only VARIANT]
  python3 experiments.py evidence                      which rules the stored results confirm or contradict
  python3 experiments.py plan PROFILE.json             which learn_mapping.py candidates an experiment tests
  python3 experiments.py --self-test                   offline, with a stand-in compiler
"""
import argparse
import json
import pathlib
import shutil
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hs3_source  # noqa: E402

RESULTS = HERE / 'experiments' / 'results'


def obj(sid, kind='11001', typ='0', init='0', lo='0', hi='1', step='0', ga='', extra=None):
    """A synthetic 11001/11002 source line (23 fields, the Expert 4.4 layout)."""
    f = [kind, str(sid), 'Experiment\\Object %s' % sid, typ, init, lo, hi, step, '', 'X%s' % sid, 'X%s' % sid, '', '',
         '1', ga, '0', '0', '0', '1', '0', '0', '0', '0']
    for k, v in (extra or {}).items():
        f[k] = v
    return '|'.join(f)


# Diagram (25201) in the layout of the vendor sample project, synthetic texts: archive 20400, line 1 shows member 2.
DIAGRAM = '|'.join(['25201', '20500', '0', '0', 'Diagram', '20400', '0', '60', '1', '%H:%M', '0', '0', '0', '0', '0',
                    '0', 'L1', '2', '0', '8421631', 'Line one', '0', '0', 'L2', '0', '0', '16744448', '', '0', '0',
                    'L3', '0', '0', '50176', '', '0', '0', 'L4', '0', '0', '12583104', '', '0', '0', 'L5', '0', '0',
                    '4227264', '', '0', '0', 'L6', '0', '0', '8454143', '', '0', '0', '', '', '', '640', '480', '6',
                    '1', '2', '2'] + ['0'] * 16 + ['16777215', '0', '0', '0', '0', '0', ''] + ['0'] * 9)
# one field per variant: (field, new value)
DIAGRAM_VARIANTS = ([(2, '1'), (3, '1'), (6, '1'), (7, '30'), (8, '2'), (9, '%H')] + [(k, '1') for k in range(10, 16)] +
                    [(16, 'LX'), (17, '1'), (18, '1'), (19, '255'), (20, 'Changed'), (21, '1'), (22, '1'),
                     (23, 'LY'), (24, '1'), (25, '1'), (27, 'Two'), (28, '1'), (29, '1'), (52, '1'), (55, 'Six'),
                     (58, 'x'), (59, 'y'), (60, 'z'), (61, '800'), (62, '600'), (63, '7'), (64, '2'), (65, '3'),
                     (66, '3')] + [(k, '1') for k in range(67, 83)] + [(83, '0')] + [(k, '1') for k in range(84, 89)] +
                    [(89, 'w')] + [(k, '1') for k in range(90, 99)])


# Each library entry: records added to the blank project, variants (operations on the body), the rules they test
# and, per variant, the expected runtime change: [(runtime code, row of that code (0-based), field, value)].
# Operations: ('set', code, nth, field, value) changes field of the nth line of that code;
#             ('add', line) appends a line; ('remove', code, nth) removes one.
LIBRARY = {
    'datatypes': {
        'description': 'one internal object; each variant gives it another source datatype code',
        'rules': ['objects.datatype'],
        'records': [obj(20001)],
        'variants': {('type_%d' % t): {'ops': [('set', '11001', -1, 3, str(t))], 'expect': None}
                     for t in range(0, 16)},
        'expect_from_table': ('object_datatype', '4000', 3),
    },
    'datatypes_value_range': {
        'description': 'source datatype codes 10-12, which Expert refuses with maximum 1 ("Ungültiger oder fehlender '
                       'Maximal-Wert"): the same object with the value fields of the blank project\'s text objects '
                       '(empty initial value, maximum 0), and with maximum 255',
        'rules': ['objects.datatype'],
        'records': [obj(20001)],
        'variants': dict([('type_%d_max_0' % t, {'ops': [('set', '11001', -1, 3, str(t)), ('set', '11001', -1, 4, ''),
                                                       ('set', '11001', -1, 6, '0')], 'expect': None})
                          for t in (10, 11, 12)] +
                         [('type_%d_max_255' % t, {'ops': [('set', '11001', -1, 3, str(t)), ('set', '11001', -1, 6, '255')],
                                                   'expect': None}) for t in (11, 12)]),
        'expect_from_table': ('object_datatype', '4000', 3),
    },
    'external_object_fields': {
        'description': 'one external object; each variant changes one source field',
        'rules': ['objects.fields', 'objects.remanent_key'],
        'records': [obj(20001, '11002', ga='1/2/3')],
        'variants': dict([('remanent_flag_and_key', {'ops': [('set', '11002', -1, 19, '1'), ('set', '11002', -1, 20, '7')],
                                                     'expect': None})] +
                         [('field_%d' % k, {'ops': [('set', '11002', -1, k, v)], 'expect': None})
                          for k, v in ((4, '1'), (5, '0'), (6, '1'), (14, '1/2/4'), (15, '1'), (16, '1'), (17, '1'),
                                       (18, '0'), (19, '1'), (20, '7'), (21, '1'), (22, '1'))]),
    },
    'alias': {
        'description': 'two external objects; the variant adds an alias of the first to the second',
        'rules': ['aliases'],
        'records': [obj(20001, '11002', ga='1/2/3'), obj(20002, '11002', ga='1/2/4')],
        'variants': {'add_alias': {'ops': [('add', '11004|0|20001|20002')], 'expect': [('4002', 0, 2, '"1/2/4"')]}},
    },
    'value_list': {
        'description': 'an internal object; the variant gives it a value list',
        'rules': ['objects.value_list'],
        'records': [obj(20001, typ='4', hi='255')],
        'variants': {'list': {'ops': [('set', '11001', -1, 8, '1,2,3')], 'expect': [('4000', -1, 9, '"1_2_3"')]}},
    },
    'archive': {
        'description': 'an internal object and a data archive with one member; variants change archive fields',
        'rules': ['archives.data'],
        'records': [obj(20001, typ='8', hi='2147483647'), '16200|20100|Experiment archive|100|0|1|0|0',
                    '16201|0|20100|Member|20001|0|0|0'],
        'variants': {'size': {'ops': [('set', '16200', -1, 3, '200')], 'expect': [('4100', -1, 2, '200')]},
                     'decimals': {'ops': [('set', '16201', -1, 5, '2')], 'expect': [('4101', -1, 5, '"%0.2f"')]}},
    },
    'system_roles': {
        'description': 'the blank project\'s own system objects; a role is a position in 10002, not a name',
        'rules': ['objects.system_roles'],
        'records': [],
        # a name is not compiled; a role follows the position in 10002 (4005 lists the slots in that order)
        'variants': {'rename': {'ops': [('set', '11001', 1, 2, 'System\\Renamed')], 'expect': []},
                     'swap_order': {'ops': [('set', '10002', 0, 3, '7'), ('set', '10002', 0, 4, '6')],
                                    'expect': [('4005', 0, 2, '3'), ('4005', 0, 3, '2')]},
                     # the last slots follow the table STATUS_SLOT_OF_4005 (4005 field 40/41 <- 10002 field 42/43)
                     'late_slots': {'ops': [('set', '10002', 0, 42, '49'), ('set', '10002', 0, 43, '48')],
                                    'expect': [('4005', 0, 40, '45'), ('4005', 0, 41, '44')]},
                     # slot 27 (10002 field 29) is not compiled into 4005
                     'slot_27': {'ops': [('set', '10002', 0, 29, '0')], 'expect': []}},
    },
    'command_list': {
        'description': 'a command list (14030) with two texts (14031) and two commands (14032) on one bit object; '
                       'variants change one source field each; runtime 8115/8116/8117',
        'rules': ['command_lists'],
        'records': [obj(20001), '14030|20100|0|0|List|259|0|0', '14031|20101|20100|0|Text A|1|1',
                    '14031|20102|20100|0|Text B|1|2', '14032|20101|0|0|20001|0|1|1', '14032|20102|0|0|20001|0|0|1'],
        'variants': {'list_name': {'ops': [('set', '14030', -1, 4, 'Other')], 'expect': []},
                     'list_5': {'ops': [('set', '14030', -1, 5, '7')], 'expect': [('8115', 0, 2, '7')]},
                     'list_6': {'ops': [('set', '14030', -1, 6, '1')]},
                     'list_7': {'ops': [('set', '14030', -1, 7, '1')]},
                     'text': {'ops': [('set', '14031', 0, 4, 'Changed')], 'expect': [('8116', 0, 3, '"Changed"')]},
                     'text_5': {'ops': [('set', '14031', 0, 5, '2')]},
                     'text_6': {'ops': [('set', '14031', 0, 6, '3')]},
                     'value': {'ops': [('set', '14032', 0, 6, '5')], 'expect': [('8117', 0, 6, '5')]},
                     'command_5': {'ops': [('set', '14032', 0, 5, '1')]},
                     'command_7': {'ops': [('set', '14032', 0, 7, '0')]},
                     # field 6 is not an object; 1 is refused without an object ("Kein Kommunikationsobjekt
                     # ausgewählt"): mode 1 with the object in field 7
                     'list_object': {'ops': [('set', '14030', -1, 6, '20001')]},
                     'list_mode_object': {'ops': [('set', '14030', -1, 6, '1'), ('set', '14030', -1, 7, '20001')]},
                     # operation 1 copies another object's value, as in a logic command (6005 kind 2)
                     'copy': {'ops': [('set', '14032', 0, 5, '1'), ('set', '14032', 0, 6, '20001')]}},
    },
    'cameras': {
        'description': 'a camera (15000) and a camera archive (16100) on it, and the logic_commands block; variants '
                       'change camera and archive fields and point the command at the camera archive (class 2)',
        'rules': ['cameras', 'logic.commands'],
        'records': [obj(20001), obj(20002, typ='4', hi='255'),
                    '15000|20100|Cam|cam.invalid|/a.jpg|0|0|CAM20100|200|640|480|80|3|0||',
                    '16100|20200|Arch|20100|48|20|CAMA20200|CAMA20200||110|512000',
                    '20100|20300|0|0|Experiment\\Sheet|1600|1131',
                    '20101|20301|20300|0|Block|500|100|9001|0|0|0|0',
                    '20107|20302|20300|0|KO inputs|30|100|1|0',
                    '20108|0|20300|20302||1|2|20001',
                    '20105|0|20300|0|20301|0|20302|0|0',
                    '20109|20303|20300|0|KO outputs|1050|100|1|0',
                    '20110|20304|20300|20303|Commands|1|1|0|1',
                    '20105|0|20300|0|20303|0|20301|0|0',
                    '20200|20304|0|0|20002|0|5|2'],
        'variants': {
            'cam_copy': {'ops': [('set', '15000', 0, 3, 'other.invalid'), ('set', '15000', 0, 4, '/b.jpg '),
                                 ('set', '15000', 0, 7, 'CAMX'), ('set', '15000', 0, 8, '300'),
                                 ('set', '15000', 0, 9, '641'), ('set', '15000', 0, 10, '481'),
                                 ('set', '15000', 0, 11, '81'), ('set', '15000', 0, 12, '5')],
                         'expect': [('1040', 0, 3, '"other.invalid"'), ('1040', 0, 4, '"/b.jpg"'),
                                    ('1040', 0, 2, '"CAMX"'), ('1040', 0, 7, '300'), ('1040', 0, 8, '641'),
                                    ('1040', 0, 9, '481'), ('1040', 0, 10, '81'), ('1040', 0, 11, '5')]},
            'cam_name': {'ops': [('set', '15000', 0, 2, 'Other')], 'expect': []},
            'cam_5': {'ops': [('set', '15000', 0, 5, '1')]},
            'cam_6': {'ops': [('set', '15000', 0, 6, '1')]},
            'cam_13': {'ops': [('set', '15000', 0, 13, '1')]},
            'cam_14_15': {'ops': [('set', '15000', 0, 14, 'u'), ('set', '15000', 0, 15, 'p')]},
            # field 13 = 1 is refused without user data ("Ungültige Benutzerdaten eingegeben")
            'cam_auth': {'ops': [('set', '15000', 0, 13, '1'), ('set', '15000', 0, 14, 'u'),
                                 ('set', '15000', 0, 15, 'p')], 'expect': [('1040', 0, 12, '"u"'), ('1040', 0, 13, '"p"')]},
            'arch_copy': {'ops': [('set', '16100', 0, 4, '12'), ('set', '16100', 0, 5, '7'),
                                  ('set', '16100', 0, 6, 'K1'), ('set', '16100', 0, 7, 'K2'),
                                  ('set', '16100', 0, 8, 'K3'), ('set', '16100', 0, 9, '99'),
                                  ('set', '16100', 0, 10, '1000')],
                          'expect': [('8024', 0, 7, '12'), ('8024', 0, 8, '7'), ('8024', 0, 2, '"K1"'),
                                     ('8024', 0, 3, '"K2"'), ('8024', 0, 4, '"K3"'), ('8024', 0, 6, '99'),
                                     ('8024', 0, 9, '1000')]},
            'arch_name': {'ops': [('set', '16100', 0, 2, 'Other')], 'expect': []},
            'arch_camera_2': {'ops': [('add', '15000|20101|Cam2|cam2.invalid|/c.jpg|0|0|CAM20101|200|640|480|80|3|0||'),
                                      ('set', '16100', 0, 3, '20101')], 'expect': [('8024', 0, 5, '2')]},
            # vendor sample: '20200|e|0|2|<16100>' -> 6005 class 5 kind 3, the camera archive's runtime number
            'camera_command': {'ops': [('remove', '20200', -1), ('add', '20200|20304|0|2|20200')],
                               'expect': [('6005', -1, 3, '5'), ('6005', -1, 4, '3'), ('6005', -1, 5, '1')]}},
    },
    'ip_telegram': {
        'description': 'an IP telegram to send (22500, parts 22501: text and object value) and one to receive '
                       '(22000, part 22004), a logic command that sends it (20200 type 11) and a list (19001) whose '
                       'entry sends it (19002 type 11); variants change the fields one at a time',
        'rules': ['ip_telegrams', 'logic.commands'],
        'records': [obj(20001), obj(20002, typ='4', hi='255'), obj(20003, typ='4', hi='255'),
                    '22500|20100|0|0|Send|0|1|192.0.2.1|55555|0',
                    '22501|1|20100|0||2|414243|0|0',
                    '22501|1|20100|0||4|0|20002|0',
                    '22000|20110|0|0|Receive|0|0|1|55554|192.0.2.0|255.255.255.0|||0',
                    '22004|2|20110|0||4|0|20003|0|0|0|0',
                    '19001|20400|List|0',
                    '19002|20400|0|11|2|0|0|0|20100|0',
                    '20100|20300|0|0|Experiment\\Sheet|1600|1131',
                    '20101|20301|20300|0|Block|500|100|9001|0|0|0|0',
                    '20107|20302|20300|0|KO inputs|30|100|1|0',
                    '20108|0|20300|20302||1|2|20001',
                    '20105|0|20300|0|20301|0|20302|0|0',
                    '20109|20303|20300|0|KO outputs|1050|100|1|0',
                    '20110|20304|20300|20303|Commands|1|1|0|1',
                    '20105|0|20300|0|20303|0|20301|0|0',
                    '20200|20304|0|11|0|20100|0'],
        'variants': {
            'send_name': {'ops': [('set', '22500', 0, 4, 'Other')], 'expect': []},
            'send_ip_port': {'ops': [('set', '22500', 0, 7, '192.0.2.9'), ('set', '22500', 0, 8, '4000')],
                             'expect': [('8140', 0, 2, '"192.0.2.9"'), ('8140', 0, 3, '4000')]},
            'send_5': {'ops': [('set', '22500', 0, 5, '1')]},
            'send_6': {'ops': [('set', '22500', 0, 6, '0')]},
            'send_6_2': {'ops': [('set', '22500', 0, 6, '2')]},
            'send_9': {'ops': [('set', '22500', 0, 9, '1')]},
            'send_2_3': {'ops': [('set', '22500', 0, 2, '1'), ('set', '22500', 0, 3, '1')]},
            'part_text': {'ops': [('set', '22501', 0, 6, '58595A')], 'expect': [('8141', 0, 3, '"58595A"')]},
            'part_1': {'ops': [('set', '22501', 0, 1, '2')]},
            'part_3_4': {'ops': [('set', '22501', 0, 3, '1'), ('set', '22501', 0, 4, 'x')]},
            'part_7_8': {'ops': [('set', '22501', 0, 7, '1'), ('set', '22501', 0, 8, '1')]},
            'part_obj_6': {'ops': [('set', '22501', 1, 6, '2')]},
            'part_obj_8': {'ops': [('set', '22501', 1, 8, '1')]},
            'part_obj_other': {'ops': [('set', '22501', 1, 7, '20003')]},
            'part_type_1': {'ops': [('set', '22501', 0, 5, '1')]},
            'part_type_3': {'ops': [('set', '22501', 0, 5, '3')]},
            'part_type_5': {'ops': [('set', '22501', 1, 5, '5')]},
            # the runtime number is the line position among the 22500 and 22501 lines together: in the demo project
            # each telegram is followed by its parts (1, 3, 5, ...); here the second header is added right after the
            # first one, before the parts, so it is number 2 (a first run expected 4: contradicted, rule corrected)
            'send_second': {'ops': [('add', '22500|20101|0|0|Send2|0|1|192.0.2.2|55555|0'),
                                    ('add', '22501|1|20101|0||2|44|0|0'),
                                    ('remove', '20200', -1), ('add', '20200|20304|0|11|0|20101|0')],
                            'expect': [('6005', -1, 5, '2')]},
            'recv_name': {'ops': [('set', '22000', 0, 4, 'Other')], 'expect': []},
            'recv_port_net': {'ops': [('set', '22000', 0, 8, '4001'), ('set', '22000', 0, 9, '192.0.2.64'),
                                      ('set', '22000', 0, 10, '255.255.255.192')],
                              'expect': [('8150', 0, 2, '4001'), ('8150', 0, 4, '"192.0.2.64"'),
                                         ('8150', 0, 5, '"255.255.255.192"')]},
            'recv_5': {'ops': [('set', '22000', 0, 5, '1')]},
            'recv_6': {'ops': [('set', '22000', 0, 6, '1')]},
            'recv_7': {'ops': [('set', '22000', 0, 7, '0')]},
            'recv_7_2': {'ops': [('set', '22000', 0, 7, '2')]},
            'recv_11_12': {'ops': [('set', '22000', 0, 11, 'a'), ('set', '22000', 0, 12, 'b')]},
            'recv_13': {'ops': [('set', '22000', 0, 13, '1')]},
            'rpart_1': {'ops': [('set', '22004', 0, 1, '1')]},
            'rpart_type_2': {'ops': [('set', '22004', 0, 5, '2'), ('set', '22004', 0, 6, '414243')]},
            'rpart_6': {'ops': [('set', '22004', 0, 6, '2')]},
            'rpart_8': {'ops': [('set', '22004', 0, 8, '1')]},
            'rpart_9': {'ops': [('set', '22004', 0, 9, '1')]},
            'rpart_10': {'ops': [('set', '22004', 0, 10, '1')]},
            'rpart_11': {'ops': [('set', '22004', 0, 11, '1')]},
            'rpart_second': {'ops': [('add', '22004|2|20110|0||2|44|0|0|0|0|0')]},
            'list_entry_2': {'ops': [('set', '19002', 0, 4, '3')]},
            'list_entry_5_7': {'ops': [('set', '19002', 0, 5, '1'), ('set', '19002', 0, 7, '1')]},
            'list_entry_9': {'ops': [('set', '19002', 0, 9, '1')]},
            # demo project: '20200|e|0|7|<19001>|0' -> 6005 class 2 kind 1, the list's runtime number
            'list_command': {'ops': [('remove', '20200', -1), ('add', '20200|20304|0|7|20400|0')],
                             'expect': [('6005', -1, 3, '2'), ('6005', -1, 4, '1'), ('6005', -1, 5, '1')]}},
    },
    'diagram': {
        'description': 'a data archive with two members and a diagram (25201, layout of the vendor sample with '
                       'synthetic texts) whose first line shows member 2; each variant changes one diagram field; '
                       'runtime 8090-8094',
        'rules': ['diagrams'],
        'records': [obj(20005, typ='8', hi='2147483647'), obj(20006, typ='8', hi='2147483647'),
                    '16200|20400|Experiment data archive|100|0|1|0|0',
                    '16201|0|20400|Member A|20005|1|A|0', '16201|0|20400|Member B|20006|1|B|0', DIAGRAM],
        'variants': dict([('name', {'ops': [('set', '25201', 0, 4, 'Other')], 'expect': []})] +
                         [('f%d' % k, {'ops': [('set', '25201', 0, k, v)]}) for k, v in DIAGRAM_VARIANTS] +
                         # a line is compiled only with a member; each line k switched on with its own values
                         [('line%d' % (k + 1), {'ops': [('set', '25201', 0, 16 + 7 * k + 1, '1'),
                                                        ('set', '25201', 0, 16 + 7 * k + 2, '1'),
                                                        ('set', '25201', 0, 16 + 7 * k + 3, str(k + 1)),
                                                        ('set', '25201', 0, 16 + 7 * k + 4, 'Line %d' % (k + 1)),
                                                        ('set', '25201', 0, 16 + 7 * k + 5, '1'),
                                                        ('set', '25201', 0, 16 + 7 * k + 6, '1')]})
                          for k in range(1, 6)] +
                         [('first_line_off', {'ops': [('set', '25201', 0, 17, '0'), ('set', '25201', 0, 24, '1')]}),
                          ('f63_0', {'ops': [('set', '25201', 0, 63, '0')]}),
                          ('f63_9', {'ops': [('set', '25201', 0, 63, '9')]}),
                          ('f64_0', {'ops': [('set', '25201', 0, 64, '0')]})]),
    },
    'calendar_14020': {
        'description': 'a source 14020 record (name and one number, e.g. a holiday period); runtime 1072',
        'rules': ['settings.calendar_14020'],
        'records': ['14020|20100|Experiment|258'],
        'variants': {'value': {'ops': [('set', '14020', -1, 3, '5')], 'expect': [('1072', 0, 2, '5')]},
                     'rename': {'ops': [('set', '14020', -1, 2, 'Other')], 'expect': []},
                     'second': {'ops': [('add', '14020|20101|Second|7')], 'expect': [('1072', 1, 2, '7')]}},
    },
    'logic_commands': {
        'description': 'one built-in block (module 9001: 1 input, 2 outputs) fed by an object; output 1 drives a '
                       'command; each variant gives the command another operation',
        'rules': ['logic.commands', 'logic.graph'],
        'records': [obj(20001), obj(20002, typ='4', hi='255'), obj(20003, typ='4', hi='255'),
                    obj(20004, typ='10', init='', hi='0'),
                    '20100|20300|0|0|Experiment\\Sheet|1600|1131',
                    '20101|20301|20300|0|Block|500|100|9001|0|0|0|0',
                    '20107|20302|20300|0|KO inputs|30|100|1|0',
                    '20108|0|20300|20302||1|2|20001',
                    '20105|0|20300|0|20301|0|20302|0|0',
                    '20109|20303|20300|0|KO outputs|1050|100|1|0',
                    '20110|20304|20300|20303|Commands|1|1|0|1',
                    '20105|0|20300|0|20303|0|20301|0|0',
                    '20200|20304|0|0|20002|0|5|2'],
        'variants': {'set_value_7': {'ops': [('set', '20200', -1, 6, '7')], 'expect': [('6005', -1, 4, '1'),
                                                                                      ('6005', -1, 6, '7')]},
                     'copy_object': {'ops': [('set', '20200', -1, 5, '1'), ('set', '20200', -1, 6, '20003')],
                                     'expect': [('6005', -1, 4, '2')]},
                     'operation_3': {'ops': [('set', '20200', -1, 5, '3'), ('set', '20200', -1, 6, ''),
                                             ('set', '20200', -1, 7, '4')], 'expect': [('6005', -1, 4, '4')]},
                     'operation_4': {'ops': [('set', '20200', -1, 5, '4'), ('set', '20200', -1, 6, ''),
                                             ('set', '20200', -1, 7, '4')], 'expect': [('6005', -1, 4, '5')]},
                     # a text sent to a text object: entry type 11 (as in the vendor sample project)
                     'set_text': {'ops': [('set', '20200', -1, 4, '20004'), ('set', '20200', -1, 6, 'Hallo'),
                                          ('set', '20200', -1, 7, '11')],
                                  'expect': [('6005', -1, 4, '1'), ('6005', -1, 6, '"Hallo"')]},
                     # the same with entry type 2: expected to be refused by Expert's check
                     'set_text_entry_2': {'ops': [('set', '20200', -1, 4, '20004'), ('set', '20200', -1, 6, 'Hallo')],
                                          'expect': None}},
    },
    'logic_archive_commands': {
        'description': 'the logic_commands block with a data archive and a message archive (two messages); variants '
                       'point the command at an archive instead of an object (source 20200 target class 3)',
        'rules': ['logic.commands'],
        'records': [obj(20001), obj(20002, typ='4', hi='255'), obj(20005, typ='8', hi='2147483647'),
                    '16200|20400|Experiment data archive|100|0|1|0|0',
                    '16201|0|20400|Member|20005|0|0|0',
                    '16300|20410|Experiment message archive|100|0',
                    '16301|20411|20410|M1|First message|First message|0|0',
                    '16301|20412|20410|M2|Second message|Second message|0|0',
                    '20100|20300|0|0|Experiment\\Sheet|1600|1131',
                    '20101|20301|20300|0|Block|500|100|9001|0|0|0|0',
                    '20107|20302|20300|0|KO inputs|30|100|1|0',
                    '20108|0|20300|20302||1|2|20001',
                    '20105|0|20300|0|20301|0|20302|0|0',
                    '20109|20303|20300|0|KO outputs|1050|100|1|0',
                    '20110|20304|20300|20303|Commands|1|1|0|1',
                    '20105|0|20300|0|20303|0|20301|0|0',
                    '20200|20304|0|0|20002|0|5|2'],
        # vendor sample: '20200|e|0|3|<16200>|0|0' -> 6005 kind 1, '20200|e|0|3|<16300>|1|<16301>' -> kind 2
        'variants': {'data_archive': {'ops': [('remove', '20200', -1), ('add', '20200|20304|0|3|20400|0|0')],
                                      'expect': [('6005', -1, 3, '5'), ('6005', -1, 4, '1'), ('6005', -1, 5, '1')]},
                     'message_2': {'ops': [('remove', '20200', -1), ('add', '20200|20304|0|3|20410|1|20412')],
                                   'expect': [('6005', -1, 3, '5'), ('6005', -1, 4, '2'), ('6005', -1, 5, '1'),
                                              ('6005', -1, 6, '2')]}},
    },
    'ip_request': {
        'description': 'an IP request (documentation address) with one send segment; variants add receive segments',
        'rules': ['ip_requests'],
        'records': [obj(20001, typ='4', hi='255'),
                    '22700|20200|0|0|Experiment request|192.0.2.20|80|0||http://192.0.2.20:80/||0|||0|0||0|0',
                    '22701|1|20200|0||2|20001|0|0'],
        # ip_segment_type: source segment type 2 -> runtime kind 1, type 0 -> kind 2 (8132 field 2)
        'variants': {'receive_object': {'ops': [('add', '22701|2|20200|0||2|20001|0|0|0|0|0')],
                                        'expect': [('8132', -1, 2, '1')]},
                     'receive_text': {'ops': [('add', '22701|2|20200|0||0|OK|0|0|0|0|0')],
                                      'expect': [('8132', -1, 2, '2')]},
                     'port': {'ops': [('set', '22700', -1, 6, '8080')], 'expect': [('8130', -1, 3, '8080')]}},
    },
}


# --------------------------------------------------------------------------- body operations

def apply_ops(body, ops):
    body = list(body)
    for op in ops:
        if op[0] == 'add':
            body.insert(insert_at(body, op[1].split('|', 1)[0]), op[1])
        elif op[0] in ('set', 'remove'):
            idx = [i for i, l in enumerate(body) if l.split('|', 1)[0] == op[1]]
            if not idx:
                raise ValueError('no %s line to change' % op[1])
            i = idx[op[2]]
            if op[0] == 'remove':
                del body[i]
            else:
                f = body[i].split('|')
                while len(f) <= op[3]:
                    f.append('')
                f[op[3]] = op[4]
                body[i] = '|'.join(f)
        else:
            raise ValueError('unknown operation %r' % (op,))
    return body


def insert_at(body, code):
    """Index after the last line with a code <= code: Expert keeps records grouped and ordered by code."""
    at = 0
    for i, l in enumerate(body):
        c = l.split('|', 1)[0]
        if c.isdigit() and int(c) <= int(code):
            at = i + 1
    return at


# A blank project has no HomeServer IP address ("<IP hier eingeben>"), and Expert refuses to export it. Every
# experiment base gets a documentation address (RFC 5737), which is not a real installation's.
SETUP = {'10006': {2: '192.0.2.10'}}


def base_body(blank_body, records):
    body = []
    for line in blank_body:
        f = line.split('|')
        for k, v in SETUP.get(f[0], {}).items():
            while len(f) <= k:
                f.append('')
            f[k] = v
        body.append('|'.join(f))
    for line in records:
        body.insert(insert_at(body, line.split('|', 1)[0]), line)
    return body


# --------------------------------------------------------------------------- runtime comparison

def by_code(rows):
    out = {}
    for f in rows:
        out.setdefault(f[0], []).append(f)
    return out


# Runtime records that differ on every export whatever the source (the compile time stamp).
NOISE = ('1005',)


def diff(base_rows, var_rows):
    """Runtime differences: per record code, changed fields of rows at the same position (same row count), or
    rows only in one of the two. NOISE records are left out."""
    a, b = by_code(base_rows), by_code(var_rows)
    for code in NOISE:
        a.pop(code, None)
        b.pop(code, None)
    out = []
    for code in sorted(set(a) | set(b), key=lambda c: int(c) if c.isdigit() else 0):
        ra, rb = a.get(code, []), b.get(code, [])
        if len(ra) == len(rb):
            for n, (x, y) in enumerate(zip(ra, rb)):
                for k in range(max(len(x), len(y))):
                    vx = x[k] if k < len(x) else None
                    vy = y[k] if k < len(y) else None
                    if vx != vy:
                        out.append({'code': code, 'row': n, 'rows': len(ra), 'field': k, 'base': vx, 'variant': vy})
        else:
            sa, sb = ['|'.join(x) for x in ra], ['|'.join(y) for y in rb]
            out.append({'code': code, 'rows_base': len(ra), 'rows_variant': len(rb),
                        'only_base': [x for x in sa if x not in sb][:20], 'only_variant': [y for y in sb if y not in sa][:20]})
    return out


def judge(var_rows, expect):
    """confirmed / contradicted / observed: the expected values are looked up in the variant's runtime (so an
    expectation that equals the base value is confirmed too)."""
    if expect is None:
        return 'observed', None
    rows = by_code(var_rows)
    misses = []
    for code, row, field, value in expect:
        rr = rows.get(code, [])
        found = rr[row][field] if rr and -len(rr) <= row < len(rr) and len(rr[row]) > field else None
        if found != value:
            misses.append({'code': code, 'row': row, 'field': field, 'expected': value, 'found': found})
    return ('confirmed' if not misses else 'contradicted'), misses


def expectation(entry, name, variant, tables):
    if variant.get('expect') is not None:
        return variant['expect']
    spec = entry.get('expect_from_table')
    if spec and tables:
        table, code, field = spec
        import re
        t = int(re.match(r'type_(\d+)', name).group(1))
        rt = tables[table].get(t)
        return None if rt is None else [(code, -1, field, str(rt))]
    return None


# --------------------------------------------------------------------------- running

class ExpertCompiler:
    """Compiles a body with the local Expert (expert_env.py), offline."""

    def __init__(self, home, blank_hs3):
        import expert_env
        import prg_to_hs3
        self.env, self.p2h = expert_env, prg_to_hs3
        self.home = pathlib.Path(home).expanduser().resolve()
        expert_env.load_folder(self.home)
        self.blank = pathlib.Path(blank_hs3)
        self.header = hs3_source.read(self.blank.read_bytes())[0]
        self.projects = self.blank.parent.parent

    def __call__(self, name, body):
        d, t = self.projects / name, self.projects / (name + '.hs3')
        if t.exists():
            t.unlink()
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(self.blank.with_suffix(''), d,
                        ignore=shutil.ignore_patterns('hsupload', 'backup', 'transfer.log', 'project-transfer.xml'))
        t.write_bytes(hs3_source.write(self.header, hs3_source.rename_body(body, name + '.hs3'), name + '.hs3'))
        out = d.parent / (name + '.hst')
        if out.exists():
            out.unlink()
        for attempt in (1, 2):
            try:
                self.env.export_hst(self.home, str(t), str(out))
                break
            except Exception as exc:
                error = str(exc)[:1500]
                for f in (out, out.with_name(out.name + '.incomplete')):
                    if f.exists():
                        f.unlink()
                # An Expert project-check error is a result; a GUI step that failed is retried once.
                if 'Expert project check' in error or attempt == 2:
                    return {'ok': False, 'error': error, 'attempts': attempt}
        records = self.p2h.load_input(out)[0]
        out.unlink()
        return {'ok': True, 'rows': [self.p2h.prg_decode.split_record(l)[0] for l in records]}


def run(name, compiler, blank_body, version='4.4', only=None, tables=None, log=print):
    entry = LIBRARY[name]
    body = base_body(blank_body, entry['records'])
    t0 = time.time()
    base = compiler('exp_%s_base' % name, body)
    result = {'experiment': name, 'description': entry['description'], 'expert_version': version,
              'rules': entry['rules'], 'records': entry['records'], 'base_ok': base['ok'], 'variants': {}}
    if not base['ok']:
        result['base_error'] = base['error']
        log('base FAILED: %s' % base['error'][:200])
        return result
    for vname, v in entry['variants'].items():
        if only and vname != only:
            continue
        r = compiler('exp_%s_%s' % (name, vname), apply_ops(body, v['ops']))
        e = {'ops': [list(o) for o in v['ops']]}
        if not r['ok']:
            e.update({'verdict': 'not compiled', 'error': r['error'][:500]})
        else:
            changes = diff(base['rows'], r['rows'])
            exp = expectation(entry, vname, v, tables)
            if exp == []:                                  # expectation: the runtime does not change at all
                verdict, misses = ('confirmed', None) if not changes else ('contradicted', changes[:5])
            else:
                verdict, misses = judge(r['rows'], exp)
            e.update({'verdict': verdict, 'changes': changes})
            if misses:
                e['misses'] = misses
        result['variants'][vname] = e
        log('%-28s %s' % (vname, e['verdict']))
    result['seconds'] = round(time.time() - t0)
    return result


def store(result):
    RESULTS.mkdir(parents=True, exist_ok=True)
    p = RESULTS / ('%s-%s.json' % (result['experiment'], result['expert_version']))
    old = json.loads(p.read_text('utf-8')) if p.exists() else None
    if old and set(result['variants']) != set(LIBRARY[result['experiment']]['variants']):
        old['variants'].update(result['variants'])          # a partial run (--only) updates its variants
        result = old
    p.write_text(json.dumps(result, indent=1, ensure_ascii=False) + '\n', 'utf-8')
    return p


def evidence():
    """rule id -> {confirmed, contradicted, observed, not compiled} counts over the stored results."""
    out = {}
    for p in sorted(RESULTS.glob('*.json')) if RESULTS.is_dir() else []:
        r = json.loads(p.read_text('utf-8'))
        for rule in r['rules']:
            c = out.setdefault(rule, {'confirmed': 0, 'contradicted': 0, 'observed': 0, 'not compiled': 0,
                                      'results': []})
            for v in r['variants'].values():
                c[v['verdict']] = c.get(v['verdict'], 0) + 1
            c['results'].append(p.name)
    return out


def plan(profile):
    """learn_mapping.py candidates -> the experiments that test them. A candidate (runtime code and field explained
    by a source code and field) is covered when a library experiment varies that source field; the others need a new
    experiment before any rule may rely on them. Constant fields prove nothing and are skipped."""
    varied = {}
    for name, e in LIBRARY.items():
        for vname, v in e['variants'].items():
            for op in v['ops']:
                if op[0] == 'set':
                    varied.setdefault((op[1], op[3]), []).append('%s/%s' % (name, vname))
                elif op[0] == 'add':
                    varied.setdefault((op[1].split('|', 1)[0], None), []).append('%s/%s' % (name, vname))
    covered, uncovered = [], []
    for code, p in sorted(profile.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0):
        scode = p.get('source')
        for field, r in sorted((p.get('fields') or {}).items(), key=lambda kv: int(kv[0])):
            if not r or r.get('rule') == 'const':
                continue
            c = {'runtime': code, 'field': int(field), 'source': scode, 'source_field': r.get('source_field'),
                 'rule': r.get('rule'), 'share': r.get('share')}
            sf = r.get('source_field')
            sf = int(sf) if isinstance(sf, (int, str)) and str(sf).isdigit() else None
            exps = varied.get((scode, sf), [])
            (covered if exps else uncovered).append(dict(c, experiments=exps))
    return {'covered': covered, 'needs_experiment': uncovered}


# --------------------------------------------------------------------------- self-test

class FakeCompiler:
    """Stand-in compiler for the self-test: objects -> 4000 (type mapped with the 4.4 table), aliases -> 4002,
    archives -> 4100/4101; datatype codes without a table entry fail like an Expert error."""

    def __init__(self, table):
        self.table = table

    def __call__(self, name, body):
        rows, ga = [], {}
        n = 0
        for l in body:
            f = l.split('|')
            if f[0] in ('11001', '11002'):
                n += 1
                if int(f[3]) not in self.table:
                    return {'ok': False, 'error': 'invalid datatype'}
                ga[f[1]] = f[14]
                rows.append(['4000', str(n), '1' if f[0] == '11002' else '2', str(self.table[int(f[3])]),
                             '"%s"' % f[14], '"%s"' % f[4], '"%s"' % f[5], '"%s"' % f[6], '"%s"' % f[7],
                             '"%s"' % f[8].replace(',', '_')])
            elif f[0] == '11004':
                rows.append(['4002', f[2], '"%s"' % ga[f[3]]])
            elif f[0] == '16200':
                rows.append(['4100', '1', f[3], f[4], f[6], f[7]])
            elif f[0] == '16201':
                rows.append(['4101', '1', '"%s"' % f[3], '"0"', '1', '"%%0.%sf"' % f[5], '0'])
        return {'ok': True, 'rows': rows}


def run_self_test():
    import mapping_profiles
    tables = mapping_profiles.get('4.4')['tables']
    blank = ['1001|x', '10002|0|5', '11001|5|System\\Start|0|0|0|1|0||A|A|||1||0|0|0|0|0|0|0|0', '99999|x.hs3']
    comp = FakeCompiler(tables['object_datatype'])
    quiet = lambda *a: None
    checks = []
    r = run('datatypes', comp, blank, tables=tables, log=quiet)
    v = r['variants']
    checks += [('known datatype codes confirmed by the table', all(v['type_%d' % t]['verdict'] == 'confirmed'
                                                                  for t in tables['object_datatype'])),
               ('unknown datatype codes do not compile', v['type_11']['verdict'] == 'not compiled')]
    wrong = FakeCompiler(dict(tables['object_datatype'], **{}))
    wrong.table[8] = 15
    r = run('datatypes', wrong, blank, tables=tables, log=quiet, only='type_8')
    checks.append(('a wrong table entry is contradicted', r['variants']['type_8']['verdict'] == 'contradicted'
                   and r['variants']['type_8']['misses'][0]['found'] == '15'))
    r = run('alias', comp, blank, tables=tables, log=quiet)
    checks.append(('added record found as a new runtime row', r['variants']['add_alias']['verdict'] == 'confirmed'))
    r = run('archive', comp, blank, tables=tables, log=quiet)
    checks.append(('field change mapped to the runtime field', r['variants']['size']['verdict'] == 'confirmed'
                   and r['variants']['decimals']['verdict'] == 'confirmed'))
    r = run('external_object_fields', comp, blank, tables=tables, log=quiet, only='field_14')
    ch = r['variants']['field_14']['changes']
    checks.append(('no expectation: the difference is observed', r['variants']['field_14']['verdict'] == 'observed'
                   and ch == [{'code': '4000', 'row': 1, 'rows': 2, 'field': 4, 'base': '"1/2/3"', 'variant': '"1/2/4"'}]))
    body = base_body(blank[:2] + ['10006|0|<IP hier eingeben>|255.255.255.0'] + blank[2:],
                     ['11001|20001|a', '16200|1|x'])
    checks.append(('records added in code order', [l.split('|')[0] for l in body]
                   == ['1001', '10002', '10006', '11001', '11001', '16200', '99999']))
    checks.append(('the base gets a documentation IP address',
                   any(l.split('|')[:3] == ['10006', '0', '192.0.2.10'] for l in body)))
    pl = plan({'4000': {'source': '11001', 'fields': {'3': {'rule': 'same', 'source_field': 3},
                                                     '20': {'rule': 'same', 'source_field': 40},
                                                     '2': {'rule': 'const', 'value': '0'}}}})
    checks.append(('a learned candidate is matched to the experiment that varies its source field',
                   'datatypes/type_8' in pl['covered'][0]['experiments'] and len(pl['covered']) == 1
                   and pl['needs_experiment'][0]['source_field'] == 40))
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--self-test', action='store_true')
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('list')
    r = sub.add_parser('run')
    r.add_argument('name', choices=sorted(LIBRARY))
    r.add_argument('--blank', required=True, help='HS3 of a blank project created by this Expert version')
    r.add_argument('--home', required=True, help='expert_env.py environment folder')
    r.add_argument('--version', default='4.4')
    r.add_argument('--only', help='run one variant')
    sub.add_parser('evidence')
    pp = sub.add_parser('plan', help='which learn_mapping.py candidates the library tests')
    pp.add_argument('profile', help='learn_mapping.py output (JSON)')
    a = ap.parse_args(argv)
    if a.self_test:
        return run_self_test()
    if a.cmd == 'list':
        for k, e in LIBRARY.items():
            print('%-24s %2d variant(s)  rules: %-40s %s' % (k, len(e['variants']), ','.join(e['rules']), e['description']))
        return 0
    if a.cmd == 'run':
        import mapping_profiles
        tables = mapping_profiles.PROFILES.get(a.version, {}).get('tables')
        comp = ExpertCompiler(a.home, a.blank)
        res = run(a.name, comp, hs3_source.read(pathlib.Path(a.blank).read_bytes())[1], a.version, a.only, tables)
        print('stored', store(res))
        return 0
    if a.cmd == 'evidence':
        for rule, c in sorted(evidence().items()):
            print('%-28s confirmed %d, contradicted %d, observed %d, not compiled %d  (%s)'
                  % (rule, c['confirmed'], c['contradicted'], c['observed'], c['not compiled'], ', '.join(c['results'])))
        return 0
    if a.cmd == 'plan':
        data = json.loads(pathlib.Path(a.profile).read_text('utf-8'))
        res = plan(data.get('records', data))
        for c in res['covered']:
            print('covered    %s.%d <- %s.%s (%s)  %s' % (c['runtime'], c['field'], c['source'], c['source_field'],
                                                     c['rule'], ', '.join(c['experiments'][:4])))
        for c in res['needs_experiment']:
            print('no test    %s.%d <- %s.%s (%s)' % (c['runtime'], c['field'], c['source'], c['source_field'], c['rule']))
        print('%d candidate(s) covered by an experiment, %d need one' % (len(res['covered']), len(res['needs_experiment'])))
        return 0
    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
