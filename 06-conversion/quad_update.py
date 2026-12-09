#!/usr/bin/env python3
"""Carry a project's QuadClient functions over to the target Expert's templates (step 06). Python 3.8+.

A QuadClient function (a <device> in quadconfig/project.xml) names its template (tpl, subtpl), links slots to
objects (tpl_<slot>="object ID") and sets parameters (par_<parameter>="value"). A parameter the project does not
set takes the template's default, and parameters decide which slots are used: QuadConfig drops a link on a slot that
a parameter hides, without an error. Between Expert versions Gira adds slots and parameters, changes defaults,
renames a parameter, turns a yes/no parameter into a choice, and adds subtemplates. So a function can lose links in
the newer Expert although the project file did not change.

Per function, against the template the project was made with (its qc_hst package) and the target's (the target
Expert's quad/templates/data):
- every linked slot must exist in the target template and stay visible with the function's parameters: a slot that
  is gone or would be hidden is a problem;
- a parameter that decides about slots (it has dependencies) and that the project left at its default keeps the old
  default when the target's differs, so the function keeps its links and behaviour. Parameters that only change the
  look (icons, colours) take the target's default: the QuadClient gets the newer look;
- a parameter renamed in the target (same type, nearly the same name, for example a spelling fix) keeps its value
  under the new name; a yes/no parameter that became a 0/1 choice gets its value converted;
- the subtemplate (the function's variant) is matched by its text key when the target renumbered them;
- new required slots that stay unlinked are listed (QuadConfig warns "kwslotcon").

Only project.xml attributes of the functions change; nothing is removed. Templates are read from the user's own
installation and project; none is stored here.

  python3 quad_update.py --self-test
"""
import difflib
import pathlib
import re
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '03-reconstruction'))
import quad_project  # noqa: E402

PROJECT_XML = pathlib.Path('quadconfig') / 'project.xml'
DEVICE = re.compile(r'<device\b[^>]*>')
ATTR = re.compile(r'([\w.:-]+)="([^"]*)"')
RENAME_RATIO = 0.85


def _attrs(tag):
    return dict(ATTR.findall(tag))


def project_templates(project_dir):
    """{template ID: parse_template()} of the template packages in the project folder (qc_hst/*.hst: the
    versions the project was made with); the ID is taken from version.xml, else from the file name."""
    out = {}
    folder = pathlib.Path(project_dir) / 'qc_hst'
    for z in sorted(folder.glob('*.hst')) if folder.is_dir() else []:
        try:
            with zipfile.ZipFile(z) as f:
                names = {n.lower(): n for n in f.namelist()}
                iface = next((names[n] for n in names if n.endswith('interface.xml')), None)
                if not iface:
                    continue
                tid = z.stem
                if 'version.xml' in names:
                    m = re.search(r'<id>\s*([^<\s]+)\s*</id>', f.read(names['version.xml']).decode('utf-8', 'replace'))
                    tid = m.group(1) if m else tid
                out[tid] = quad_project.parse_template(f.read(iface), z.name)
        except (zipfile.BadZipFile, OSError, quad_project.QuadError):
            continue
    return out


def _functional(pid, old, new):
    """A parameter decides about slots (dependencies) in either version."""
    return bool((old['params'].get(pid) or ('', None, []))[2] or (new['params'].get(pid) or ('', None, []))[2])


def _convert(value, old_type, new_type, entries):
    """A value of the old parameter type in the new one: yes/no -> 0/1 when the new choice has those entries."""
    if value is None:
        return None
    if old_type == 'BOOLEAN' and new_type == 'SELECT':
        v = '1' if quad_project._net_bool(value) else '0'
        return v if not entries or v in entries else None
    return value


