#!/usr/bin/env python3
"""Convert a Gira HS/FS Expert 4.x project (.hs3 and its folder) into an Expert 4.13 project (.hs4). Experimental.

Gira's documented route is "Projekt archivieren" in the old Expert and "Projekt importieren" in the new one. This
tool does the same offline, without either Expert, from rules measured with Expert 4.13 as the judge (see the
README). It takes from a blank project made by the target Expert 4.13 (`--blank`; by default the built-in defaults in
blank413.json, measured from one): its 99999 line, its system objects
and its default settings are the reference. Vendor content stays on your machine; nothing is sent anywhere.

Rules, each reported with what it changed:
- container: header and sections of .hs3 -> 99999 line first and an MD5 signature line (hs4_source.py);
- system objects (11001, ID below 1000): Expert 4.4 names their role with tags in fields 9-11, Expert 4.13 by ID
  with those fields empty; the tags are cleared. System objects the blank project has and the project lacks are
  added. 4.4 system objects 4.13 no longer has are kept as they are and reported;
- communication objects (11001/11002) of a project made before endpoints existed: fields 9-13 as Expert's own
  import writes them (endpoint ID = group address, no description or tags, read/write 1); a text in field 11 is
  reported;
- settings records (ID 0) that 4.13 extended get the blank project's values for the new fields; status slots
  (10002) that 4.13 no longer has are set to 0, as its own import does;
- device type (99997 field 5, empty in 4.4): the blank project's value;
- the project folder is copied; QuadClient templates and plug-ins of the project that the target Expert has not
  installed are reported, and with --quad-import added to its quad folder (as "QuadClient Import" does);
- update check (project_update.py, read only): the project's logic modules, QuadClient package versions and design
  against Expert 4.13's, with step 03's dependency catalogue as the reference; changed modules are checked link by
  link with --expert;
- logic modules (--expert: Expert 4.13's program folder, or its installer as downloaded, unpacked and never run):
  the blocks are carried over to Expert 4.13's module definitions (logic_update.py: links and constants follow
  renumbered ports, inputs whose default changed keep the old one as a constant) and the project folder's
  hs_dat/logik.dat becomes Expert 4.13's, when every block can be carried over; else nothing changes and the
  blocking modules are reported (--keep-logic always keeps the old modules, as Expert 4.13's own import does);
- QuadClient functions (quad_update.py, with the target's quad folder): every function of quadconfig/project.xml is
  checked against the template it was made with (qc_hst, else --source-expert or that Expert installed) and the
  target's; values that would hide a linked slot in the newer template are carried over (yes/no -> choice, old
  defaults of slot-deciding parameters, renamed parameters, renumbered variants), lost links are problems
  (--keep-quad leaves project.xml as it is).

The rules were measured on Expert 4.4 projects. They are written for any older version: settings records keep
their fields and get the blank project's values for the fields they lack, whatever their length. Converted offline
without error: a project in the format Expert 2.8 saved (Gira's sample project, as shipped with Expert 4.4) and
Expert 4.4 projects. Other versions are converted with a note in the report and are not verified.

The result is a project to open, check and export in Expert 4.13; it is not validated until that Expert's check
and the step 04 audit have been done.
"""
import argparse
import datetime
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / '03-reconstruction'))
sys.path.insert(0, str(HERE.parent / 'gui'))
import hs4_source  # noqa: E402
import hs3_source  # noqa: E402  (step 03: .hs3 reader)
import project_update  # noqa: E402
import logic_update  # noqa: E402
import quad_update  # noqa: E402
import quad_format  # noqa: E402

VERSION = '0.2.0'
SYSTEM_ID_LIMIT = 1000          # Expert's system objects use IDs below 1000 (4.4: 5-40, 4.13: 5-51)
# Source families of Expert 4.4 found neither in a blank Expert 4.13 project nor in its vendor sample (measured)
FAMILIES_4_4_ONLY = {'10008': 'setting', '10020': 'setting (compiled into 8023 by 4.4, not compiled by 4.13)',
                     '10036': 'setting', '10041': 'setting', '12001': 'unknown', '12101': 'unknown',
                     '25201': 'diagram'}
SYSTEM_TAIL_4_13 = ('', '', '', '1', '1')   # fields 9-13 of every 14-field system object of Expert 4.13
DEVICE_TYPE = ('99997', 5)      # empty (0) in every 4.4 project seen; 4.13 reports "Kein gültiger Geräte-Typ"
# Expert 4.13 projects keep the QuadClient templates and plug-ins in the installation's quad folder, not in the
# project folder (4.4: qc_hst, qc_hsp, qc_hsm in the project)
QUAD_PACKAGES = (('qc_hst', 'templates'), ('qc_hsp', 'plugins'))


class ConvertError(RuntimeError):
    pass


def f(line):
    return line.split('|')


def is_system_object(r):
    """An Expert system object as Expert 4.4 and 4.13 save it: 11001 with 14 fields and an ID below 1000.
    Ordinary internal objects have 21 to 24 fields, whatever their ID."""
    return r[0] == '11001' and len(r) == 14 and r[1].isdigit() and int(r[1]) < SYSTEM_ID_LIMIT


def is_blank_system_object(r):
    """A blank project holds only system objects: every 11001 below ID 1000 (4.13 saves one, the certificate
    days object, with 23 fields)."""
    return r[0] == '11001' and len(r) > 13 and r[1].isdigit() and int(r[1]) < SYSTEM_ID_LIMIT


# Settings record 10001, fields 13 and 14: Expert 4.13's password policy. A project made before Expert 4.5 has no such
# fields; the blank 4.13 project has 1|0 (the 4.5+ password rules). 0|1 is the project setting "Passwortsicherheit"
# that Expert 4.13 offers only for projects made before 4.5: the project's existing HomeServer and QuadClient
# passwords stay valid. Measured with Expert 4.13: only this pair (each flag alone does nothing) removes the password
# errors of its check, and an export with it differs from one with strong passwords only in the password table.
PASSWORD_POLICY = ('10001', 13)
PASSWORD_POLICY_OLD_RULES = ('0', '1')


# Network settings 10006. Field 4: Expert 4.4 "Internetzugang" (0 none, 1/3 ISDN on request/permanent with the device
# portal, 2/4 the same with DynDNS.org, 5/6 router on request/keep the connection, with the portal, 7 dedicated line);
# Expert 4.13 "Portal" (0 no connection to the portal, 1 keep the connection, 2 only on request; its lang.xml).
# Measured with Expert 4.13: runtime 8007 field 0 = 100 + this value, and the device portal (4047) is compiled only
# for 1 and 2. Field 34, new in 4.13: 1 = DHCP (runtime 8007 holds "dhcp;" instead of the addresses); the blank project
# has 1, Expert 4.4 had no DHCP.
# Communication objects (11001 internal, 11002 KNX), fields 9-13. Expert 4.4 holds an internal identifier
# (COBJ<id>) in fields 9 and 10, a text in field 11 and nothing in field 12. From Expert 4.11 they are the HTTP
# endpoint of the object: 9 endpoint ID, 10 endpoint description, 11 endpoint tags, 12 and 13 the user groups that may
# read and write it through endpoints. Expert 4.13 compiles 9 and 10 (runtime 4000 fields 14 and 16). Measured on
# Gira's own route (archive in 4.4, "Projekt importieren" in 4.11, then in 4.13), on every object of two projects:
# the import writes the group address with "_" for "/" as endpoint ID of a KNX object, no endpoint ID for an
# internal object, empties fields 10 and 11 and writes 1 in fields 12 and 13, the values a new object gets in 4.13.
# A record whose field 12 is already set comes from Expert 4.11 or later and is kept as it is.
OBJECT_CODES = ('11001', '11002')
ENDPOINT = 9                    # fields 9-13
GROUP_ADDRESS = 14              # 11002 field 14
# Settings record 10002 holds the system object of each status slot. Expert 4.13 no longer has these slots: they
# are 0 in its blank project and in its vendor sample, and its import of a 4.4 archive sets them to 0 (measured).
STATUS_SLOTS = '10002'
STATUS_SLOTS_DROPPED_4_13 = (4, 7, 8, 11, 12, 17, 18, 29, 41)

