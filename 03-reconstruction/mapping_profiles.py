#!/usr/bin/env python3
"""Version-specific runtime -> source mapping rules for the generator, with their evidence.

A profile holds everything that depends on the Expert version that compiled a project:
  * the tables the generator applies (datatype codes, command kinds, settings field copies, ...);
  * the rules: which runtime record families are rebuilt as which source records, how sure that is,
    the evidence, the versions it was measured on and the regression tests that cover it.

Evidence levels, strongest first:
  compiler_confirmed    a controlled recompilation: one source property changed at a time, the runtime
                        difference observed (FORMAT-NOTES.md, research log, experiments/);
  round_trip_confirmed  the family was rebuilt and recompiled to the same runtime records on at least one
                        real or vendor project, but not varied one property at a time;
  observed              a correlation seen in one or more compilations, not tested;
  hypothesis            proposed (e.g. by learn_mapping.py), not yet seen to hold.

The generator selects the profile from the version detection (versions.py); an input of a version without a
profile is a research case, not reconstructed with another version's rules. Only Expert 4.4 has a profile.

  python3 mapping_profiles.py [--version 4.4] [--markdown]    list the rules of a profile
  python3 mapping_profiles.py --self-test
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

STATUS = ('compiler_confirmed', 'round_trip_confirmed', 'observed', 'hypothesis')
REFERENCE_PROJECTS = ('one real Expert 4.4 installation (private; confirmed on its device)',
                      'the vendor sample project compiled by Expert 4.4')


class UnsupportedVersion(Exception):
    """The input was compiled by an Expert version without a verified profile: a research case."""

    def __init__(self, message, detection):
        super().__init__(message)
        self.detection = detection


def rule(rid, runtime, source, status, evidence, tests=(), notes='', versions=('4.4',)):
    if status not in STATUS:
        raise ValueError('rule %s: unknown status %s' % (rid, status))
    return {'id': rid, 'runtime': tuple(runtime), 'source': tuple(source), 'status': status, 'evidence': evidence,
            'versions': tuple(versions), 'tests': tuple(tests), 'notes': notes}


FN = 'FORMAT-NOTES.md'

RULES_44 = [
    # --- communication objects
    rule('objects.fields', ['4000'], ['11001', '11002'], 'round_trip_confirmed',
         'V5: all 682 ordinary object records equal the reference after recompilation; source column 15 -> runtime '
         '10 and 18 -> 13 compiler-confirmed (%s, Record families)' % FN,
         tests=['prg_to_hs3: generated project passes the ID check']),
    rule('objects.datatype', ['4000'], ['11001', '11002'], 'compiler_confirmed',
         'controlled compilations of each source datatype code (%s); codes 0-10, 13-15 again by experiments.py '
         '(datatypes, datatypes_value_range): 14 codes compile to one runtime code each' % FN,
         notes='source codes 11 and 12 are refused by Expert with every value range tried (open); the meaning of '
               'the seven codes found by experiment (model names unnamed_N) is not known, only their code; source '
               'codes without a runtime counterpart in the table are left out and reported'),
    rule('objects.value_list', ['4000'], ['11001', '11002'], 'round_trip_confirmed',
         'runtime field 9 "_" list <-> source field 8 "," list, both reference projects (%s)' % FN),
    rule('objects.remanent_key', ['4000'], ['11001', '11002'], 'compiler_confirmed',
         'V5: source column 19 enables, column 20 is the key in runtime field 19; 17 keys restored (%s, V4-V6)' % FN),
    rule('objects.system_roles', ['4000', '4005'], ['11001', '10002'], 'round_trip_confirmed',
         'V5: native system objects reused instead of 10 duplicates; identity checked by datatype, value fields and '
         'role (recon_checks). Status slots: 10002 rebuilt from 4005 by the table STATUS_SLOT_OF_4005, measured on '
         'the blank 4.4 project (every slot filled) and the vendor sample pair; experiments.py system_roles '
         '(swap_order, late_slots, slot_27: slot 27 is not compiled)',
         tests=['prg_to_hs3: system objects with equal fields and role matched',
                'prg_to_hs3: system object with other value fields is not taken as the template one']),
    rule('settings.calendar_14020', ['1072'], ['14020'], 'compiler_confirmed',
         'experiments.py calendar_14020: field 3 -> 1072 field 2, one 1072 record per 14020 record numbered in order; '
         'the name is not compiled', notes='meaning of the number (e.g. a holiday period) not known; neutral names'),
    rule('command_lists', ['8115', '8116', '8117'], ['14030', '14031', '14032'], 'compiler_confirmed',
         'experiments.py command_list: 14030 field 5 -> 8115 field 2, mode 1 + object (field 7) -> 8115 field 3, name '
         'not compiled; 14031 text -> 8116 field 3, position (field 6) -> 8116/8117 field 2; 14032 laid out as a '
         'logic command: operation 0 set value, 1 copy an object (8117 kind 1/2), value -> 8117 field 6',
         tests=['prg_to_hs3: command lists: 14030 with mode/object, texts by position, set and copy commands; '
                'unconfirmed kind reported'],
         notes='lists from 1,000,000,000 are QuadConfig\'s own; other command kinds (valueless, text) are reported'),
    rule('cameras', ['1040', '8024'], ['15000', '16100'], 'compiler_confirmed',
         'experiments.py cameras: 15000 key, host, path (trimmed), width, height, quality, interval copied; mode + 1; '
         'flag copied; field 8 not compiled; user and password compiled when field 13 is 1; 16100 keys, number, '
         'parameters and size copied, camera -> its runtime number; names not compiled',
         tests=['prg_to_hs3: cameras and camera archives rebuilt; IDs from the keys; mode one lower; user data flag; '
                'camera command resolved; archive on an unknown camera reported']),
    rule('ip_telegrams', ['8140', '8141', '8150', '8151', '8153'], ['22500', '22501', '22000', '22004'],
         'compiler_confirmed',
         'experiments.py ip_telegram and a Gira demo project: 22500 address and port copied, field 6 compiled + 1, '
         'fields 2, 3, 9 and the name not compiled, field 5 = 1 refused; 22501 type 2/3 -> runtime 1 with the text, '
         '4 -> 2 with "%.<decimals>f" and the object, 5 -> 3 "B", field 8 -> runtime field 5, type 1 not compiled; '
         '22000 port, network and mask copied, field 7 compiled + 1 (2 refused), field 6 = 1 adds 8153; 22004 type '
         '2 -> 1 text, 4 -> 4 object, fields 8-11 -> 5-8; the runtime number is the line position among header and '
         'part lines (demo project: each telegram followed by its parts)',
         tests=['prg_to_hs3: IP telegrams to send and receive rebuilt, each followed by its parts; commands and list '
                'entries resolved']),
    rule('diagrams', ['8090', '8091', '8092', '8093', '8094'], ['25201'], 'compiler_confirmed',
         'experiments.py diagram: one 25201 field per variant (78 variants); the vendor sample diagram is rebuilt '
         'field for field except its name; line 1 is complete, lines 2-6 compile only colour and flag; colours '
         'decimal BGR <-> hex RGB; fonts by index (6x10, 6x13 seen)',
         tests=['prg_to_hs3: diagram rebuilt from 8090-8094: archive, member, colours BGR, size, fonts, flags'],
         notes='runtime fields no source field changed are checked against their fixed value and reported'),
    rule('objects.ids', ['4000'], ['11001', '11002'], 'round_trip_confirmed',
         'Expert numbers objects in source file order; QuadClient tags reused as source IDs (TRANS_KO)',
         tests=['prg_to_hs3: preferred ID equal to a system ID: no duplicate, reported',
                'prg_to_hs3: an ID linked by the QuadClient is never allocated to another object']),
    rule('objects.unknown_runtime_fields', [], ['11001', '11002'], 'observed',
         'runtime fields 14-18 are empty or 0 in both reference projects; a value there is reported',
         notes='runtime 4000 fields without a source field; a check, so it does not lower the confidence of 4000'),
    rule('aliases', ['4002'], ['11004'], 'compiler_confirmed',
         'V3: 11004|0|owner|target compiles to 4002|owner|"group address" (%s)' % FN),
    # --- logic
    rule('logic.graph', ['6001', '6003', '6004'], ['20100', '20101', '20105', '20107', '20108', '20109', '20110',
                                                   '20111'], 'round_trip_confirmed',
         'V5: 32 ordinary instances with equal bindings and constants; both reference projects logic-isomorphic '
         'after recompilation (hst_audit)', notes='worksheet layout and names are not compiled; neutral layout'),
    rule('logic.input_flag', ['6003'], ['20105'], 'round_trip_confirmed', 'runtime 6003 field 3 <-> 20105 last field (%s)' % FN),
    rule('logic.commands', ['6005'], ['20110', '20200'], 'round_trip_confirmed',
         'command kinds 1, 2, 4, 5 from the vendor sample project; command-list structure confirmed in the Expert '
         'oracle (research log, command lists); kinds and operations again by experiments.py logic_commands; a '
         'text value (set_text) has source entry type 11; entry type 2 for a text is refused by the Expert check; '
         'archive targets (source target class 3 -> runtime 6005 class 5: \'<16200>|0|0\' kind 1 with the data '
         'archive number, \'<16300>|1|<16301>\' kind 2 with message archive and message number) by '
         'experiments.py logic_archive_commands and the vendor sample project; camera targets (source target class '
         '2 \'<16100>\' -> runtime class 5 kind 3 with the camera archive number) by experiments.py cameras; '
         'IP telegram (source type 11 \'0|<22500>|0\' -> runtime class 8 kind 5 with the telegram number) and list '
         '(source type 7 \'<19001>|0\' -> runtime class 2 kind 1 with the list number) by experiments.py ip_telegram '
         'and a Gira demo project',
         notes='other command kinds are reported, not guessed'),
    rule('logic.modules.installed', ['5001', '5002', '5003', '5004', '5012'], [], 'round_trip_confirmed',
         'logik.dat rows copied verbatim, HSL rows with the module ID inserted; equal on both reference projects '
         '(logic_library.check)'),
    rule('logic.modules.recovered', ['5001', '5002', '5003', '5004', '5012'], ['hs_logic/*.hsl'], 'hypothesis',
         'HSL rebuilt from the compiled definition; the control compilation was inconclusive',
         tests=['prg_to_hs3: rebuilt logic module marked as candidate']),
    rule('logic.generated_by_quadconfig', ['6001', '4000'], [], 'round_trip_confirmed',
         'runtime IDs >= 1,000,000,000 are rewritten by QuadConfig from the QuadClient project on every compile'),
    # --- lists, archives
    rule('lists', ['4010', '4011'], ['19001', '19002'], 'round_trip_confirmed', '%s, generator mappings; an entry '
         'that sends an IP telegram (19002 type 11, telegram in field 8 -> 4011 \'0|8|5|<number>\') by '
         'experiments.py ip_telegram' % FN),
    rule('archives.data', ['4100', '4101'], ['16200', '16201'], 'round_trip_confirmed',
         '16200 -> 4100 compiler-confirmed; members and number format round-trip (%s)' % FN),
    rule('archives.messages', ['4121', '4122'], ['16300', '16301'], 'round_trip_confirmed', '%s' % FN),
    rule('status_list', ['4110', '4111'], ['16400', '16401'], 'round_trip_confirmed',
         '%s; only when input and template have exactly one status list' % FN),
    # --- settings
    rule('settings.copies', ['4044', '4120', '8023', '8053', '8054', '8055', '8061', '8068', '8080', '8081', '8118',
                             '8121'], ['10009', '10016', '10020', '10014', '10019', '10015', '10017', '10018',
                                       '10027', '10026', '10037', '10035'], 'round_trip_confirmed',
         'field offsets measured on the vendor sample project, recompiled equal (%s)' % FN),
    rule('settings.texts', ['8122', '8073'], ['10038', '10023'], 'round_trip_confirmed',
         'language texts by position; refresh rates with fields 10/11 swapped (%s)' % FN),
    rule('network', ['8007', '4047'], ['10006'], 'compiler_confirmed', 'controlled recompilation (%s, settings)' % FN),
    rule('network.internet_access', ['8007'], ['10006'], 'observed',
         'runtime 3 <-> source 6 (router, permanent connection) in the reference projects; runtime 5 <-> source 7 '
         'in an independent vendor project compiled by Expert 4.4; other values are reported'),
    rule('settings.time_server', ['4048'], ['10010'], 'compiler_confirmed', '%s, settings' % FN),
    rule('settings.ip_interface', ['8119'], ['10031'], 'compiler_confirmed', '%s, settings' % FN),
    rule('settings.object_gateway', ['8180'], ['10044'], 'compiler_confirmed', 'V4 (%s); the address entries '
         '(runtime fields 2-16, five groups of three texts) from 10044 fields 10-12, 14-16, 18-20, 22-24, 26-28, in two '
         'independent vendor projects compiled by Expert 4.4' % FN),
    rule('settings.tk_ip_gateway', ['8220'], ['10047'], 'compiler_confirmed', '%s, settings' % FN),
    rule('settings.time_zone', ['8210'], ['10046'], 'compiler_confirmed', 'key looked up in tz.dat (%s)' % FN),
    rule('ip_requests', ['8130', '8131', '8132'], ['22700', '22701'], 'compiler_confirmed',
         'endpoint and segments (%s, settings); segment types round-trip' % FN,
         notes='endpoint layouts other than the observed one are reported'),
    # --- users, visualisation, QuadClient
    rule('hs_users', ['8005', '8006', '8013', '8010'], ['13001'], 'compiler_confirmed',
         'controlled compiles, one source field at a time (%s, users)' % FN,
         notes='two runtime permission flags have no known source field; Expert 4.13 exports the password apart '
               '(stammpw.dat, 8010)'),
    rule('design', ['8012', '8015', '8016', '8018', '8019', '8021', '8040', '8041', '8044', '8074', '8043', '8065'],
         ['10005', '17101', '17102', '17201', '17202', '17301', '17401', '17402', '17501', '17502'],
         'round_trip_confirmed', 'all 15 design families equal a hand-verified reconstruction (%s, design)' % FN),
    rule('visu_pages', ['8035', '8036', '8038', '8022'], ['18001', '18005', '18101'], 'round_trip_confirmed',
         'QuadClient visualisation pages (%s)' % FN, notes='image elements (8037) and actions other than '
         '"go to page" are not rebuilt'),
    rule('quadclient', ['OPT/QUAD/*'], ['quadconfig/project.xml'], 'round_trip_confirmed',
         'QuadConfig recompiles the rebuilt project to the same client files (QUADCONFIG-TEMPLATES.md)',
         notes='template parameters from the installed templates; user groups default to all when not compiled'),
]

TABLES_44 = {
    # Source datatype code -> runtime datatype code (controlled compilations).
    # 2, 5, 6, 7, 9, 14, 15: experiments/results/datatypes-4.4.json (one source field changed, nothing else).
    'object_datatype': {0: 1, 1: 2, 3: 4, 4: 10, 8: 14, 10: 22, 13: 16,
                        2: 3, 5: 11, 6: 12, 7: 13, 9: 15, 14: 9, 15: 5},
    # Model datatype (project_model.py) -> source datatype code; the runtime codes are in object_datatype.
    'model_datatype_to_source': {'bit': 0, 'percent8': 1, 'float16': 3, 'uint8': 4, 'uint31': 8, 'text14': 10,
                                 'dim4': 13,
                                 'unnamed_3': 2, 'unnamed_11': 5, 'unnamed_12': 6, 'unnamed_13': 7, 'unnamed_15': 9,
                                 'unnamed_9': 14, 'unnamed_5': 15},
    # Model command action -> source 20200 (operation, entry type).
    # set_text: runtime kind 1 with a quoted value; source entry type 11 (vendor sample project, 4 commands;
    # experiments.py logic_commands set_text).
    'model_command': {'set_value': ('0', '2'), 'copy_object': ('1', '2'), 'valueless_4': ('3', '4'),
                      'valueless_5': ('4', '4'), 'set_text': ('0', '11')},
    # Runtime 6005 command kind -> source 20200 (operation, entry type).
    'command_kind': {'1': ('0', '2'), '2': ('1', '2'), '4': ('3', '4'), '5': ('4', '4')},
    # Runtime settings record -> [(source record, first source field, first runtime field, number of fields)].
    'setting_copies': {
        '4044': [('10009', 2, 1, 4)], '4120': [('10016', 2, 1, 10)], '8023': [('10020', 2, 1, 2)],
        '8053': [('10014', 2, 1, 1), ('10019', 2, 2, 18)], '8054': [('10015', 2, 1, 4)],
        '8055': [('10017', 2, 1, 3)], '8061': [('10018', 2, 1, 23)], '8068': [('10018', 25, 1, 11)],
        '8080': [('10027', 2, 1, 6)], '8081': [('10026', 2, 1, 7)], '8118': [('10037', 5, 1, 2)],
        '8121': [('10035', 5, 1, 3)],
    },
    # Runtime 8007 internet access mode -> source 10006 field 4 (only one value observed).
    'internet_access': {3: 6, 5: 7},
    # Runtime 8005 field -> source 13001 field (controlled compiles, one source field changed at a time).
    'user_fields': {5: 6, 6: 7, 7: 8, 8: 9, 9: 10, 10: 11, 11: 12, 12: 13, 13: 14, 14: 15, 15: 16,
                    16: 23, 17: 24, 19: 26, 20: 27, 21: 28, 22: 29, 23: 22, 24: 21},
    # (model segment direction, runtime kind) -> source 22701 segment type.
    'model_ip_segment': {('send', '1'): '2', ('receive', '1'): '2', ('receive', '2'): '0'},
    # (runtime segment record, runtime kind) -> source 22701 segment type.
    'ip_segment_type': {('8131', '1'): '2', ('8132', '1'): '2', ('8132', '2'): '0'},
}

# Runtime record families the generator does not rebuild: what they are and what leaving them out means.
# impact: none (Expert writes it again on export), setting (the template's value is kept; the audit shows whether
# it equals the original), function (a feature of the original is missing), unknown.
CATALOGUE_44 = {
    '1005': ('compile time stamp', 'none'),
    '8001': ('index of the embedded files', 'none'),
    '4049': ('debug page setting', 'setting'),
    '4070': ('status page setting', 'setting'),
    '8059': ('setting (paired with 8062)', 'setting'),
    '8062': ('bus monitor page setting', 'setting'),
    '8120': ('setting', 'setting'),
    '8160': ('setting (three texts)', 'setting'),
    '8301': ('setting (one flag)', 'setting'),
    '8014': ('HomeServer menu visualisation', 'function'),
    '8017': ('HomeServer menu visualisation', 'function'),
    '8020': ('HomeServer menu visualisation: element commands', 'function'),
    '8021': ('HomeServer menu visualisation (seen with 8014, 8017 and 8020; layout not decoded)', 'function'),
    '8037': ('image elements on visualisation pages', 'function'),
}

PROFILES = {
    '4.4': {'version': '4.4', 'firmware': '145', 'verified': True, 'rules': RULES_44, 'tables': TABLES_44,
            'catalogue': CATALOGUE_44, 'reference_projects': REFERENCE_PROJECTS},
}


def get(version='4.4'):
    return PROFILES[version]


def select(detection):
    """The profile for a versions.detect() result: binding. Raises UnsupportedVersion when no verified profile
    fits (firmware unknown to every profile, or the record layout of no profile)."""
    if detection.get('verified_profile'):
        fw = detection.get('firmware')
        for v, p in PROFILES.items():
            if p.get('verified') and (fw is None or p.get('firmware') == fw):
                return p
    raise UnsupportedVersion('no verified mapping profile for this input (firmware %s, recommended Expert %s)'
                             % (detection.get('firmware'), detection.get('recommended')), detection)


def rules_for(profile, runtime_code):
    return [r for r in profile['rules'] if runtime_code in r['runtime']]


def weakest(statuses):
    statuses = [s for s in statuses if s]
    return max(statuses, key=STATUS.index) if statuses else None


def check_profile(profile, self_test_names=()):
    """Consistency problems of a profile: unknown statuses, duplicate IDs, tests that do not exist."""
    problems = []
    seen = set()
    for r in profile['rules']:
        if r['id'] in seen:
            problems.append('duplicate rule id %s' % r['id'])
        seen.add(r['id'])
        if r['status'] not in STATUS:
            problems.append('rule %s: status %s' % (r['id'], r['status']))
        if profile['version'] not in r['versions']:
            problems.append('rule %s does not name version %s' % (r['id'], profile['version']))
        for t in r['tests']:
            if self_test_names and t not in self_test_names:
                problems.append('rule %s: test %r not found' % (r['id'], t))
    return problems


def experiment_evidence():
    """Per rule, the verdicts of the stored native experiments (experiments.py)."""
    import experiments
    return experiments.evidence()


def markdown(profile):
    exp = experiment_evidence()
    out = ['| Rule | Runtime | Source | Status | Experiments | Evidence | Tests |',
           '| --- | --- | --- | --- | --- | --- | --- |']
    for r in profile['rules']:
        e = exp.get(r['id'])
        ev = ('%d confirmed, %d contradicted, %d observed' % (e['confirmed'], e['contradicted'], e['observed'])
              if e else '-')
        out.append('| %s | %s | %s | %s | %s | %s | %d |' % (r['id'], ', '.join(r['runtime']),
                                                          ', '.join(r['source']) or '-', r['status'], ev,
                                                          r['evidence'].replace('|', '/'), len(r['tests'])))
    return '\n'.join(out)


def run_self_test():
    p = get('4.4')
    import project_model
    t = p['tables']
    composed = {project_model.DATATYPES_44[rt]: src for src, rt in t['object_datatype'].items()}
    checks = [('4.4 profile is consistent', check_profile(p) == []),
              ('model datatypes agree with the runtime datatype table', composed == t['model_datatype_to_source']),
              ('model commands agree with the runtime command table', {project_model.COMMANDS_44[k]: v for k, v in
                                                                        t['command_kind'].items()}
               == {k: v for k, v in t['model_command'].items() if k != 'set_text'}),
              ('every rule names evidence', all(r['evidence'] for r in p['rules'])),
              ('weakest status', weakest(['compiler_confirmed', 'observed', None]) == 'observed')]
    try:
        select({'verified_profile': False, 'firmware': '999', 'recommended': '4.13'})
        checks.append(('unverified version refused', False))
    except UnsupportedVersion as exc:
        checks.append(('unverified version refused', exc.detection['firmware'] == '999'))
    checks += [('verified 4.4 selected', select({'verified_profile': True, 'firmware': '145'})['version'] == '4.4'),
               ('4.4 selected from the layout without firmware', select({'verified_profile': True, 'firmware': None})
                ['version'] == '4.4'),
               ('rules for a runtime family', [r['id'] for r in rules_for(p, '4002')] == ['aliases'])]
    try:
        rule('x', [], [], 'probably', 'none')
        checks.append(('unknown status refused', False))
    except ValueError:
        checks.append(('unknown status refused', True))
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--version', default='4.4')
    ap.add_argument('--markdown', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return run_self_test()
    p = get(a.version)
    if a.markdown:
        print(markdown(p))
        return 0
    counts = {}
    for r in p['rules']:
        counts[r['status']] = counts.get(r['status'], 0) + 1
        print('%-34s %-22s %s <- %s' % (r['id'], r['status'], ','.join(r['runtime']), ','.join(r['source']) or '-'))
    print(', '.join('%s %d' % (s, counts.get(s, 0)) for s in STATUS))
    return 0


if __name__ == '__main__':
    sys.exit(main())