def check_function(attrs, old, new):
    """One <device>: {'fixes': {attribute: value}, 'lost': [slot], 'hidden': [slot], 'review': [text],
    'unlinked_required': [slot], 'pinned': [param], 'look': [param]}."""
    out = {'fixes': {}, 'lost': [], 'hidden': [], 'review': [], 'unlinked_required': [], 'pinned': [], 'look': [],
           'unused': []}
    values = {k[4:]: v for k, v in attrs.items() if k.startswith('par_')}
    linked = {k[4:]: v for k, v in attrs.items() if k.startswith('tpl_') and v not in ('', '-')}
    if old:
        removed = [p for p in old['params'] if p not in new['params']]
        added = [p for p in new['params'] if p not in old['params']]
        for p in removed:
            if p not in values:
                continue
            cands = [a for a in added if old['params'][p][0] == new['params'][a][0]
                     and difflib.SequenceMatcher(None, p, a).ratio() >= RENAME_RATIO and 'par_' + a not in attrs]
            if len(cands) == 1:
                out['fixes']['par_' + cands[0]] = values[p]
                out['review'].append('parameter %s is %s in the newer template; its value %s is kept'
                                     % (p, cands[0], values[p]))
            else:
                out['review'].append('parameter %s (value %s) no longer exists in the newer template' % (p, values[p]))
        for p, (ntype, ndefault, _) in new['params'].items():
            if p not in old['params']:
                continue
            otype, odefault, _ = old['params'][p]
            if p in values:
                if otype != ntype:
                    v = _convert(values[p], otype, ntype, new['entries'].get(p))
                    if v is not None and v != values[p]:
                        out['fixes']['par_' + p] = v
                        out['review'].append('parameter %s became a choice: %s -> %s' % (p, values[p], v))
                    elif v is None:
                        out['review'].append('parameter %s changed type (%s -> %s); check its value %s'
                                             % (p, otype, ntype, values[p]))
                continue
            if odefault == ndefault or _convert(odefault, otype, ntype, new['entries'].get(p)) == ndefault:
                continue
            if _functional(p, old, new) and odefault is not None:
                v = _convert(odefault, otype, ntype, new['entries'].get(p))
                if v is not None and v != ndefault:
                    out['fixes']['par_' + p] = v
                    out['pinned'].append(p)
            else:
                out['look'].append(p)
        sub = attrs.get('subtpl', '')
        okeys, nkeys = old.get('subtemplate_keys') or [], new.get('subtemplate_keys') or []
        if sub.isdigit() and int(sub) < len(okeys) and okeys[int(sub)]:
            key = okeys[int(sub)]
            here = nkeys[int(sub)] if int(sub) < len(nkeys) else None
            if here != key:
                if nkeys.count(key) == 1:
                    out['fixes']['subtpl'] = str(nkeys.index(key))
                    out['review'].append('variant (subtemplate) %s is number %d in the newer template'
                                         % (sub, nkeys.index(key)))
                else:
                    out['review'].append('variant (subtemplate) %s is not found in the newer template' % sub)
    else:                                          # without the old template: yes/no values on a 0/1 choice
        for p, v in values.items():
            ptype = (new['params'].get(p) or ('',))[0]
            if ptype == 'SELECT' and v.strip().lower() in ('true', 'false'):
                c = _convert(v, 'BOOLEAN', 'SELECT', new['entries'].get(p))
                if c is not None:
                    out['fixes']['par_' + p] = c
                    out['review'].append('parameter %s holds a yes/no value but is a choice in the newer template: '
                                         '%s -> %s' % (p, v, c))
    effective = dict(values)
    effective.update({k[4:]: v for k, v in out['fixes'].items() if k.startswith('par_')})
    hidden = quad_project.hidden_slots(new, effective)
    out['unused'] = sorted(p for p in quad_project.hidden_parameters(new, effective) if effective.get(p, '') != '')
    sub = out['fixes'].get('subtpl', attrs.get('subtpl', ''))
    if sub.isdigit():                              # slots of other variants (used_on_subtemplate counts from 1)
        hidden |= {s for s, on in (new.get('used_on') or {}).items() if int(sub) + 1 not in on}
    defined = set(new['slots']) | set(new.get('internal') or [])
    for slot in sorted(linked):
        if slot not in defined:
            out['lost'].append(slot)
        elif slot in hidden:
            out['hidden'].append(slot)
    out['unlinked_required'] = [s for s in new['required']
                                if s not in linked and s not in hidden and (not old or s not in old['slots'])]
    return out