NETWORK = '10006'
NETWORK_ACCESS = 4
NETWORK_DHCP = 34
PORTAL_4_13 = {'0': '0', '1': '2', '3': '1', '5': '2', '6': '1', '2': '0', '4': '0', '7': '0'}


def network_settings(r, old_len, report):
    """Carry 4.4 network settings (10006) over to Expert 4.13's meaning of fields 4 and 34; r is already padded."""
    if old_len > NETWORK_DHCP or len(r) <= NETWORK_DHCP:
        return r
    old = r[NETWORK_ACCESS]
    new = PORTAL_4_13.get(old)
    r[NETWORK_DHCP] = '0'
    note = {'internet_access_4_4': old, 'portal_4_13': new if new is not None else old, 'dhcp': 'off'}
    if new is None:
        report['problems'].append('network settings: internet access %r of Expert 4.4 is unknown; set "Portal" in the '
                                  'project settings of Expert 4.13' % old)
    else:
        r[NETWORK_ACCESS] = new
        if old in ('1', '3'):
            report['needs_review'].append({'what': 'network settings: Expert 4.13 has no ISDN connection; the device '
                                                   'portal connection (%s) now goes through the network'
                                                   % ('kept' if new == '1' else 'on request')})
        elif old in ('2', '4'):
            report['needs_review'].append({'what': 'network settings: Expert 4.13 offers no ISDN connection with '
                                                   'DynDNS.org; "Portal" is set to no connection'})
        elif old == '7':
            report['assumptions'].append('network settings: the dedicated line (Standleitung) of Expert 4.4 used no '
                                         'device portal; "Portal" is set to no connection')
    report['assumptions'].append('network settings: fixed IP address as in Expert 4.4 (DHCP, new in 4.13, off); '
                                 'internet access %s of Expert 4.4 is "Portal" %s in Expert 4.13 (0 none, 1 keep the '
                                 'connection, 2 only on request)' % (old, note['portal_4_13']))
    report['network'] = note
    return r


def endpoint_fields(r, state):
    """Fields 9-13 of an ordinary communication object of a project made before endpoints existed, as Expert's
    own import writes them (see OBJECT_CODES)."""
    if r[0] not in OBJECT_CODES or len(r) <= GROUP_ADDRESS or r[ENDPOINT + 3] != '':
        return r
    ga = r[GROUP_ADDRESS] if r[0] == '11002' else ''
    if r[ENDPOINT + 2]:
        state['texts_dropped'].append({'id': r[1], 'name': r[2]})
    r = list(r)
    r[ENDPOINT:ENDPOINT + 5] = [ga.replace('/', '_'), '', '', '1', '1']
    state['objects'] += 1
    state['endpoint_ids'] += bool(ga)
    return r


def status_slots(r, blank_settings, cleared):
    """Clear the status slots of 10002 that Expert 4.13 no longer has (only where its blank project has 0)."""
    ref = blank_settings.get(STATUS_SLOTS)
    for i in STATUS_SLOTS_DROPPED_4_13:
        if i < len(r) and r[i] not in ('', '0') and ref and i < len(ref) and ref[i] in ('', '0'):
            cleared.append({'slot': i, 'object': r[i]})
            r[i] = '0'
    return r


def convert_records(body, blank_body, report, new_password_rules=False):
    """Return the converted body lines of a 4.4 project, with every change recorded in report."""
    blank = [f(l) for l in blank_body]
    blank_sys = {r[1]: r for r in blank if is_blank_system_object(r)}
    blank_settings = {}
    for r in blank:
        if len(r) > 1 and r[1] == '0':
            blank_settings.setdefault(r[0], r)
    blank_codes = {r[0] for r in blank}

    out, own_sys = [], {}
    padded, cleared, kept_old, renamed, slots = {}, [], [], [], []
    endpoints = {'objects': 0, 'endpoint_ids': 0, 'texts_dropped': []}
    for line in body:
        r = f(line)
        if r[0] == '99999':
            continue            # the .hs4 file's own 99999 line (from the blank project) takes its place
        if is_system_object(r):
            own_sys[r[1]] = r
            ref = blank_sys.get(r[1])
            if ref is None:
                # no 4.13 counterpart: kept as an object, with the empty tags 4.13 expects ("Ungültige Tags
                # (Endpunkt)" otherwise)
                kept_old.append({'id': r[1], 'name': r[2]})
                if any(r[9:12]):
                    cleared.append(r[1])
                r = r[:9] + list(SYSTEM_TAIL_4_13)
            else:
                if any(r[9:12]):
                    cleared.append(r[1])
                # Expert 4.13's layout of a system object, with the project's own fields up to 8
                r = r[:9] + ref[9:]
                if r[2] != ref[2]:
                    renamed.append({'id': r[1], 'project': r[2], 'expert_4_13': ref[2]})
        elif len(r) > 1 and r[1] == '0' and r[0] in blank_settings and len(blank_settings[r[0]]) > len(r):
            ref = blank_settings[r[0]]
            old_len = len(r)
            r = r + ref[len(r):]
            at = PASSWORD_POLICY[1]
            if r[0] == PASSWORD_POLICY[0] and old_len <= at and len(r) > at + 1:
                if new_password_rules:
                    report['password_policy'] = 'Expert 4.13 rules (option --new-password-rules)'
                else:
                    r[at:at + 2] = PASSWORD_POLICY_OLD_RULES
                    report['password_policy'] = 'project passwords kept (Passwortsicherheit)'
                    report['assumptions'].append(
                        'project made before Expert 4.5: the setting "Passwortsicherheit" (10001 fields 13/14 = 0/1) '
                        'is switched on, so the existing HomeServer and QuadClient passwords stay valid in Expert '
                        '4.13 (a weak one is shown as a warning); switch it off in the project settings to enforce '
                        'the 4.13 password rules')
            if r[0] == NETWORK:
                r = network_settings(r, old_len, report)
            padded[r[0]] = {'fields': '%d -> %d' % (old_len, len(ref)), 'added': r[old_len:]}
        else:
            r = endpoint_fields(r, endpoints)
        if r[0] == STATUS_SLOTS and len(r) > 1 and r[1] == '0':
            r = status_slots(r, blank_settings, slots)
        if r[0] == DEVICE_TYPE[0] and len(r) > DEVICE_TYPE[1] and r[DEVICE_TYPE[1]] in ('', '0'):
            ref = blank_settings.get(DEVICE_TYPE[0])
            if ref and len(ref) > DEVICE_TYPE[1] and ref[DEVICE_TYPE[1]] not in ('', '0'):
                report['assumptions'].append(
                    'device type (99997 field 5) set to %s, the value of the blank Expert 4.13 project; check it in '
                    'the project settings' % ref[DEVICE_TYPE[1]])
                r[DEVICE_TYPE[1]] = ref[DEVICE_TYPE[1]]
        out.append('|'.join(r))

    # system objects of Expert 4.13 that the project lacks, after its last system object
    used_ids = {r[1] for r in map(f, out) if len(r) > 1}
    add = [blank_sys[k] for k in sorted(blank_sys, key=int) if k not in own_sys]
    blocked = [r[1] for r in add if r[1] in used_ids]
    add = [r for r in add if r[1] not in used_ids]
    if add:
        positions = [i for i, l in enumerate(out) if is_system_object(f(l))]
        at = positions[-1] + 1 if positions else next((i for i, l in enumerate(out) if l.startswith('11001|')),
                                                      len(out))
        out[at:at] = ['|'.join(r) for r in add]

    own_codes = {l.split('|', 1)[0] for l in body}
    report['users'] = sum(1 for l in out if l.startswith('13001|'))
    report['changes'] = {
        'system_object_tags_cleared': len(cleared),
        'system_objects_added': [{'id': r[1], 'name': r[2]} for r in add],
        'settings_extended': padded,
        'object_endpoints': {'objects': endpoints['objects'], 'endpoint_ids_from_group_address':
                             endpoints['endpoint_ids'], 'texts_dropped': len(endpoints['texts_dropped'])},
        'status_slots_cleared': slots,
    }
    if endpoints['objects']:
        report['assumptions'].append(
            'communication objects (%d): fields 9-13 are the HTTP endpoint of an object from Expert 4.11; as Expert\'s '
            'own import does, the endpoint ID is the group address (%d KNX objects; none for internal objects), the '
            'description and tags are empty and read/write through endpoints is set to 1, the value of a new object'
            % (endpoints['objects'], endpoints['endpoint_ids']))
    if endpoints['texts_dropped']:
        report['needs_review'].append({
            'what': 'communication objects with a text in field 11 in Expert 4.4: from Expert 4.11 that field holds '
                    'endpoint tags, and Expert\'s own import drops the text; dropped here too',
            'objects': endpoints['texts_dropped']})
    if slots:
        report['assumptions'].append('%d status slot(s) of settings record 10002 that Expert 4.13 no longer has are '
                                     'set to 0, as its own import does (slots %s)'
                                     % (len(slots), ', '.join(str(c['slot']) for c in slots)))
    if blocked:
        report['problems'].append('system object ID(s) %s of Expert 4.13 are used by other records of the project; '
                                  'not added' % ', '.join(blocked))
    if kept_old:
        report['needs_review'].append({
            'what': 'system objects of Expert 4.4 that Expert 4.13 no longer has (kept, with their tags cleared; '
                    'they have no system function in 4.13)', 'objects': kept_old})
    if renamed:
        report['needs_review'].append({
            'what': 'system objects whose name differs from the Expert 4.13 object with the same ID; 4.13 names '
                    'some objects differently, and objects 37 and 38 swap their names (serial number / project ID). '
                    'Check every use of these objects', 'objects': renamed})
    old = sorted(own_codes & set(FAMILIES_4_4_ONLY), key=int)
    new_only = sorted(blank_codes - own_codes - {'99999'}, key=lambda c: int(c) if c.isdigit() else 0)
    report['record_families'] = {
        # kept: Expert 4.13 opened projects holding them without a message; 10020 is not compiled by 4.13
        'expert_4_4_only': {c: FAMILIES_4_4_ONLY[c] for c in old},
        # not added: settings of the blank project the input does not have; Expert 4.13 writes them on saving
        'blank_only_not_added': new_only,
    }
    return out


