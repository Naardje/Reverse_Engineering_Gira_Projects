#!/usr/bin/env python3
"""Carry a QuadClient configuration saved before Expert 4.12 over to the format of Expert 4.13 (step 06). Python 3.8+.

QuadConfig before Expert 4.12 writes quadconfig/project.xml without a version (<project>). Expert 4.13's QuadConfig
reads such a file, upgrades it and saves it with qcVersion="5.6". Measured with Expert 4.13's QuadConfig under Wine
on a converted Expert 4.4 project, its upgrade of a file without a version does three things this tool does better:

- **QuadClient users.** Before 4.12 a user has the flag su ("System-Benutzer"); the compiled user list of both
  versions has a su column, and Expert 4.4 writes the flag there. From 4.12 a user has a role instead (usertype:
  0 guest, 1 group member, 2 group administrator, 3 system administrator), and the compiler writes su = 1 for roles 2
  and 3. QuadConfig's upgrade maps su="True" to 1 (group member) and su="False" to 2 (group administrator), which
  swaps the rights: the system users lose them, every other user gets them. QuadConfig's check then reports "Es wurde
  kein Benutzer mit einer Systemverwalter-Berechtigung ausgestattet" (an error: the QuadClient part is not
  transferred). This tool writes usertype 3 for su="True" and 1 otherwise, and drops su (QuadConfig would otherwise
  apply its own mapping over usertype). The compiled su column stays as it was.
- **QCAdmin user and "Gebäudesteuerung" menu.** For a file without a version QuadConfig asks to add a user QCAdmin
  and always adds a top-level menu "Gebäudesteuerung". This tool marks the file with a version above 0 and below
  4.13's (qcVersion="1.0"): QuadConfig then takes its ordinary upgrade path, shows only the notice "Bitte die Hinweise
  zur Version im changelog beachten", and saves the file in its own format. Its version-0 path otherwise only adds
  the settings header and the background image list when the file has none; the marker is written only when both are
  present (as in every QuadConfig 4.x file).
- **Remote rights** (rsy, rsu, rno: "Remote als System-/Super-/Normal-Benutzer") no longer exist: QuadConfig 4.13
  saves them as 0. A user that had one is reported.

Checked as QuadConfig 4.13 checks (its errors stop the QuadClient transfer): at least one system administrator, a
login name used once, login names of printable ASCII characters only (no umlauts, no spaces). Users in a group
without a group or system administrator are a warning there; they are counted.

Also reported: the weather forecast plug-in (1-3) needs the password of the Gira device portal in Expert 4.13
("Passwort: Bezeichnung fehlt" otherwise), when its settings (plugins/1-3_<id>.xml, portalID) hold none.

Only attributes of <project> and <user> elements change. Names and passwords are never written to the report; users
are named by their QuadConfig ID.

  python3 quad_format.py --self-test
"""
import pathlib
import re
import sys

PROJECT_XML = pathlib.Path('quadconfig') / 'project.xml'
UPGRADE_MARK = '1.0'
USER = re.compile(r'<user\b[^>]*>')
ATTR = re.compile(r'([\w.:-]+)="([^"]*)"')
LOGIN_OK = re.compile(r'^[\x21-\x7e]*$')       # QuadConfig 4.13's check: printable ASCII, no space
ADMIN, GROUP_ADMIN, MEMBER = '3', '2', '1'
WEATHER_PLUGIN = '1-3'


def _true(v):
    return (v or '').strip().lower() in ('true', '1')


def migrate(text, weather_password=False):
    """Return (new text, result) for the text of a project.xml; the text is unchanged when it already has a version.
    weather_password: the weather forecast plug-in's settings already hold the device portal password."""
    head = re.search(r'<project\b[^>]*>', text)
    result = {'applies': False, 'users': 0, 'system_administrators': 0, 'problems': [], 'needs_review': [],
              'notes': []}
    if not head or 'qcVersion=' in head.group(0):
        return text, result
    result['applies'] = True
    users, remote, groups = [], [], {}

    def repl(m):
        tag = m.group(0)
        a = dict(ATTR.findall(tag))
        role = a.get('usertype')
        if role is None:
            role = ADMIN if _true(a.get('su')) else MEMBER
            tag = re.sub(r'\s+su="[^"]*"', '', tag, count=1)
            end = len(tag) - (2 if tag.endswith('/>') else 1)
            body = tag[:end].rstrip()
            tag = body + ' usertype="%s"' % role + tag[len(body):]
        users.append((a.get('id', '?'), a.get('name', ''), role))
        if any(_true(a.get(k)) for k in ('rsy', 'rsu', 'rno')):
            remote.append(a.get('id', '?'))
        g = groups.setdefault(a.get('usergrp', ''), [0, False])
        g[0] += 1
        g[1] = g[1] or role in (ADMIN, GROUP_ADMIN)
        return tag

    text = USER.sub(repl, text)
    result['users'] = len(users)
    result['system_administrators'] = sum(1 for _, _, r in users if r == ADMIN)
    if users and not result['system_administrators']:
        result['problems'].append(
            'no QuadClient user was a system user (su) in the project; Expert 4.13 requires a system administrator '
            '("Es wurde kein Benutzer mit einer Systemverwalter-Berechtigung ausgestattet"): give one user the role '
            '"System-Verwalter" in QC Config')
    names = [n for _, n, _ in users]
    dup = sorted({i for i, n, _ in users if names.count(n) > 1})
    if dup:
        result['problems'].append('QuadClient users with a login name used more than once (Expert 4.13 refuses '
                                  'them): IDs %s' % ', '.join(dup))
    bad = [i for i, n, _ in users if not LOGIN_OK.match(n)]
    if bad:
        result['problems'].append('QuadClient login names with umlauts, spaces or other characters Expert 4.13 '
                                  'refuses: user IDs %s' % ', '.join(bad))
    if remote:
        result['needs_review'].append('QuadClient users with a remote right ("Remote als ...-Benutzer"), which Expert '
                                      '4.13 no longer has: user IDs %s' % ', '.join(remote))
    lone = sum(n for n, has in groups.values() if not has)
    if lone:
        result['notes'].append('%d QuadClient user(s) are in a group without a group or system administrator; '
                               'QuadConfig 4.13 warns about this (kfnogroupadmin)' % lone)
    if '<qcheader' in text and '<bgimages' in text:
        text = text.replace(head.group(0), head.group(0)[:-1].rstrip('/').rstrip()
                            + ' qcVersion="%s"' % UPGRADE_MARK + ('/>' if head.group(0).endswith('/>') else '>'), 1)
        result['marked'] = True
    else:
        result['marked'] = False
        result['needs_review'].append('quadconfig/project.xml has no settings header or background image list: left '
                                      'without a version, so QuadConfig 4.13 adds them, asks to add a user QCAdmin '
                                      'and adds a menu "Gebäudesteuerung"')
    if re.search(r'<plugin\b[^>]*\bparent="%s"' % re.escape(WEATHER_PLUGIN), text) and not weather_password:
        result['needs_review'].append('weather forecast plug-in: Expert 4.13 needs the password of the Gira device '
                                      'portal in its settings ("Passwort: Bezeichnung fehlt" otherwise)')
    return text, result