def analyse(project_dir, target_templates, source_templates=None):
    """The QuadClient functions of the project folder against the target templates: {'functions': n, 'checked',
    'not_installed': {template: n}, 'fixes': {device ID: {attribute: value}}, 'problems', 'needs_review',
    'summary'}. target_templates: quad_project.load_templates(<quad>/templates/data) of the target Expert;
    source_templates: the same of the Expert the project was made with, for templates its folder does not hold
    (Expert 4.4 keeps its standard templates in its own quad folder, not in the project)."""
    project_dir = pathlib.Path(project_dir)
    out = {'functions': 0, 'checked': 0, 'not_installed': {}, 'without_old_template': {}, 'fixes': {},
           'problems': [], 'needs_review': [], 'summary': {}}
    xml = project_dir / PROJECT_XML
    if not xml.is_file():
        return out
    text = xml.read_bytes().decode('utf-8-sig', 'replace')
    old_tpls = dict(source_templates or {})
    old_tpls.update(project_templates(project_dir))
    lost, hidden, review, unlinked, pinned, look, unused = {}, {}, {}, {}, {}, {}, {}
    for m in DEVICE.finditer(text):
        a = _attrs(m.group(0))
        tid, did = a.get('tpl'), a.get('id')
        if not tid or not did:
            continue
        out['functions'] += 1
        new = target_templates.get(tid)
        if new is None:
            out['not_installed'][tid] = out['not_installed'].get(tid, 0) + 1
            continue
        old = old_tpls.get(tid)
        if old is None:
            out['without_old_template'][tid] = out['without_old_template'].get(tid, 0) + 1
        out['checked'] += 1
        r = check_function(a, old, new)
        name = '%s (%s, template %s)' % (a.get('caption', '').split('\\')[-1] or did, did, tid)
        if r['fixes']:
            out['fixes'][did] = r['fixes']
        for slot in r['lost']:
            lost.setdefault(name, []).append(slot)
        for slot in r['hidden']:
            hidden.setdefault(name, []).append(slot)
        for t in r['review']:
            review.setdefault(t, []).append(name)
        for s in r['unlinked_required']:
            unlinked.setdefault((tid, s), []).append(name)
        for p in r['pinned']:
            pinned.setdefault((tid, p), []).append(name)
        for p in r['look']:
            look.setdefault(tid, set()).add(p)
        for p in r['unused']:
            unused.setdefault((tid, p), []).append(name)
    for name, slots in sorted(lost.items()):
        out['problems'].append('QuadClient function %s: slot(s) %s no longer exist in the newer template; their '
                               'links are lost' % (name, ', '.join(slots)))
    for name, slots in sorted(hidden.items()):
        out['problems'].append('QuadClient function %s: linked slot(s) %s would be hidden by a parameter in the newer '
                               'template, and QuadConfig drops hidden links; check its parameters'
                               % (name, ', '.join(slots)))
    for t, names in sorted(review.items()):
        out['needs_review'].append({'what': 'QuadClient: ' + t, 'objects': sorted(names)})
    for (tid, p), names in sorted(pinned.items()):
        out['needs_review'].append({'what': 'QuadClient template %s: parameter %s has another default in the newer '
                                            'template and decides which slots are used; the old default is written '
                                            'into the function(s), so they keep their links' % (tid, p),
                                    'objects': sorted(names)})
    for (tid, s), names in sorted(unlinked.items()):
        out['needs_review'].append({'what': 'QuadClient template %s: new required slot %s is not linked (QuadConfig '
                                            'warns; link it if the function should use it)' % (tid, s),
                                    'objects': sorted(names)})
    out['summary'] = {'functions': out['functions'], 'checked': out['checked'],
                      'with_changes': len(out['fixes']), 'links_lost': sum(len(v) for v in lost.values()),
                      'links_hidden': sum(len(v) for v in hidden.values()),
                      'parameters_unused': {'%s %s' % k: len(v) for k, v in sorted(unused.items())},
                      'look_from_target': {t: sorted(v) for t, v in sorted(look.items())}}
    return out


def _set_attrs(tag, values):
    for k, v in values.items():
        v = v.replace('&', '&amp;').replace('"', '&quot;').replace('<', '&lt;')
        pat = re.compile(r'(\s%s=")[^"]*(")' % re.escape(k))
        if pat.search(tag):
            tag = pat.sub(lambda m: m.group(1) + v + m.group(2), tag, count=1)
        else:
            end = len(tag) - (2 if tag.endswith('/>') else 1)
            head = tag[:end].rstrip()
            tag = head + ' %s="%s"' % (k, v) + tag[len(head):]
    return tag