def quad_used(project_dir):
    """The template and plug-in files the QuadClient configuration uses: <tpl>.hst for every function (device tpl),
    <parent>.hsp for every plug-in. None without quadconfig/project.xml (then every file in the folder counts)."""
    xml = project_dir / 'quadconfig' / 'project.xml'
    if not xml.is_file():
        return None
    text = xml.read_bytes()
    used = {m.decode('latin-1').lower() + '.hst' for m in re.findall(rb'<device\b[^>]*?\stpl="([^"]+)"', text)}
    used |= {m.decode('latin-1').lower() + '.hsp' for m in re.findall(rb'<plugin\b[^>]*?\sparent="([^"]+)"', text)}
    return used


def quad_packages(project_dir, quad, do_import, report):
    """QuadClient templates and plug-ins the project holds, against the target Expert's quad folder."""
    found = {}
    for sub, kind in QUAD_PACKAGES:
        folder = project_dir / sub
        if folder.is_dir():
            found[kind] = sorted(p for p in folder.iterdir() if p.is_file())
    hsm = project_dir / 'qc_hsm'
    if hsm.is_dir() and any(hsm.iterdir()):
        report['needs_review'].append({'what': 'symbol packages (qc_hsm) of the project: import them with Expert '
                                               '4.13\'s "QuadClient Import" if the QuadClient uses their symbols',
                                       'files': sorted(p.name for p in hsm.iterdir())})
    if not found:
        return
    used = quad_used(project_dir)
    state = {'installed': [], 'missing': [], 'added': [], 'unused': []}
    for kind, files in found.items():
        for p in files:
            if used is not None and p.name.lower() not in used:
                state['unused'].append(p.name)          # in the folder, but no function or plug-in uses it
                continue
            if quad is None:
                state['missing'].append(p.name)
                continue
            src = quad / kind / 'src' / p.name
            if src.exists():
                state['installed'].append(p.name)
            elif do_import:
                data = quad / kind / 'data' / p.stem
                if data.exists():
                    raise ConvertError('%s exists without %s; not touched' % (data, src))
                if not src.parent.is_dir():
                    raise ConvertError('%s is not an Expert 4.13 quad folder (%s missing)' % (quad, src.parent))
                with zipfile.ZipFile(p) as z:
                    root = data.resolve()
                    for info in z.infolist():
                        target = (root / info.filename).resolve()
                        if root not in target.parents:
                            raise ConvertError('unsafe member name in %s: %r' % (p.name, info.filename))
                    data.mkdir(parents=True)
                    z.extractall(data)
                shutil.copyfile(p, src)
                state['added'].append(p.name)
            else:
                state['missing'].append(p.name)
    report['quadclient_packages'] = state
    if state['missing']:
        how = ('run again with --quad-import, or import them with Expert 4.13\'s "QuadClient Import"' if quad else
               'give --quad with the Expert 4.13 quad folder to compare, or import them with "QuadClient Import"')
        report['problems'].append('%d QuadClient template(s)/plug-in(s) of the project are not installed in Expert '
                                  '4.13 (%s); without them Expert 4.13 reports "Die Funktionsvorlage ... wurde nicht '
                                  'gefunden" and does not open the project' % (len(state['missing']), how))


def update_check(body, project_dir, report, version, expert, quad, catalogue):
    """What changes for the project's logic modules, QuadClient packages and design in Expert 4.13, with the
    dependency catalogue as the reference (project_update.py); its problems and review items join the report."""
    try:
        cat = project_update.catalogue_lookup.load() if catalogue == 'default' else \
            project_update.catalogue_lookup.load(catalogue) if catalogue else None
    except (OSError, ValueError) as e:
        raise ConvertError('catalogue: %s' % e)
    upd = project_update.analyse(body, project_dir, cat, expert=expert, quad=quad, source_hint=version)
    report['update'] = upd
    report['problems'] += upd['problems']
    report['needs_review'] += upd['needs_review']
    src = upd.get('source_expert') or {}
    if src.get('from') == 'catalogue' and version and src['best'] != project_update.catalogue_lookup._short(
            project_update.catalogue_lookup.version_key(version) or ''):
        report['assumptions'].append('the project\'s logic modules and QuadClient packages are those of Expert %s '
                                     '(catalogue: %d of %d); its header names Expert %s'
                                     % (src['best'], src['covered'], src['total'], version))