def weather_password(quadconfig_dir):
    """True when every settings file of the weather forecast plug-in (plugins/1-3_<id>.xml) holds a device portal
    password (portalID); the value itself is not read further."""
    files = sorted((pathlib.Path(quadconfig_dir) / 'plugins').glob('%s_*.xml' % WEATHER_PLUGIN))
    return bool(files) and all(re.search(r'\bportalID="[^"]+"', f.read_text(encoding='utf-8-sig', errors='replace'))
                               for f in files)


def apply(project_dir):
    """Migrate the project folder's quadconfig/project.xml in place; returns the result (applies False when the file
    is missing or already has a version). Keeps a byte order mark."""
    xml = pathlib.Path(project_dir) / PROJECT_XML
    if not xml.is_file():
        return {'applies': False}
    raw = xml.read_bytes()
    bom = raw.startswith(b'\xef\xbb\xbf')
    text, result = migrate(raw.decode('utf-8-sig'), weather_password(xml.parent))
    if result['applies']:
        xml.write_bytes((b'\xef\xbb\xbf' if bom else b'') + text.encode('utf-8'))
    return result


def run_self_test():
    old = ('<?xml version="1.0"?>\n<project>\n<qcheader id="1" />\n<bgimages />\n<users>\n'
           '<user id="10" caption="A" path="" name="anna" pw="x" usergrp="1" su="True" rsy="False" rsu="False" '
           'rno="False" />\n'
           '<user id="11" caption="B" path="" name="bert" pw="y" usergrp="2" su="False" rsy="True" rsu="False" '
           'rno="False" />\n</users>\n<plugin id="5" parent="1-3" />\n</project>\n')
    new, r = migrate(old)
    users = [dict(ATTR.findall(t)) for t in USER.findall(new)]
    checks = [
        ('a system user (su) becomes system administrator, any other user group member; su is dropped',
         [(u.get('usertype'), 'su' in u) for u in users] == [('3', False), ('1', False)]),
        ('names, passwords and all other attributes stay', [(u['name'], u['pw'], u['usergrp']) for u in users]
         == [('anna', 'x', '1'), ('bert', 'y', '2')]),
        ('the file is marked for QuadConfig\'s ordinary upgrade', '<project qcVersion="1.0">' in new and r['marked']),
        ('remote right, group without administrator and weather plug-in reported, no problem',
         not r['problems'] and any('11' in x for x in r['needs_review'] if 'remote' in x)
         and any('weather' in x for x in r['needs_review']) and r['notes']),
        ('a file that already has a version is left alone', migrate(new)[0] == new and not migrate(new)[1]['applies']),
    ]
    _, r2 = migrate(old.replace('su="True"', 'su="False"').replace('name="bert"', 'name="anna"')
                    .replace('<bgimages />', ''))
    checks.append(('no system user, a login name used twice, and no background list: reported, not marked',
                   len(r2['problems']) == 2 and not r2['marked']))
    _, r3 = migrate(old.replace('name="bert"', 'name="bärbel"'))
    checks.append(('a login name with an umlaut is a problem', any('umlauts' in p for p in r3['problems'])))
    _, r4 = migrate(old, weather_password=True)
    checks.append(('the weather plug-in is not reported when its settings hold the portal password',
                   not any('weather' in x for x in r4['needs_review'])))
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        pl = pathlib.Path(d) / 'plugins'
        pl.mkdir()
        (pl / '1-3_5.xml').write_text('<project portalUrl="https://portal.example.invalid" portalID="" />')
        empty = weather_password(d)
        (pl / '1-3_5.xml').write_text('<project portalUrl="https://portal.example.invalid" portalID="x" />')
        checks.append(('portal password found only when the plug-in settings hold one', not empty
                       and weather_password(d)))
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(checks), len(failed)))
    return not failed


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        sys.exit(0 if run_self_test() else 1)
    print(__doc__)
    sys.exit(2)