def apply(project_dir, fixes):
    """Write the fixes into the project folder's quadconfig/project.xml (only the attributes of those functions
    change; the rest of the file stays byte for byte). Returns the number of functions changed."""
    xml = pathlib.Path(project_dir) / PROJECT_XML
    if not fixes or not xml.is_file():
        return 0
    raw = xml.read_bytes()
    bom = raw.startswith(b'\xef\xbb\xbf')
    text = raw.decode('utf-8-sig')
    done = [0]

    def repl(m):
        a = _attrs(m.group(0))
        f = fixes.get(a.get('id')) if a.get('tpl') else None
        if not f:
            return m.group(0)
        done[0] += 1
        return _set_attrs(m.group(0), f)
    text = DEVICE.sub(repl, text)
    xml.write_bytes((b'\xef\xbb\xbf' if bom else b'') + text.encode('utf-8'))
    return done[0]


# ------------------------------------------------------------------------------------------------ self-test

def _iface(slots, params, subs=(), required_false=()):
    x = ['<template>']
    x += ['<slot id="%s"%s/>' % (s, ' required="false"' if s in required_false else '') for s in slots]
    for pid, (ptype, default, deps, entries) in params.items():
        x.append('<parameter id="%s" type="%s"%s>' % (pid, ptype, '' if default is None else ' default="%s"' % default))
        x += ['<entry id="%s"/>' % e for e in entries]
        x += ['<dependency id="%s" %s="%s"/>' % d for d in deps]
        x.append('</parameter>')
    if subs:
        x.append('<subtemplates>%s</subtemplates>' % ''.join('<subtemplate text="%s"/>' % s for s in subs))
    x.append('</template>')
    return ''.join(x)