def expert_folder(path, report):
    """--expert: Expert 4.13's program folder, an installer unpacked with expert_unpack.py, or the installer as
    downloaded from Gira (its ZIP or setup .exe), which is unpacked into Data/Expert first. The installer is never
    run. Returns the program folder."""
    p = pathlib.Path(path)
    if p.is_file():
        import expert_unpack
        try:
            p = expert_unpack.unpack(p, expert_unpack.default_dest())
        except (expert_unpack.UnpackError, OSError, subprocess.SubprocessError) as e:
            raise ConvertError('Expert installer %s: %s' % (path, e))
        report['assumptions'].append('Expert taken from the installer %s (unpacked, never run)' % p.name)
    if not (p / 'dat' / 'logik.dat').is_file():
        raise ConvertError('%s is not an Expert program folder or installer (dat/logik.dat not found)' % path)
    version = expert_version(p)
    report['expert'] = {'folder': p.name, 'version': version}
    if version != '4.13':
        report['assumptions'].append('--expert names Expert %s, not 4.13: its logic modules and QuadClient '
                                     'packages are the reference' % (version or '(version unknown)'))
    return p


def expert_version(folder):
    """'4.13': from the mark expert_unpack.py leaves, the program's version resource, else the folder name."""
    folder = pathlib.Path(folder)
    mark = folder / '.unpacked'
    text = mark.read_text('utf-8', 'replace') if mark.is_file() else ''
    m = re.search(r'(\d+\.\d+)\s*$', text.strip()) or None
    if not m and (folder / 'experte.exe').is_file():
        try:
            import gui_core
            v = gui_core.exe_version(folder / 'experte.exe')
            m = re.match(r'(\d+\.\d+)', v) if v and not v.startswith('0.') else None
        except Exception:               # the version resource is a convenience; the folder name is the fallback
            m = None
    m = m or re.search(r'(\d+\.\d+)\s*$', folder.name)
    return m.group(1) if m else None


def logic_conversion(new_body, expert, report, keep=False):
    """With --expert: carry the project's logic over to Expert 4.13's module definitions. When the update check
    planned every block of every changed module (logic_update.py: no link on a port that no longer exists), the
    blocks are converted (links and constants moved to renumbered ports, old defaults kept as constants) and the
    project folder gets Expert 4.13's dat/logik.dat as hs_dat/logik.dat, the file a project made in Expert 4.13
    holds. Otherwise nothing changes and the project keeps its own definitions, as Expert 4.13's own "Projekt
    importieren" does; the report names the modules that stood in the way. hs_logic (the project's own modules) is
    never touched; hs_dat/logstruc.txt is kept, Expert 4.13 writes its own when it saves the project. Returns the
    body to write; the file is copied by copy_logic_definitions."""
    if not expert:
        return new_body
    src = pathlib.Path(expert) / 'dat' / 'logik.dat'
    state = {'file': 'hs_dat/logik.dat', 'replaced': False, 'source': str(src)}
    report['logic_definitions'] = state
    if keep:
        state['why'] = 'kept on request (--keep-logic)'
        return new_body
    modules = (report.get('update') or {}).get('logic_modules', [])
    stop = [m['module'] for m in modules if m['state'] not in ('unchanged', 'project_module')
            and not (m['state'] == 'changed' and 'plan' in m and m.get('links') == [])]
    if stop:
        state['why'] = 'kept: logic module(s) %s cannot be carried over to the target Expert\'s definitions' \
                       % ', '.join(stop)
        state['blocking_modules'] = stop
        report['needs_review'].append({
            'what': 'hs_dat/logik.dat of the project kept (the logic modules of the Expert that saved it), because '
                    'logic module(s) %s cannot be carried over to Expert 4.13\'s definitions (see the problems and '
                    'review items for those modules); the blocks were not converted' % ', '.join(stop),
            'objects': stop})
        return new_body
    actions = {}
    for m in modules:
        actions.update(m.get('actions') or {})
    body, changes = logic_update.apply(new_body, actions)
    state['replaced'] = True
    state['block_changes'] = changes
    state['why'] = 'every logic block carries over to the target Expert\'s definitions' + (
        ' (%d change(s) to blocks)' % len(changes) if changes else '')
    report['assumptions'].append('the converted project uses Expert 4.13\'s logic modules (hs_dat/logik.dat, as in a '
                                 'project made in Expert 4.13), with its blocks converted where a module changed; '
                                 'Expert 4.13\'s own import keeps the old modules. The original project folder is '
                                 'unchanged; --keep-logic keeps the old modules and blocks')
    return body


def copy_logic_definitions(project_dir, report):
    state = report.get('logic_definitions') or {}
    if state.get('replaced'):
        dst = project_dir / 'hs_dat' / 'logik.dat'
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(state['source'], dst)
    state.pop('source', None)


def source_templates(source_expert, report):
    """QuadClient templates of the Expert the project was made with: --source-expert (program folder or installer),
    else the version the update check found, installed or unpacked in Data/Expert. {} when none is found."""
    import dependencies
    folder = None
    if source_expert:
        sub = {'assumptions': []}
        folder = expert_folder(source_expert, sub)
        report['source_expert_folder'] = {'folder': folder.name, 'version': sub['expert']['version']}
    else:
        best = ((report.get('update') or {}).get('source_expert') or {}).get('best')
        try:
            import gui_core
            folder = gui_core.installed_experts().get(best) if best else None
        except Exception:               # finding an installed Expert is a convenience
            folder = None
        if folder:
            report['source_expert_folder'] = {'folder': pathlib.Path(folder).name, 'version': best, 'found': True}
    quad = dependencies.quad_root(folder) if folder else None
    data = pathlib.Path(quad) / 'templates' / 'data' if quad else None
    return quad_update.quad_project.load_templates(data) if data and data.is_dir() else {}


def quad_functions(project_dir, quad, report, keep=False, source_expert=None):
    """The QuadClient functions of the project against the target's templates (quad_update.py): problems and review
    items join the report; returns the attribute changes to write (none with --keep-quad)."""
    data = pathlib.Path(quad) / 'templates' / 'data' if quad else None
    if not data or not data.is_dir():
        return {}
    r = quad_update.analyse(project_dir, quad_update.quad_project.load_templates(data),
                            source_templates(source_expert, report))
    report['quadclient_functions'] = {k: r[k] for k in ('summary', 'not_installed', 'without_old_template')}
    report['problems'] += r['problems']
    report['needs_review'] += r['needs_review']
    unused = r['summary'].get('parameters_unused')
    if unused:
        report['assumptions'].append('QuadClient: %d parameter value(s) are hidden by the function\'s own settings in '
                                     'Expert 4.13\'s templates (%s), so these functions do not use them; QuadConfig 4.13 '
                                     'drops such values on saving and its compiler writes them empty'
                                     % (sum(unused.values()), ', '.join(sorted(unused))))
    if r['without_old_template']:
        report['assumptions'].append('QuadClient template(s) %s are not in the project folder (qc_hst): their '
                                     'functions were checked against Expert 4.13\'s template only, old defaults not '
                                     'compared; give --source-expert (the Expert the project was made with, folder '
                                     'or installer) to compare them' % ', '.join(sorted(r['without_old_template'])))
    if keep:
        report['quadclient_functions']['kept'] = 'project.xml unchanged on request (--keep-quad)'
        return {}
    report['quadclient_functions']['changes'] = r['fixes']
    return r['fixes']