def run_self_test():
    import tempfile
    checks = []
    old = _iface(['slot_a', 'slot_dim'],
                 {'par_mode': ('SELECT', '1', [('slot_dim', 'visible_selection', '1')], ['0', '1']),
                  'par_icon': ('STRING', 'blue', [], []), 'par_minxvalue': ('INT', '0', [], []),
                  'par_modify': ('BOOLEAN', 'false', [], [])}, subs=['#a', '#b'])
    new = _iface(['slot_a', 'slot_dim', 'slot_pin'],
                 {'par_mode': ('SELECT', '0', [('slot_dim', 'visible_selection', '1')], ['0', '1']),
                  'par_icon': ('STRING', 'grey', [], []), 'par_minvalue': ('INT', '0', [], []),
                  'par_modify': ('SELECT', '0', [], ['0', '1']),
                  'par_use_pin': ('BOOLEAN', 'false', [('slot_pin', 'visible_on', 'true')], [])},
                 subs=['#new', '#a', '#b'])
    xml = ('﻿<?xml version="1.0" encoding="utf-8"?><project><devices>'
           '<device id="10" caption="R\\Lamp" tpl="9-1" subtpl="1" tpl_slot_a="100" tpl_slot_dim="101" />'
           '<device id="11" caption="R\\Other" tpl="9-1" subtpl="0" tpl_slot_a="102" par_par_minxvalue="5" '
           'par_par_modify="true" />'
           '<device id="12" caption="R\\Old" tpl="9-2" tpl_slot_gone="103" />'
           '<device id="13" caption="R\\Missing" tpl="9-3" tpl_slot_a="104" />'
           '</devices></project>')
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        proj = t / 'P'
        (proj / 'quadconfig').mkdir(parents=True)
        (proj / PROJECT_XML).write_bytes(xml.encode('utf-8'))
        (proj / 'qc_hst').mkdir()
        for tid, iface in (('9-1', old), ('9-2', _iface(['slot_gone'], {}))):
            with zipfile.ZipFile(proj / 'qc_hst' / (tid + '.hst'), 'w') as z:
                z.writestr('version.xml', '<header><id>%s</id><version>1</version></header>' % tid)
                z.writestr('interface.xml', iface)
        target = {'9-1': quad_project.parse_template(new), '9-2': quad_project.parse_template(_iface(['slot_new'], {}))}
        r = analyse(proj, target)
        f = r['fixes']
        checks += [
            ('a slot-deciding parameter left at its default keeps the old default (else the dim link is dropped)',
             f['10'].get('par_par_mode') == '1' and r['summary']['links_hidden'] == 0),
            ('a look-only parameter takes the newer default', 'par_par_icon' not in f['10']
             and r['summary']['look_from_target'] == {'9-1': ['par_icon']}),
            ('the variant is matched by its text key when renumbered', f['10'].get('subtpl') == '2'
             and f['11'].get('subtpl') == '1'),
            ('a renamed parameter keeps its value under the new name', f['11'].get('par_par_minvalue') == '5'),
            ('a yes/no parameter that became a 0/1 choice is converted', f['11'].get('par_par_modify') == '1'),
            ('a new slot hidden by default is not reported as unlinked', not any('slot_pin' in n['what']
                                                                                 for n in r['needs_review'])),
            ('a linked slot that is gone in the newer template is a problem',
             any('slot_gone' in p and 'no longer exist' in p for p in r['problems'])),
            ('a template the target has not installed is left to the package check',
             r['not_installed'] == {'9-3': 1} and r['functions'] == 4 and r['checked'] == 3),
        ]
        n = apply(proj, f)
        out = (proj / PROJECT_XML).read_bytes()
        txt = out.decode('utf-8-sig')
        checks.append(('apply writes only the attributes of the changed functions (BOM and the rest unchanged)',
                       n == 2 and out.startswith(b'\xef\xbb\xbf')
                       and '<device id="10" caption="R\\Lamp" tpl="9-1" subtpl="2" tpl_slot_a="100" tpl_slot_dim="101"'
                           ' par_par_mode="1" />' in txt
                       and '<device id="12" caption="R\\Old" tpl="9-2" tpl_slot_gone="103" />' in txt))
        r2 = analyse(proj, target)
        checks.append(('after apply nothing is left to fix for the changed functions',
                       '10' not in r2['fixes'] or set(r2['fixes']['10']) <= {'subtpl'}))
        t3 = quad_project.parse_template('<template><slot id="slot_a"/><slot id="slot_pin" used_on_subtemplate="2"/>'
                                         '<subtemplates><subtemplate text="#x"/><subtemplate text="#y"/></subtemplates>'
                                         '</template>')
        r3 = check_function({'tpl': '9-4', 'subtpl': '0', 'tpl_slot_a': '1'}, None, t3)
        r4 = check_function({'tpl': '9-4', 'subtpl': '1', 'tpl_slot_a': '1'}, None, t3)
        r5 = check_function({'tpl': '9-4', 'subtpl': '0', 'tpl_slot_pin': '1'}, None, t3)
        checks.append(('a slot used on other variants only: not required here, and a link on it is a problem',
                       r3['unlinked_required'] == [] and r4['unlinked_required'] == ['slot_pin']
                       and r5['hidden'] == ['slot_pin']))
    t6 = quad_project.parse_template(_iface(['slot_dim'], {
        'par_mode': ('SELECT', '1', [('par_on', 'visible_selection', '1')], ['0', '1', '2']),
        'par_preset': ('BOOLEAN', 'true', [('par_comfort', 'visible_on', 'true')], []),
        'par_on': ('TEXT', '#ON', [], []), 'par_comfort': ('INTEGER', '21', [], [])}))
    r6 = check_function({'tpl': '9-5', 'par_par_mode': '2', 'par_par_on': 'ON', 'par_par_preset': 'false',
                         'par_par_comfort': '21'}, None, t6)
    r7 = check_function({'tpl': '9-5', 'par_par_mode': '1', 'par_par_on': 'ON'}, None, t6)
    checks.append(('a parameter value the function\'s own settings hide is reported as unused, not as lost',
                   r6['unused'] == ['par_comfort', 'par_on'] and r7['unused'] == [] and not r6['lost']))
    t8 = quad_project.parse_template('<template><slots><slot id="slot_red"/>'
                                     '<internal id="slot_color" connect="storage.id_input" dtype="22"/></slots></template>')
    r8 = check_function({'tpl': '1-120', 'tpl_slot_red': '1', 'tpl_slot_color': '2', 'tpl_slot_none': '3'}, None, t8)
    checks.append(('a link on a slot the template defines as <internal> (template 1-120\'s colour slots) is kept, '
                   'not reported as lost', r8['lost'] == ['slot_none']))
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(checks), len(failed)))
    return not failed


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        sys.exit(0 if run_self_test() else 1)
    print(__doc__)