def quad_format_step(project_dir, report, keep=False):
    """A QuadClient configuration saved before Expert 4.12: users get their 4.13 role and the file is marked for
    QuadConfig's ordinary upgrade (quad_format.py). With --keep-quad the file stays as it is, with a review item."""
    xml = pathlib.Path(project_dir) / quad_format.PROJECT_XML
    if not xml.is_file():
        return
    if keep:
        if quad_format.migrate(xml.read_text(encoding='utf-8-sig'))[1]['applies']:
            report['needs_review'].append({'what': 'QuadClient configuration of a version before 4.12 left as it is '
                                           '(--keep-quad): QuadConfig 4.13 turns its system users into group '
                                           'members, asks to add a user QCAdmin and adds a menu "Gebäudesteuerung"'})
        return
    r = quad_format.apply(project_dir)
    if not r.get('applies'):
        return
    report['quadclient_format'] = {k: r[k] for k in ('users', 'system_administrators', 'marked', 'notes')}
    report['problems'] += r['problems']
    report['needs_review'] += [{'what': x} for x in r['needs_review']]
    report['assumptions'].append(
        'QuadClient users of a configuration saved before Expert 4.12: a system user (su) becomes "System-Verwalter", '
        'every other user "Gruppen-Mitglied", as the compiled user list of both versions has it (QuadConfig\'s own '
        'upgrade swaps these rights)')


BLANK_PROFILE = pathlib.Path(__file__).resolve().parent / 'blank413.json'


def builtin_blank(profile=BLANK_PROFILE):
    """A blank Expert 4.13 project (.hs4 bytes, signed) written from the measured defaults in blank413.json: what
    a project made with File -> New in Expert 4.13 holds for the records this step takes from a blank project."""
    p = json.loads(pathlib.Path(profile).read_text('utf-8'))
    return hs4_source.write(hs4_source.header_from(p['first_line'], 'blank.hs4'), p['records'])


def convert(hs3, blank, out_dir, name=None, quad=None, quad_import=False, allow_modified=False, expert=None,
            catalogue='default', keep_logic=False, keep_quad=False, source_expert=None, new_password_rules=False):
    hs3, out_dir = pathlib.Path(hs3), pathlib.Path(out_dir)
    blank = pathlib.Path(blank) if blank else None
    name = name or hs3.stem
    report = {'schema': 'gira-hs3-to-hs4', 'schema_version': 1, 'tool_version': VERSION,
              'input': hs3.name, 'output': name + '.hs4', 'assumptions': [], 'problems': [], 'needs_review': []}

    raw = hs3.read_bytes()
    header, body = hs3_source.read(raw)
    if hs3_source.is_hs4(header):
        raise ConvertError('%s is already an .hs4 project: open it in Expert 4.13 directly' % hs3.name)
    version = next((r[4] for r in map(f, body) if r[0] == '99999' and len(r) > 4), '')
    ok, _, _ = hs3_source.verify(raw)
    if not ok and not allow_modified:
        raise ConvertError('%s does not match its own signature (changed outside Expert); use --allow-modified to '
                           'convert it anyway' % hs3.name)
    if not ok:
        report['assumptions'].append('the input did not match its signature; converted with --allow-modified')
    report['input_expert_version'] = version
    if version and not version.startswith('4.4'):
        report['assumptions'].append('the rules were measured on Expert 4.4 projects; this project names Expert %s '
                                     '(converted with the same rules, not verified for that version)' % version)

    braw = blank.read_bytes() if blank else builtin_blank()
    if not blank:
        report['assumptions'].append('no blank project given: the built-in Expert 4.13 defaults (blank413.json) '
                                     'were used')
    bheader, bbody = hs4_source.read(braw)
    if not hs4_source.verify(braw)[0]:
        raise ConvertError('%s does not match its own signature: use a blank project saved by Expert 4.13' % blank)
    report['target_expert'] = dict(zip(('version', 'build'), hs4_source.expert_version(bheader)))
    if report['target_expert']['version'] != '4.13':
        report['assumptions'].append('the rules were measured with Expert 4.13; the blank project names Expert %s'
                                     % report['target_expert']['version'])

    project_dir = hs3.with_suffix('')
    if not project_dir.is_dir():
        raise ConvertError('project folder %s not found next to %s' % (project_dir.name, hs3.name))
    target, target_dir = out_dir / (name + '.hs4'), out_dir / name
    if target.exists() or target_dir.exists():
        raise ConvertError('output exists: %s' % target)

    new_body = convert_records(body, bbody, report, new_password_rules)
    if expert:
        expert = expert_folder(expert, report)
    if expert and not quad:
        import dependencies
        quad = dependencies.quad_root(expert)
    update_check(body, project_dir, report, version, expert, quad, catalogue)
    quad_packages(project_dir, pathlib.Path(quad) if quad else None, quad_import, report)
    new_body = logic_conversion(new_body, expert, report, keep_logic)
    qfix = quad_functions(project_dir, quad, report, keep_quad, source_expert)

    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='.%s.' % name, dir=out_dir))
    try:
        shutil.copytree(project_dir, tmp / name)
        copy_logic_definitions(tmp / name, report)
        if qfix:
            report['quadclient_functions']['changed'] = quad_update.apply(tmp / name, qfix)
        quad_format_step(tmp / name, report, keep_quad)
        data = hs4_source.write(hs4_source.header_from(bheader[1], name + '.hs4'), new_body)
        (tmp / (name + '.hs4')).write_bytes(data)
        if not hs4_source.verify(data)[0]:
            raise ConvertError('internal error: the written file does not verify')
        (tmp / name).rename(target_dir)
        (tmp / (name + '.hs4')).rename(target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    report['next_steps'] = [
        'open %s in Expert 4.13 and run its project check (Prüfen)' % target.name,
    ] + ([
        'Expert 4.13 checks passwords against stricter rules: set new passwords where its check reports '
        '"Das verwendete Passwort erfüllt nicht die notwendigen Voraussetzungen"; it does not transfer until then',
    ] if report.get('password_policy', '').startswith('Expert 4.13') else []) + [
        'export the project to a file and audit it against the original export or PRG.DAT with step 04',
    ]
    report['written'] = datetime.datetime.now().isoformat(timespec='seconds')
    return report


def write_report(report, path):
    path = pathlib.Path(path)
    if path.exists():
        raise ConvertError('report exists: %s' % path)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


# ------------------------------------------------------------------------------------------------ self-test

def _hs3(body, name='p.hs3'):
    header = ['###', '# FILENAME: ' + name, '# SIGN:     x', '<@HEADER V=1>', 'x', '<@START>']
    return hs3_source.write(header, body, name)


def run_self_test():
    blank_first = '99999|1|blank.hs4|01.01.26 10:00|4.13|01.01.26|4.13.0.250731|01012026100000000|8'
    blank_body = ['10001|0|Neu|0|0|0|0|0|1|0|0|1|0|1|0', '99997|0|0|0||2|0',
                  '11001|5|System\\System|0|0|0|1|0|||||1|1', '11001|37|System\\Projekt-ID|10|0|0|0|0|||||1|1',
                  '11001|41|System\\Neu|8|0|0|0|0|||||1|1', '26001|0|0|0||443',
                  '|'.join(['10002', '0', '0', '5', '0', '9'] + ['0'] * 40),
                  '|'.join(['10006', '0', '', '255.255.255.0', '0'] + [''] * 29 + ['1', '0', '0', ''])]
    blank = hs4_source.write(hs4_source.header_from(blank_first, 'blank.hs4'), blank_body)
    body = ['99999|1|p.hs3|01.01.26|4.4|01.01.26|4.4.0.1|0|1', '10001|0|Alt|0|0|0|0|0|1|0|0|1|0',
            '|'.join(['10006', '0', '192.0.2.10', '255.255.255.0', '6'] + [''] * 29),
            '99997|0|0|0||0', '11001|5|System\\System|0|0|0|1|0||SYSOBJ|SYSOBJ|System||1',
            '11001|7|System\\ISDN|0|0|0|1|0||ISDNOBJ|ISDNOBJ|ISDN||1',
            '11001|37|System\\Seriennummer|10|0|0|0|0||SNO|SNO|Seriennummer||1',
            '11001|1000|Mein\\Objekt|0|0|0|1|0||COBJ1000|COBJ1000||||0|0|0|0|0|0|0',
            '11002|1001|KNX\\Licht|0|0|0|1|0||COBJ1001|COBJ1001|Text||0|1/2/3|0|0|0|1|0|0|1|1',
            '11002|1002|KNX\\Neu|0|0|0|1|0||1_2_4|Beschreibung|tag|0|1|1/2/4|0|0|0|1|0|0|1|1',
            '|'.join(['10002', '0', '0', '5', '7', '9'] + ['0'] * 39), '10020|0|1',
            '13001|1|Nutzer|0|0|Kennwort1|1']
    checks = []
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        (t / 'blank.hs4').write_bytes(blank)
        (t / 'p.hs3').write_bytes(_hs3(body))
        (t / 'p' / 'qc_hst').mkdir(parents=True)
        with zipfile.ZipFile(t / 'p' / 'qc_hst' / '0-1.hst', 'w') as z:
            z.writestr('version.xml', '<v/>')
        quad = t / 'quad'
        (quad / 'templates' / 'src').mkdir(parents=True)
        rep = convert(t / 'p.hs3', t / 'blank.hs4', t / 'out', quad=quad)
        raw = (t / 'out' / 'p.hs4').read_bytes()
        h, b = hs4_source.read(raw)
        rec = {(r[0], r[1]): r for r in map(f, b)}
        checks += [
            ('output is a signed .hs4 with the blank project\'s 99999 line and its own name',
             hs4_source.verify(raw)[0] and h[1].startswith('99999|1|p.hs4|') and '4.13.0.250731' in h[1]),
            ('the 4.4 99999 line is not in the body', not any(l.startswith('99999|') for l in b)),
            ('system object tags cleared, 4.13 layout', rec[('11001', '5')][9:] == ['', '', '', '1', '1']
             and rep['changes']['system_object_tags_cleared'] == 3),
            ('missing 4.13 system object added after the last system object',
             [l.split('|')[1] for l in b if l.startswith('11001|')] == ['5', '7', '37', '41', '1000']),
            ('4.4 system object without a 4.13 counterpart kept and reported',
             rec[('11001', '7')][9:] == ['', '', '', '1', '1'] and any(x['objects'] == [{'id': '7', 'name': 'System\\ISDN'}]
                                                         for x in rep['needs_review'])),
            ('a system object named differently in 4.13 is reported, not renamed',
             rec[('11001', '37')][2] == 'System\\Seriennummer'
             and any(o.get('id') == '37' for x in rep['needs_review'] for o in x.get('objects', []))),
            ('objects of a 4.4 project get the endpoint fields of Expert\'s own import: group address as ID',
             rec[('11001', '1000')][9:14] == ['', '', '', '1', '1']
             and rec[('11002', '1001')][9:14] == ['1_2_3', '', '', '1', '1']
             and rep['changes']['object_endpoints'] == {'objects': 2, 'endpoint_ids_from_group_address': 1,
                                                        'texts_dropped': 1}
             and any(x.get('objects') == [{'id': '1001', 'name': 'KNX\\Licht'}] for x in rep['needs_review'])),
            ('an object with endpoint settings (Expert 4.11 or later) is kept as it is',
             rec[('11002', '1002')][9:14] == ['1_2_4', 'Beschreibung', 'tag', '0', '1']),
            ('a status slot Expert 4.13 no longer has is set to 0; the others are kept',
             rec[('10002', '0')][2:6] == ['0', '5', '0', '9']
             and rep['changes']['status_slots_cleared'] == [{'slot': 4, 'object': '7'}]),
            ('settings extended; a project from before 4.5 gets "Passwortsicherheit" (0|1), not the blank\'s 1|0',
             rec[('10001', '0')][-2:] == ['0', '1']
             and rep['changes']['settings_extended']['10001'] == {'fields': '13 -> 15', 'added': ['0', '1']}
             and rep['password_policy'].startswith('project passwords kept')
             and any('Passwortsicherheit' in a for a in rep['assumptions'])
             and not any('set new passwords' in x for x in rep['next_steps'])),
            ('users are carried over unchanged, with their passwords',
             rec[('13001', '1')] == ['13001', '1', 'Nutzer', '0', '0', 'Kennwort1', '1'] and rep['users'] == 1),
            ('network settings: Expert 4.4 router "keep the connection" (6) becomes "Portal" 1, DHCP off',
             rec[('10006', '0')][4] == '1' and rec[('10006', '0')][34] == '0' and rep['network']['portal_4_13'] == '1'),
            ('device type from the blank project, as an assumption',
             rec[('99997', '0')][5] == '2' and any('device type' in a for a in rep['assumptions'])),
            ('4.4-only families and blank-only families are listed', list(rep['record_families']['expert_4_4_only'])
             == ['10020'] and rep['record_families']['blank_only_not_added'] == ['26001']),
            ('project folder copied', (t / 'out' / 'p' / 'qc_hst' / '0-1.hst').exists()),
            ('a template missing from the quad folder is reported, nothing installed',
             rep['quadclient_packages']['missing'] == ['0-1.hst'] and not (quad / 'templates' / 'data').exists()),
        ]
        try:
            convert(t / 'p.hs3', t / 'blank.hs4', t / 'out')
            checks.append(('an existing output is never overwritten', False))
        except ConvertError:
            checks.append(('an existing output is never overwritten', True))
        rep_pw = convert(t / 'p.hs3', t / 'blank.hs4', t / 'outpw', new_password_rules=True)
        b_pw = hs4_source.read((t / 'outpw' / 'p.hs4').read_bytes())[1]
        checks.append(('--new-password-rules keeps the blank project\'s 1|0 and asks for new passwords',
                       next(l for l in b_pw if l.startswith('10001|')).endswith('|1|0')
                       and rep_pw['password_policy'].startswith('Expert 4.13')
                       and any('set new passwords' in x for x in rep_pw['next_steps'])))
        body45 = [l + '|1|0' if l.startswith('10001|') else l for l in body]
        (t / 'n.hs3').write_bytes(_hs3(body45))
        shutil.copytree(t / 'p', t / 'n')
        rep45 = convert(t / 'n.hs3', t / 'blank.hs4', t / 'out45')
        b45 = hs4_source.read((t / 'out45' / 'n.hs4').read_bytes())[1]
        checks.append(('a project that already has the password fields keeps its own setting',
                       next(l for l in b45 if l.startswith('10001|')).endswith('|1|0')
                       and 'password_policy' not in rep45))
        rep2 = convert(t / 'p.hs3', t / 'blank.hs4', t / 'out2', quad=quad, quad_import=True)
        checks.append(('--quad-import adds the template (src and data), as QuadClient Import does',
                       rep2['quadclient_packages']['added'] == ['0-1.hst']
                       and (quad / 'templates' / 'src' / '0-1.hst').exists()
                       and (quad / 'templates' / 'data' / '0-1' / 'version.xml').exists()))
        with zipfile.ZipFile(t / 'p' / 'qc_hst' / '0-2.hst', 'w') as z:
            z.writestr('../0-20/evil.txt', 'x')      # leaves 0-2/ for its sibling 0-20/ (same name prefix)
        try:
            convert(t / 'p.hs3', t / 'blank.hs4', t / 'outz', quad=quad, quad_import=True)
            checks.append(('--quad-import refuses a member that leaves its folder (sibling with the same prefix)',
                           False))
        except ConvertError:
            checks.append(('--quad-import refuses a member that leaves its folder (sibling with the same prefix)',
                           not (quad / 'templates' / '0-20').exists() and not (quad / 'templates' / 'data' / '0-20')
                           .exists() and not (quad / 'templates' / 'data' / '0-2').exists()))
        (t / 'p' / 'qc_hst' / '0-2.hst').unlink()
        shutil.rmtree(t / 'outz', ignore_errors=True)
        bb = builtin_blank()
        hb, rb = hs4_source.read(bb)
        rep_b = convert(t / 'p.hs3', None, t / 'out_builtin')
        checks.append(('without --blank, the built-in Expert 4.13 defaults are a signed blank project (system objects, '
                       'settings, no project ID) and the conversion uses them',
                       hs4_source.verify(bb)[0] and hs4_source.expert_version(hb)[0] == '4.13'
                       and sum(l.startswith('11001|') for l in rb) >= 30 and not any(l.startswith('99006|') for l in rb)
                       and (t / 'out_builtin' / 'p.hs4').is_file()
                       and any('built-in Expert 4.13 defaults' in x for x in rep_b['assumptions'])))
        rep3 = convert(t / 'p.hs3', t / 'blank.hs4', t / 'out3', quad=quad)
        checks.append(('an installed template is listed as installed',
                       rep3['quadclient_packages']['installed'] == ['0-1.hst']))
        (t / 'p' / 'quadconfig').mkdir(exist_ok=True)
        (t / 'p' / 'quadconfig' / 'project.xml').write_text(
            '<project><device id="1" caption="a" tpl="0-1" subtpl="0" /></project>', 'utf-8')
        shutil.copyfile(t / 'p' / 'qc_hst' / '0-1.hst', t / 'p' / 'qc_hst' / '0-9.hst')
        quad_u = t / 'quad_u'
        (quad_u / 'templates' / 'src').mkdir(parents=True)
        rep4 = convert(t / 'p.hs3', t / 'blank.hs4', t / 'out_used', quad=quad_u, quad_import=True)
        checks.append(('only templates the QuadClient functions use are needed: an unused one is neither reported '
                       'nor imported',
                       rep4['quadclient_packages']['added'] == ['0-1.hst']
                       and rep4['quadclient_packages']['unused'] == ['0-9.hst']
                       and not (quad_u / 'templates' / 'src' / '0-9.hst').exists()))
        checks.append(('the update check of project_update.py is part of the report (with the catalogue, and '
                       'without one when --catalogue is empty)',
                       'logic_modules' in rep3['update'] and 'packages' in rep3['update']
                       and convert(t / 'p.hs3', t / 'blank.hs4', t / 'out4', catalogue=None)['update']['catalogue']
                       is False))
        changed = _hs3(body).replace(b'10020|0|1', b'10020|0|2')
        changed = changed.replace(hs3_source.checksum(body).encode(), b'0' * 32)
        (t / 'm.hs3').write_bytes(changed)
        shutil.copytree(t / 'p', t / 'm')
        try:
            convert(t / 'm.hs3', t / 'blank.hs4', t / 'out4')
            checks.append(('an .hs3 that does not match its signature is refused', False))
        except ConvertError:
            checks.append(('an .hs3 that does not match its signature is refused', True))
        try:
            convert(t / 'out' / 'p.hs4', t / 'blank.hs4', t / 'out5')
            checks.append(('an .hs4 input is refused (open it in Expert 4.13 directly)', False))
        except (ConvertError, hs3_source.SourceError):
            checks.append(('an .hs4 input is refused (open it in Expert 4.13 directly)', not (t / 'out5').exists()))
        # --expert: Expert 4.13's logik.dat replaces the project's when every block keeps its links
        safe, safe13 = project_update._def('90003', 2, 1), project_update._def('90003', 3, 1)
        chg, chg13 = project_update._def('90002', 2, 1), project_update._def('90002', 1, 1)
        exp = t / 'Expert' / '4.13'
        (exp / 'dat').mkdir(parents=True)
        (exp / '.unpacked').write_text('HS+FS Experte 4.13\n')
        dflt, dflt13 = logic_update._def('90007', ['0', '0'], 1), logic_update._def('90007', ['0', '-1'], 1)
        (exp / 'dat' / 'logik.dat').write_bytes(('\n'.join(safe13 + chg13 + dflt13) + '\n').encode('latin-1'))
        lbody = body + ['20101|11|1|0|a|500|100|90003|0|0|0|0', '20105|0|1|0|11|1|0|0|0',
                        '20101|13|1|0|c|500|100|90007|0|0|0|0', '20105|0|1|0|13|0|11|0|0']
        (t / 'l.hs3').write_bytes(_hs3(lbody, 'l.hs3'))
        shutil.copytree(t / 'p', t / 'l')
        (t / 'l' / 'hs_dat').mkdir()
        old = ('\n'.join(safe + chg + dflt) + '\n').encode('latin-1')
        (t / 'l' / 'hs_dat' / 'logik.dat').write_bytes(old)
        repl = convert(t / 'l.hs3', t / 'blank.hs4', t / 'outl', expert=exp, catalogue=None)
        checks.append(('--expert: the project gets Expert 4.13\'s logik.dat when every block keeps its links '
                       '(the original project folder is unchanged)',
                       repl['logic_definitions']['replaced'] and repl['expert']['version'] == '4.13'
                       and (t / 'outl' / 'l' / 'hs_dat' / 'logik.dat').read_bytes()
                       == (exp / 'dat' / 'logik.dat').read_bytes()
                       and (t / 'l' / 'hs_dat' / 'logik.dat').read_bytes() == old))
        lb = hs4_source.read((t / 'outl' / 'l.hs4').read_bytes())[1]
        checks.append(('--expert: a block that relied on an input default that changed in Expert 4.13 keeps the old '
                       'default as a constant, right after its link',
                       lb[lb.index('20105|0|1|0|13|0|11|0|0') + 1] == '20111|0|1|13||1|0'
                       and repl['logic_definitions']['block_changes']
                       == ['block 13: input 2 keeps its old default 0 as a constant']))
        keep = convert(t / 'l.hs3', t / 'blank.hs4', t / 'outk', expert=exp, catalogue=None, keep_logic=True)
        checks.append(('--keep-logic keeps the project\'s logik.dat',
                       not keep['logic_definitions']['replaced']
                       and (t / 'outk' / 'l' / 'hs_dat' / 'logik.dat').read_bytes() == old))
        bbody = lbody + ['20101|12|1|0|b|500|100|90002|0|0|0|0', '20105|0|1|0|12|1|11|0|0']
        (t / 'b.hs3').write_bytes(_hs3(bbody, 'b.hs3'))
        shutil.copytree(t / 'l', t / 'b')
        brk = convert(t / 'b.hs3', t / 'blank.hs4', t / 'outb', expert=exp, catalogue=None)
        checks.append(('a block whose link input is gone in Expert 4.13 keeps the project\'s logik.dat, reported',
                       not brk['logic_definitions']['replaced']
                       and brk['logic_definitions']['blocking_modules'] == ['90002']
                       and (t / 'outb' / 'b' / 'hs_dat' / 'logik.dat').read_bytes() == old
                       and any('hs_dat/logik.dat' in x['what'] for x in brk['needs_review'])))
        try:
            convert(t / 'l.hs3', t / 'blank.hs4', t / 'oute', expert=t / 'p', catalogue=None)
            checks.append(('--expert that is no Expert folder or installer is refused', False))
        except ConvertError:
            checks.append(('--expert that is no Expert folder or installer is refused', not (t / 'oute').exists()))
        # Older versions save .hs3 with shorter settings records (here the 2.8 format of Gira's sample project).
        body28 = ['99999|1|o.hs3|01.01.12|2.8|01.01.08|2.8.120507|0'] + [
            '10001|0|Alt|0|0|0|0|0|1|0|0|1' if l.startswith('10001|') else l for l in body[1:]]
        (t / 'o.hs3').write_bytes(_hs3(body28))
        shutil.copytree(t / 'p', t / 'o')
        rep28 = convert(t / 'o.hs3', t / 'blank.hs4', t / 'out28')
        b28 = hs4_source.read((t / 'out28' / 'o.hs4').read_bytes())[1]
        checks.append(('a project in the older 2.8 format: its shorter settings record gets the blank project\'s '
                       'values for every field it lacks (and "Passwortsicherheit")',
                       next(l for l in b28 if l.startswith('10001|')) == '10001|0|Alt|0|0|0|0|0|1|0|0|1|0|0|1'
                       and rep28['changes']['settings_extended']['10001']['fields'] == '12 -> 15'))
    ok = hs4_source.run_self_test()
    for label, good in checks:
        print('%s %s' % ('ok  ' if good else 'FAIL', label))
    return ok and all(good for _, good in checks)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Convert an Expert 4.x project (.hs3) into an Expert 4.13 project '
                                             '(.hs4), offline (experimental).')
    ap.add_argument('hs3', nargs='?', help='the .hs3 file; its project folder must be next to it')
    ap.add_argument('--blank', help='a blank project saved by Expert 4.13 (.hs4): the reference for the rules; '
                    'default: the built-in Expert 4.13 defaults (blank413.json)')
    ap.add_argument('--out', help='folder for NAME.hs4 and NAME/ (new names only; nothing is overwritten)')
    ap.add_argument('--name', help='project name (default: the input\'s)')
    ap.add_argument('--quad', help='Expert 4.13 quad folder (Public Documents/Gira/HS+FS Experte 4.13/quad), to '
                                   'compare the project\'s QuadClient templates and plug-ins with')
    ap.add_argument('--quad-import', action='store_true',
                    help='with --quad: add the missing templates and plug-ins there (never replaces a file)')
    ap.add_argument('--expert', help='Expert 4.13: its program folder, or the installer as downloaded from Gira (ZIP '
                                     'or setup .exe, unpacked into Data/Expert, never run). Its logic modules are '
                                     'compared with the project\'s link by link, and become the project\'s when '
                                     'every block keeps its links (its quad folder is used when --quad is not given)')
    ap.add_argument('--keep-logic', action='store_true',
                    help='with --expert: keep the project\'s own hs_dat/logik.dat (as Expert 4.13\'s import does)')
    ap.add_argument('--source-expert', help='the Expert the project was made with (program folder or installer, '
                                            'unpacked into Data/Expert): its QuadClient templates, for comparing '
                                            'old defaults (default: found by version when installed or unpacked)')
    ap.add_argument('--keep-quad', action='store_true',
                    help='leave quadconfig/project.xml as it is (no parameter or variant carried over to the newer '
                         'templates)')
    ap.add_argument('--new-password-rules', action='store_true',
                    help='project made before Expert 4.5: leave "Passwortsicherheit" off, so Expert 4.13 enforces its '
                         'password rules (passwords that do not meet them must then be changed before transfer)')
    ap.add_argument('--catalogue', help='dependency catalogue (default: step 03\'s catalogue.json)')
    ap.add_argument('--allow-modified', action='store_true', help='convert an .hs3 that does not match its signature')
    ap.add_argument('--report', help='JSON report (default: OUT/NAME-conversion.json)')
    ap.add_argument('--self-test', action='store_true', help='run the offline tests and exit')
    a = ap.parse_args(argv)
    if a.self_test:
        return 0 if run_self_test() else 1
    if not (a.hs3 and a.out):
        ap.error('give the .hs3 file and --out (or --self-test)')
    if a.quad_import and not a.quad:
        ap.error('--quad-import needs --quad')
    name = a.name or pathlib.Path(a.hs3).stem
    report_path = pathlib.Path(a.report or pathlib.Path(a.out) / (name + '-conversion.json'))
    try:
        if report_path.exists():          # checked first, so that an error leaves nothing written
            raise ConvertError('report exists: %s' % report_path)
        report = convert(a.hs3, a.blank, a.out, a.name, a.quad, a.quad_import, a.allow_modified, a.expert,
                         a.catalogue or 'default', a.keep_logic, a.keep_quad, a.source_expert,
                         a.new_password_rules)
        write_report(report, report_path)
    except (ConvertError, hs3_source.SourceError, hs4_source.SourceError, OSError) as e:
        print('ERROR: %s' % e, file=sys.stderr)
        return 1
    c = report['changes']
    print('written %s' % (pathlib.Path(a.out) / report['output']))
    print('  system object tags cleared: %d; system objects added: %d; settings extended: %d'
          % (c['system_object_tags_cleared'], len(c['system_objects_added']), len(c['settings_extended'])))
    print('  users carried over: %d (with their passwords and rights); password policy: %s'
          % (report.get('users', 0), report.get('password_policy', 'as in the project')))
    upd = report.get('update') or {}
    if upd.get('source_expert'):
        print('  project parts are those of Expert %s' % upd['source_expert']['best'])
    states = {}
    for m in upd.get('logic_modules', []):
        states[m['state']] = states.get(m['state'], 0) + 1
    if states:
        print('  logic modules used by blocks: %s' % ', '.join('%s %d' % kv for kv in sorted(states.items())))
    qf = report.get('quadclient_functions')
    if qf:
        s = qf['summary']
        print('  QuadClient functions: %d, checked against Expert 4.13\'s templates %d, carried over with changes %d, '
              'links lost %d, links hidden %d, parameter values unused with their settings %d'
              % (s['functions'], s['checked'], qf.get('changed', 0), s['links_lost'], s['links_hidden'],
                 sum((s.get('parameters_unused') or {}).values())))
    qp = report.get('quadclient_packages')
    if qp:
        print('  QuadClient templates/plug-ins the functions use: installed in Expert 4.13 %d, added %d, missing %d; '
              'in the project folder but unused (not needed) %d'
              % (len(qp['installed']), len(qp['added']), len(qp['missing']), len(qp.get('unused', []))))
    qfm = report.get('quadclient_format')
    if qfm:
        print('  QuadClient users: %d, system administrators %d; configuration %s'
              % (qfm['users'], qfm['system_administrators'],
                 'marked for QuadConfig 4.13\'s upgrade' if qfm['marked'] else 'left without a version'))
    ld = report.get('logic_definitions')
    if ld:
        print('  hs_dat/logik.dat: %s (%s)' % ('Expert %s\'s' % report['expert']['version'] if ld['replaced']
                                               else 'the project\'s', ld['why']))
    for p in report['problems']:
        print('  problem: %s' % p)
    for n in report['needs_review']:
        items = n.get('objects', n.get('files'))
        print('  review: %s%s' % (n['what'].split(' (')[0].split(';')[0], ' (%d)' % len(items) if items else ''))
    print('next: ' + '; '.join(report['next_steps']))
    return 2 if report['problems'] or report['needs_review'] else 0


if __name__ == '__main__':
    sys.exit(main())
