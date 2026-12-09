#!/usr/bin/env python3
"""What a program download needs from outside before it can be rebuilt, and how each need is resolved.

The inventory comes from the input itself: its runtime records and the files compiled into it (PRG.DAT, a decoded
folder or an HST). Every dependency is compared with the local Expert installation and with files the user
supplied, by definition and version, not by file name or ID alone:

  logic_module           records 5001-5012 in the input against logik.dat, Expert's logic/*.hsl, supplied .hsl
  quadclient_template    <template id version> in CLIENT_PROJECT.XML against quad/templates/data/<id>/version.xml
                         and the slots that the project's devices connect against its interface.xml
  quadclient_plugin      <plugin id version> against quad/plugins/data/<id>/version.xml
  quadclient_symbol      icon files the menu and the buttons name (ico, ico_up, ico_down) against the installed and
                         compiled icon sets; symbol packages by the "<id>_" prefix of their icon names
  quadclient_design      CLIENT/DESIGN_<n>/CLIENT_DESIGN.XML against quad/client/design_<n>/client_design.xml
  visualisation_design   the HomeServer design (8012) against Expert's designs and supplied design folders

Supplied files go into a dependency folder (init_folder writes it with a README):

  <deps>/hsl/                      <ID>_<name>.hsl logic modules
  <deps>/designs/                  <Design>/client.hsc with ico/ and visubg/
  <deps>/quadclient/templates/     <id>.hst packages or <id>/ folders (version.xml, interface.xml)
  <deps>/quadclient/plugins/       <id>.hsp packages or <id>/ folders
  <deps>/quadclient/symbols/       <id>.hsm packages or .zip icon sets

Nothing is downloaded and nothing is substituted silently: a supplied file whose definition differs from the input
is reported as supplied_differs and used only because the user put it there.

  python3 dependencies.py INPUT --expert "<Expert program folder>" [--deps DIR] [--init] [--manifest FILE]
          [--deps-policy ask|continue|rebuild|stop] [--design-dir DIR] [--hsl-dir DIR]
  python3 dependencies.py --self-test
"""
import argparse
import io
import json
import pathlib
import re
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import logic_library  # noqa: E402
import project_model  # noqa: E402
import visu_design    # noqa: E402

TOOL = 'dependencies'
TOOL_VERSION = '0.1.0'
SCHEMA = 'gira-dependency-manifest'
SCHEMA_VERSION = 1
QC = 'OPT/QUAD/'

SUBDIRS = {'hsl': 'hsl', 'designs': 'designs', 'templates': 'quadclient/templates',
           'plugins': 'quadclient/plugins', 'symbols': 'quadclient/symbols'}
POLICIES = ('ask', 'continue', 'rebuild', 'stop')
CANCELLED = 5                 # exit status of reconstruct.py / this tool when the user cancels or policy stop
OPEN_STATES = ('missing', 'differs', 'supplied_differs')

README = """Dependency folder for the Gira HomeServer recovery workflow (step 03).

Put files here that the program download needs but your Expert installation lacks. The workflow rescans this
folder each time; the input is not extracted or decoded again for a rescan.

  hsl/                   logic modules: <ID>_<name>.hsl (from the original project's hs_logic folder or from
                         the module author)
  designs/               HomeServer visualisation designs: one folder per design with client.hsc, ico/, visubg/
                         (from the original project folder or another Expert installation)
  quadclient/templates/  QuadClient function templates: <id>.hst packages (from the original project's qc_hst
                         folder) or unpacked <id>/ folders with version.xml and interface.xml
  quadclient/plugins/    QuadClient plug-ins: <id>.hsp packages (qc_hsp folder) or unpacked <id>/ folders
  quadclient/symbols/    QuadClient symbol packages: <id>.hsm packages (qc_hsm folder) or .zip icon sets

Each file is checked against the definition compiled into the input. A file with another definition or version
is reported; it is never replaced by a download. These files may be vendor or third-party content: keep them on
your own machine.
"""


# --------------------------------------------------------------------------- small readers

def _xml_version(data):
    """(id, version) from a version.xml header (template, plug-in or symbol package)."""
    text = data.decode('utf-8-sig', 'replace') if isinstance(data, bytes) else data
    i = re.search(r'<id>\s*([^<]+?)\s*</id>', text)
    v = re.search(r'<version>\s*([^<]+?)\s*</version>', text)
    return (i.group(1) if i else None), (v.group(1) if v else None)


def _slots(data):
    """Every slot a function can connect: <slot id> and <internal id> (QuadConfig's own slots, such as the colour
    slots of template 1-120)."""
    text = data.decode('utf-8-sig', 'replace') if isinstance(data, bytes) else data
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    return sorted(set(re.findall(r'<(?:slot|internal)\b[^>]*\bid="([^"]+)"', text)))


def _norm_xml(data):
    """XML compared as content: comments, the BOM and white space between tags removed."""
    text = data.decode('utf-8-sig', 'replace')
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    return re.sub(r'>\s+<', '><', text).strip()


def _icon_name(member):
    """An icon file name without its folder and without a symbol package prefix like '5-100_'."""
    base = member.rsplit('/', 1)[-1]
    m = re.match(r'^(\d+-\d+)_(.+)$', base)
    return (m.group(2), m.group(1)) if m else (base, None)


def _zip_names(data):
    try:
        return zipfile.ZipFile(io.BytesIO(data)).namelist()
    except (zipfile.BadZipFile, OSError):
        return []


def inside(path, folder):
    try:
        pathlib.Path(path).resolve().relative_to(pathlib.Path(folder).resolve())
        return True
    except ValueError:
        return False


def quad_root(expert_root):
    """Expert's quad folder (<drive>/users/<Public|user>/Documents/Gira/<program folder name>/quad; in an unpacked
    installer $DOCUMENTS/Gira/HS+FS Experte <version>/quad), or None."""
    if not expert_root:
        return None
    program = pathlib.Path(expert_root).resolve()
    if (program / '$DOCUMENTS').is_dir():               # an installer unpacked with expert_unpack.py
        return next((d / 'quad' for d in logic_library.documents_dirs(program) if (d / 'quad').is_dir()), None)
    drive = program.parents[2] if len(program.parents) > 2 else program
    rel = pathlib.Path('Documents', 'Gira', program.name, 'quad')
    cands = [drive / 'users' / 'Public' / rel, drive / 'Users' / 'Public' / rel]
    for users in (drive / 'users', drive / 'Users'):
        if users.is_dir():
            cands += sorted(p / rel for p in users.iterdir() if p.is_dir())
    return next((c for c in cands if c.is_dir()), None)


# --------------------------------------------------------------------------- the dependency folder

def init_folder(deps):
    """Create the dependency folder and its subfolders; never overwrites a file. Returns the folder."""
    deps = pathlib.Path(deps)
    for sub in SUBDIRS.values():
        (deps / sub).mkdir(parents=True, exist_ok=True)
    readme = deps / 'README.txt'
    if not readme.exists():
        readme.write_text(README, 'utf-8')
    return deps


def _packages(folder, suffixes):
    """{id: {'version', 'path', 'files': {name: bytes}}} of packages (zip files with version.xml) and unpacked
    <id>/ folders in a supplied folder. Only version.xml, interface.xml and design XML are read."""
    out = {}
    folder = pathlib.Path(folder) if folder else None
    if not folder or not folder.is_dir():
        return out
    for p in sorted(folder.iterdir()):
        files = {}
        if p.is_file() and p.suffix.lower() in suffixes:
            try:
                z = zipfile.ZipFile(p)
            except (zipfile.BadZipFile, OSError):
                continue
            for n in z.namelist():
                if n.lower() in ('version.xml', 'interface.xml') or n.lower().startswith('xaml/') \
                        or n.lower().endswith(('.xaml',)):
                    files[n] = z.read(n) if not n.endswith('/') else b''
            names = z.namelist()
        elif p.is_dir():
            for n in ('version.xml', 'interface.xml'):
                if (p / n).is_file():
                    files[n] = (p / n).read_bytes()
            names = [f.relative_to(p).as_posix() for f in p.rglob('*') if f.is_file()]
        else:
            continue
        pid, ver = _xml_version(files['version.xml']) if 'version.xml' in files else (None, None)
        pid = pid or p.stem
        out.setdefault(pid, {'version': ver, 'path': p, 'files': files, 'names': names})
    return out


def _installed_packages(quad, kind):
    out = {}
    data = quad / kind / 'data' if quad else None
    if not data or not data.is_dir():
        return out
    for d in sorted(p for p in data.iterdir() if p.is_dir()):
        files = {n: (d / n).read_bytes() for n in ('version.xml', 'interface.xml') if (d / n).is_file()}
        pid, ver = _xml_version(files['version.xml']) if 'version.xml' in files else (None, None)
        out[pid or d.name] = {'version': ver, 'path': d, 'files': files}
    return out


def _installed_icons(quad):
    """{icon name: [where]} of every icon set in Expert's quad/client/design_<n> folders."""
    out = {}
    root = quad / 'client' if quad else None
    if not root or not root.is_dir():
        return out
    for z in sorted(root.glob('design_*/icons*.zip')):
        for n in _zip_names(z.read_bytes()):
            name, pkg = _icon_name(n)
            out.setdefault(name, []).append(('%s/%s' % (z.parent.name, z.name), pkg))
    return out


# --------------------------------------------------------------------------- inventory

def _fields(line):
    return logic_library.split_fields(line)


def _object_labels(files):
    """runtime object ID -> QuadClient caption, from TRANS_KO (source -> runtime) and the device connections."""
    client = files.get(QC + 'CLIENT/CLIENT_PROJECT.XML')
    trans = files.get(QC + 'SYSTEM/TRANS_KO.TXT') or b''
    src_rt = {}
    for line in trans.decode('latin-1').splitlines():
        p = line.strip().split('|')
        if len(p) >= 2 and p[0].isdigit() and p[1].isdigit():
            src_rt[p[0]] = p[1]
    out = {}
    if client:
        for dev in re.finditer(r'<device\b[^>]*\btxt="([^"]*)"[^>]*>(.*?)</device>', client.decode('utf-8-sig'), re.S):
            for tag in re.findall(r'<connect\b[^>]*\btag="(\d+)"', dev.group(2)):
                out.setdefault(src_rt.get(tag, tag), dev.group(1))
    return out


def _item(kind, ident, **kw):
    it = {'kind': kind, 'id': ident, 'name': None, 'version': None, 'category': None, 'state': None,
          'found_at': None, 'definition_check': None, 'required_by': [], 'why': None, 'place_in': None,
          'without_it': None, 'can_continue': True, 'rebuild': {'possible': False}, 'resolution': None}
    it.update(kw)
    return it


def _logic_items(records, files, library, supplied, deps):
    defs = logic_library.runtime_modules(records)
    states = logic_library.check(records, library) if library is not None else {}
    labels = _object_labels(files)
    users = {}
    for inst in project_model.read(records, '4.4')['logic']['instances']:
        users.setdefault(inst['module'], []).append(inst)
    used = {f[2] for f in (_fields(l) for l in records if l.startswith('6001|')) if len(f) > 2}
    out = []
    # a runtime carries the definition of every built-in module; only the modules logic instances use are needs
    for m in sorted(used, key=lambda x: int(x) if x.isdigit() else 0):
        row = _fields(defs[m][0]) if m in defs else []
        lib = (library or {}).get(m)
        st = states.get(m) if library is not None else None
        if st == 'generated':
            category = 'generated'
        elif lib is not None:
            category = 'native' if lib['source'] == 'logik.dat' else 'external'
        else:
            category = 'custom'
        insts = users.get(m, [])
        objs = sorted({x.get('object') for i in insts for x in i.get('inputs', []) + i.get('outputs', [])
                       if x.get('object')}, key=int)
        it = _item('logic_module', m, name=(lib or {}).get('name'), category=category,
                   inputs=int(row[2]) if len(row) > 3 and row[2].isdigit() else None,
                   outputs=int(row[3]) if len(row) > 3 and row[3].isdigit() else None,
                   defined_in_input=m in defs, place_in=str(pathlib.Path(deps, SUBDIRS['hsl'])) if deps else None)
        it['required_by'] = [{'logic_instances': len(insts), 'instance_ids': [i['id'] for i in insts][:20],
                              'linked_objects': [{'object': o, 'label': labels.get(o)} for o in objs][:40],
                              'linked_object_count': len(objs)}]
        it['why'] = '%d logic instance(s) use module %s; %d object(s) are linked to them' % (len(insts), m, len(objs))
        if library is None:
            it['state'] = 'unknown'
            it['definition_check'] = 'no Expert installation given (--expert)'
        elif st in ('built-in', 'installed'):
            it['state'] = 'available'
            it['found_at'] = lib['source']
            it['definition_check'] = 'definition rows equal to the input'
        elif st == 'generated':
            it['state'] = 'generated'
            it['definition_check'] = 'used only by logic that QuadConfig generates on every compile'
        else:
            it['state'] = 'differs' if st == 'differs' else 'missing'
            if st == 'differs':
                it['found_at'] = lib['source']
                it['definition_check'] = 'same ID, other definition rows than the input (another version)'
            if m in supplied:
                same = m in defs and [logic_library.norm(r) for r in supplied[m]['rows']] == \
                    [logic_library.norm(r) for r in defs[m]]
                it['state'] = 'supplied' if same else 'supplied_differs'
                it['found_at'] = str(supplied[m]['path'])
                it['name'] = supplied[m]['name']
                it['definition_check'] = 'supplied file %s the definition in the input' % (
                    'matches' if same else 'does NOT match' if m in defs else 'cannot be compared with (not in)')
        if it['state'] in ('missing', 'supplied_differs', 'differs'):
            it['rebuild'] = {'possible': m in defs and lib is None,
                             'how': 'HSL candidate from the compiled definition (records 5001-5012); its module '
                                    'name and input/output names are not compiled, so they are invented'
                             if m in defs and lib is None else None}
            if it['state'] == 'differs':
                it['without_it'] = ('Expert compiles its own version (%s) of module %s. Its behaviour may differ '
                                    'from the original; not measured.' % (lib['source'], m))
            elif it['state'] == 'supplied_differs':
                it['without_it'] = 'the supplied file is used as supplied; its behaviour may differ from the original'
            elif m in defs:
                it['without_it'] = ('without the file or a rebuilt candidate, Expert reports the module as unknown '
                                    'and the %d logic instance(s) cannot be compiled' % len(insts))
            else:
                it['without_it'] = 'neither installed nor defined in the input: these logic instances cannot be rebuilt'
                it['can_continue'] = True
        out.append(it)
    return out


def _template_items(client, quad, supplied, deps):
    text = client.decode('utf-8-sig', 'replace')
    installed = _installed_packages(quad, 'templates')
    devices = {}
    for d in re.finditer(r'<device\b([^>]*\btemplate="([^"]+)"[^>]*)>(.*?)</device>', text, re.S):
        tid = d.group(2).split('_', 1)[0]
        txt = re.search(r'\btxt="([^"]*)"', d.group(1))
        devices.setdefault(tid, []).append({'device': re.search(r'\bid="([^"]*)"', d.group(1)).group(1),
                                            'text': txt.group(1) if txt else None,
                                            'slots': re.findall(r'<connect\b[^>]*\bslot="([^"]+)"', d.group(3))})
    out = []
    declared = {m.group(1): (m.group(2), m.group(3)) for m in
                re.finditer(r'<template\b[^>]*\bid="([^"]+)"[^>]*\bname="([^"]*)"[^>]*\bversion="([^"]*)"', text)}
    for tid in sorted(set(declared) | set(devices), key=_id_key):
        name, ver = declared.get(tid, (None, None))
        devs = devices.get(tid, [])
        used_slots = sorted({s for d in devs for s in d['slots']})
        it = _item('quadclient_template', tid, name=name, version=ver, category='quadclient',
                   place_in=str(pathlib.Path(deps, SUBDIRS['templates'])) if deps else None)
        it['required_by'] = [{'devices': len(devs), 'examples': [d['text'] for d in devs][:10],
                              'slots_connected': used_slots}]
        it['why'] = '%d QuadClient device(s) are built from function template %s' % (len(devs), tid)
        it['state'], it['found_at'], it['definition_check'] = _compare_package(
            tid, ver, used_slots, installed, supplied, quad is not None)
        it['without_it'] = ('QuadConfig cannot compile these %d device(s); Expert 4.13 does not open a project '
                            'whose templates are not installed (step 06). Expert 4.4 with the template in the '
                            "project's qc_hst folder: not measured." % len(devs)) \
            if it['state'] in OPEN_STATES else None
        if it['state'] == 'differs':
            it['without_it'] = ('the installed template %s; QuadConfig compiles these %d device(s) with it. Effect '
                                'not measured.' % ('lacks slot(s) these devices connect'
                                                   if 'not defined' in (it['definition_check'] or '')
                                                   else 'has another version', len(devs)))
        out.append(it)
    return out


def _id_key(x):
    return [int(p) if p.isdigit() else 0 for p in re.split(r'[-_]', x)]


def _compare_package(pid, ver, used_slots, installed, supplied, have_install):
    """(state, found_at, definition_check) of a template or plug-in: version equal, and for templates every slot
    the project connects present in the interface."""
    def judge(pkg):
        notes = []
        same = pkg['version'] == ver if ver else None
        notes.append('version %s, input %s' % (pkg['version'], ver))
        slots_ok = True
        if used_slots and 'interface.xml' in pkg['files']:
            have = set(_slots(pkg['files']['interface.xml']))
            lack = [s for s in used_slots if s not in have]
            slots_ok = not lack
            notes.append('all %d connected slot(s) defined' % len(used_slots) if slots_ok
                         else 'slot(s) not defined: %s' % ', '.join(lack))
        return (same is not False) and slots_ok, '; '.join(notes)
    if pid in installed:
        ok, note = judge(installed[pid])
        if ok:
            return 'available', str(installed[pid]['path']), note
        if pid in supplied:
            ok2, note2 = judge(supplied[pid])
            return ('supplied' if ok2 else 'supplied_differs'), str(supplied[pid]['path']), \
                'installed: %s; supplied: %s' % (note, note2)
        return 'differs', str(installed[pid]['path']), note
    if pid in supplied:
        ok, note = judge(supplied[pid])
        return ('supplied' if ok else 'supplied_differs'), str(supplied[pid]['path']), note
    return ('missing' if have_install else 'unknown'), None, \
        'not installed' if have_install else 'no Expert quad folder found (--expert)'


def _plugin_items(client, files, quad, supplied, deps):
    text = client.decode('utf-8-sig', 'replace')
    installed = _installed_packages(quad, 'plugins')
    inst = {}
    for k in files:
        m = re.match(re.escape(QC) + r'PLUGINS/PROJECT/(\d+-\d+)_(\d+)\.XML$', k)
        if m:
            inst.setdefault(m.group(1), []).append(m.group(2))
    out = []
    for m in re.finditer(r'<plugin\b[^>]*\bid="([^"]+)"[^>]*\bname="([^"]*)"[^>]*\bversion="([^"]*)"', text):
        pid, name, ver = m.groups()
        it = _item('quadclient_plugin', pid, name=name, version=ver, category='quadclient',
                   place_in=str(pathlib.Path(deps, SUBDIRS['plugins'])) if deps else None)
        n = len(inst.get(pid, []))
        it['required_by'] = [{'plugin_instances': n, 'instance_ids': sorted(inst.get(pid, []), key=int)[:20]}]
        it['why'] = '%d QuadClient plug-in instance(s) of "%s" are configured' % (n, name)
        it['state'], it['found_at'], it['definition_check'] = _compare_package(pid, ver, [], installed, supplied,
                                                                               quad is not None)
        if it['state'] in ('missing', 'supplied_differs'):
            it['without_it'] = ('QuadConfig cannot configure or compile the %d instance(s); their pages are '
                                'missing in the QuadClient. The compiled plug-in assembly in the input is not '
                                'enough for QuadConfig.' % n)
        elif it['state'] == 'differs':
            it['without_it'] = 'QuadConfig compiles with the installed version; effect not measured'
        out.append(it)
    return out


def _symbol_items(client, files, quad, supplied, deps):
    """Icons the QuadClient menu and buttons name, and the symbol packages (icon name prefixes) they come from."""
    text = client.decode('utf-8-sig', 'replace')
    users = {}
    for el in re.finditer(r'<(\w+)\b([^>]*)>', text):
        for icon in re.findall(r'\bico(?:_up|_down)?="([^"]+)"', el.group(2)):
            cap = re.search(r'\btxt1?="([^"]*)"', el.group(2))
            users.setdefault(icon, []).append('%s "%s"' % (el.group(1), cap.group(1) if cap else ''))
    compiled = {}
    for k, data in files.items():
        if k.startswith(QC + 'CLIENT/') and k.endswith('.ZIP') and 'ICONS' in k:
            for n in _zip_names(data):
                name, pkg = _icon_name(n)
                compiled.setdefault(name, []).append((k[len(QC):], pkg))
    installed = _installed_icons(quad)
    sup = {}
    for pid, pkg in supplied.items():
        for n in pkg.get('names', []):
            name, _ = _icon_name(n)
            sup.setdefault(name, []).append(str(pkg['path']))
    out = []
    pkgs = {}
    for icon in sorted(users):
        bare = _icon_name(icon)[0]                      # the project may name it with its package: 5-100_<name>
        where_c = compiled.get(icon, []) or compiled.get(bare, [])
        for _, pkg in where_c:
            if pkg:
                pkgs.setdefault(pkg, set()).add(icon)
        it = _item('quadclient_symbol', icon, name=icon, category='quadclient',
                   place_in=str(pathlib.Path(deps, SUBDIRS['symbols'])) if deps else None)
        it['required_by'] = [{'elements': len(users[icon]), 'examples': users[icon][:10]}]
        it['why'] = 'named by %d QuadClient menu item(s) or button(s)' % len(users[icon])
        if icon in installed or bare in installed:
            it['state'], it['found_at'] = 'available', (installed.get(icon) or installed[bare])[0][0]
        elif icon in sup or bare in sup:
            it['state'], it['found_at'] = 'supplied', (sup.get(icon) or sup[bare])[0]
        elif quad is None:
            it['state'] = 'unknown'
        else:
            it['state'] = 'missing'
            it['without_it'] = ('QuadConfig does not find the icon; how the QuadClient shows the element without '
                                'it is not measured')
        it['definition_check'] = 'by file name; %s' % ('also compiled into the input (%s)' % where_c[0][0]
                                                       if where_c else 'not compiled into the input')
        out.append(it)
    for pkg in sorted(pkgs, key=_id_key):
        have = [n for n in pkgs[pkg] if n in installed or _icon_name(n)[0] in installed]
        it = _item('quadclient_symbol_package', pkg, category='quadclient',
                   place_in=str(pathlib.Path(deps, SUBDIRS['symbols'])) if deps else None)
        it['required_by'] = [{'icons': sorted(pkgs[pkg])[:20], 'icon_count': len(pkgs[pkg])}]
        it['why'] = '%d icon(s) the project uses come from symbol package %s' % (len(pkgs[pkg]), pkg)
        it['state'] = 'unknown' if quad is None else 'available' if len(have) == len(pkgs[pkg]) else \
            'supplied' if pkg in supplied else 'missing'
        it['definition_check'] = '%d of %d icon(s) installed' % (len(have), len(pkgs[pkg]))
        if it['state'] == 'missing':
            it['without_it'] = 'see the icons of this package; effect not measured'
        out.append(it)
    return out


def _quad_design_items(files, quad):
    out = []
    for k in sorted(files):
        m = re.match(re.escape(QC) + r'CLIENT/DESIGN_(\d+)/CLIENT_DESIGN\.XML$', k)
        if not m:
            continue
        n = m.group(1)
        it = _item('quadclient_design', 'design_' + n, category='quadclient')
        it['required_by'] = [{'selected_in_input': True}]
        it['why'] = 'QuadClient design %s is selected in the input' % n
        inst = quad / 'client' / ('design_' + n) / 'client_design.xml' if quad else None
        if quad is None:
            it['state'] = 'unknown'
        elif inst is None or not inst.is_file():
            it['state'] = 'missing'
            it['without_it'] = 'QuadConfig cannot select this design; the QuadClient falls back to another (not measured)'
        elif _norm_xml(inst.read_bytes()) == _norm_xml(files[k]):
            it['state'], it['found_at'] = 'available', str(inst)
            it['definition_check'] = 'design XML equal to the compiled one'
        else:
            it['state'], it['found_at'] = 'differs', str(inst)
            it['definition_check'] = 'design XML differs from the compiled one'
            it['without_it'] = 'QuadConfig compiles the installed design: colours and skins may differ'
        out.append(it)
    return out


def _visu_design_item(records, files, expert_root, design_dirs, deps):
    head = next((_fields(l) for l in records if l.startswith('8012|')), None)
    if head is None:
        return []
    design = head[2].strip('"')
    it = _item('visualisation_design', design, name=head[3].strip('"'), category='visualisation',
               place_in=str(pathlib.Path(deps, SUBDIRS['designs'])) if deps else None)
    images = sum(1 for k in files if k.upper().startswith(design.upper() + '/'))
    pages = sum(1 for l in records if l.startswith('8014|'))
    it['required_by'] = [{'design_title': it['name'], 'images_in_input': images, 'menu_pages': pages}]
    it['why'] = 'the HomeServer visualisation uses design %s (%d image(s) in the input)' % (design, images)
    det = visu_design.detect(records, expert_root, design_dirs) if expert_root else None
    hsc = det[4] if det else None
    if not expert_root:
        it['state'] = 'unknown'
    elif hsc is None:
        it['state'] = 'missing'
        it['without_it'] = ("the template's design is kept: design and visualisation records differ from the "
                            'original (measured on a demo project, BENCHMARK.md)')
    else:
        it['state'] = 'available' if inside(hsc, expert_root) else 'supplied'
        it['found_at'] = str(hsc)
        it['definition_check'] = 'client.hsc names design %s' % design
    return [it]


def inventory(records, files, expert_root=None, deps=None, design_dirs=(), hsl_dirs=()):
    """Every dependency of the input with its state. records and files are those of prg_to_hs3.load_source."""
    deps = pathlib.Path(deps) if deps else None
    hsl = list(hsl_dirs or ()) + ([deps / SUBDIRS['hsl']] if deps else [])
    designs = list(design_dirs or ()) + ([deps / SUBDIRS['designs']] if deps else [])
    supplied_hsl = {}
    for d in hsl:
        for f in sorted(pathlib.Path(d).glob('*.[hH][sS][lL]')) if pathlib.Path(d).is_dir() else []:
            mid = f.name.split('_', 1)[0]
            if mid.isdigit() and mid not in supplied_hsl:
                mod = logic_library.parse_hsl(mid, f.read_bytes().decode('latin-1'), f.name)
                supplied_hsl[mid] = {'path': f, 'name': mod['name'], 'rows': mod['rows']}
    library = logic_library.build(expert_root) if expert_root else None
    quad = quad_root(expert_root)
    items = _logic_items(records, files, library, supplied_hsl, deps)
    items += _visu_design_item(records, files, expert_root, designs, deps)
    client = files.get(QC + 'CLIENT/CLIENT_PROJECT.XML')
    if client:
        sup = lambda k, sfx: _packages(deps / SUBDIRS[k], sfx) if deps else {}
        items += _template_items(client, quad, sup('templates', ('.hst',)), deps)
        items += _plugin_items(client, files, quad, sup('plugins', ('.hsp',)), deps)
        items += _symbol_items(client, files, quad, sup('symbols', ('.hsm', '.zip')), deps)
        items += _quad_design_items(files, quad)
    return items


CATALOGUE_KIND = {'design': 'visualisation_design'}


def annotate(items, checklist):
    """Add the dependency catalogue's classification (catalogue_lookup.checklist) to the inventory items:
    catalogue_class, catalogue_reason, expected_versions. Changes no state, decision or generated output."""
    by = {(CATALOGUE_KIND.get(c['kind'], c['kind']), str(c['id'])): c for c in checklist or ()}
    for it in items:
        c = by.get((it['kind'], str(it['id'])))
        if c:
            it['catalogue_class'] = c['class']
            it['catalogue_reason'] = c.get('reason')
            it['expected_versions'] = c.get('expected_versions') or []
    return items


def manifest(items, source, expert_root, deps, policy=None, decisions=None):
    counts = {}
    for it in items:
        counts.setdefault(it['kind'], {}).setdefault(it['state'], 0)
        counts[it['kind']][it['state']] += 1
    return {'schema': SCHEMA, 'schema_version': SCHEMA_VERSION, 'tool': TOOL, 'tool_version': TOOL_VERSION,
            'input': str(source) if source else None, 'expert': str(expert_root) if expert_root else None,
            'dependency_folder': str(deps) if deps else None, 'policy': policy, 'decisions': decisions or [],
            'counts': counts, 'open': [i['kind'] + ' ' + i['id'] for i in items if i['state'] in OPEN_STATES],
            'items': items}


# --------------------------------------------------------------------------- resolution

def describe(it):
    """One open dependency for a person: what, why, which functions, where to put it, and what happens without."""
    rb = it['required_by'][0] if it['required_by'] else {}
    funcs = rb.get('examples') or [o['label'] or 'object %s' % o['object'] for o in rb.get('linked_objects', [])
                                   if o.get('label')] or rb.get('instance_ids') or rb.get('icons') or []
    lines = ['%s %s%s%s: %s' % (it['kind'].replace('_', ' '), it['id'], ' "%s"' % it['name'] if it['name'] else '',
                                ' version %s' % it['version'] if it['version'] else '', it['state'].upper()),
             '  why:        %s' % it['why']]
    if funcs:
        lines.append('  used by:    %s%s' % (', '.join(str(f) for f in funcs[:6]), ' …' if len(funcs) > 6 else ''))
    if it['definition_check']:
        lines.append('  check:      %s' % it['definition_check'])
    if it.get('catalogue_class'):
        vers = it.get('expected_versions') or []
        lines.append('  catalogue:  %s%s' % (it['catalogue_class'], ' (shipped with Expert %s)' % ', '.join(vers)
                                             if vers else ''))
    if it['place_in']:
        lines.append('  place in:   %s' % it['place_in'])
    lines.append('  without it: %s' % (it['without_it'] or 'not measured'))
    lines.append('  continue:   %s%s' % ('yes' if it['can_continue'] else 'no',
                                         '; an experimental rebuild is possible' if it['rebuild'].get('possible') else ''))
    return '\n'.join(lines)


MENU = """What now?
  1  I have put the files in the dependency folder: rescan
  2  continue; what is missing is reported as unsupported
  3  continue with an experimental rebuild where possible (logic modules defined in the input)
  4  cancel"""


def resolve(scan, policy, ask=input, out=print, max_rounds=20):
    """Run the resolution: scan() returns the inventory; policy 'ask' prompts, the others decide at once.
    Returns (items, decision) with decision 'complete', 'continue', 'rebuild' or 'cancel'. Each item gets its
    resolution. A rescan calls scan() again; it never reloads or decodes the input."""
    if policy not in POLICIES:
        raise ValueError('policy: one of %s' % ', '.join(POLICIES))
    decisions = []
    for _ in range(max_rounds):
        items = scan()
        open_ = [i for i in items if i['state'] in OPEN_STATES]
        if not open_:
            decision = 'complete'
            break
        if policy != 'ask':
            decision = {'stop': 'cancel'}.get(policy, policy)
            break
        out('')
        out('%d dependency item(s) need attention:' % len(open_))
        for it in open_:
            out('')
            out(describe(it))
        out('')
        out(MENU)
        choice = (ask('choice [1-4]: ') or '').strip()
        decisions.append(choice)
        if choice == '1':
            continue
        decision = {'2': 'continue', '3': 'rebuild', '4': 'cancel'}.get(choice)
        if decision:
            break
        out('please answer 1, 2, 3 or 4')
    else:
        decision = 'cancel'
    for it in items:
        if it['state'] in ('available', 'supplied', 'generated'):
            it['resolution'] = 'resolved' if it['state'] != 'generated' else 'compiled by QuadConfig'
        elif it['state'] == 'unknown':
            it['resolution'] = 'not checked'
        elif decision == 'cancel':
            it['resolution'] = 'cancelled'
        elif decision == 'rebuild' and it['rebuild'].get('possible') and it['state'] == 'missing':
            it['resolution'] = 'experimental rebuild'
        elif it['state'] in ('differs', 'supplied_differs'):
            it['resolution'] = 'continued with another version'
        else:
            it['resolution'] = 'unsupported'
    return items, decision, decisions


def supplied_template_dir(deps, work):
    """Unpack the interface.xml of every supplied template into work/<id>/ so that the generator can read the
    slots (quad_project.load_templates). Returns the folder, or None when nothing is supplied."""
    pk = _packages(pathlib.Path(deps) / SUBDIRS['templates'], ('.hst',)) if deps else {}
    if not pk:
        return None
    work = pathlib.Path(work)
    for pid, p in pk.items():
        if 'interface.xml' in p['files'] and re.match(r'^\d+-\d+$', pid):
            (work / pid).mkdir(parents=True, exist_ok=True)
            (work / pid / 'interface.xml').write_bytes(p['files']['interface.xml'])
    return work


def supplied_packages(deps):
    """[(project subfolder, package file)] of supplied package files, for the project's qc_hst/qc_hsp/qc_hsm."""
    out = []
    for key, sub, sfx in (('templates', 'qc_hst', '.hst'), ('plugins', 'qc_hsp', '.hsp'), ('symbols', 'qc_hsm', '.hsm')):
        d = pathlib.Path(deps) / SUBDIRS[key] if deps else None
        if d and d.is_dir():
            out += [(sub, f) for f in sorted(d.iterdir()) if f.is_file() and f.suffix.lower() == sfx]
    return out


def default_policy():
    return 'ask' if sys.stdin.isatty() and sys.stdout.isatty() else 'rebuild'


# --------------------------------------------------------------------------- self-test

def _fixture(tmp):
    """A synthetic Expert installation and input: no vendor or installation data."""
    prog = tmp / 'drive_c' / 'Program Files' / 'Gira' / 'Expert X'
    (prog / 'dat').mkdir(parents=True)
    (prog / 'dat' / 'logik.dat').write_bytes(b'5000|"Native"|0\r\n5001|9001|1|1|0|0\r\n5002|9001|1|0\r\n')
    docs = tmp / 'drive_c' / 'users' / 'Public' / 'Documents' / 'Gira' / 'Expert X'
    (docs / 'logic').mkdir(parents=True)
    (docs / 'logic' / '9100_Ext.hsl').write_bytes(b'5000|"Ext"|0\r\n5001|1|1|0|0\r\n5002|1|0\r\n')
    (docs / 'logic' / '9200_Old.hsl').write_bytes(b'5000|"Old"|0\r\n5001|2|1|0|0\r\n5002|1|0\r\n')
    quad = docs / 'quad'
    for tid, ver, slot in (('0-1', '1.0', 'a'), ('0-2', '2.0', 'b')):
        d = quad / 'templates' / 'data' / tid
        d.mkdir(parents=True)
        (d / 'version.xml').write_text('<template><header><id>%s</id><version>%s</version></header></template>'
                                       % (tid, ver))
        (d / 'interface.xml').write_text('<template><slots><slot id="%s"/></slots></template>' % slot)
    d = quad / 'plugins' / 'data' / '0-5'
    d.mkdir(parents=True)
    (d / 'version.xml').write_text('<plugin><header><id>0-5</id><version>1.1</version></header></plugin>')
    (quad / 'client' / 'design_1').mkdir(parents=True)
    (quad / 'client' / 'design_1' / 'client_design.xml').write_text('<design>\n <skins/>\n</design>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('5-100_have.xaml', 'x')
    (quad / 'client' / 'design_0').mkdir(parents=True)
    (quad / 'client' / 'design_0' / 'icons.xaml.zip').write_bytes(buf.getvalue())
    records = ['5001|9001|1|1|0|0', '5002|9001|1|0',             # native, equal
               '5001|9100|1|1|0|0', '5002|9100|1|0',             # external, equal
               '5001|9200|1|1|0|0', '5002|9200|9|0',             # external, other definition
               '5001|9300|1|1|0|0', '5002|9300|1|0',             # custom, not installed
               '6001|1|9001|0|0', '6003|1|1|0|2|7', '6001|2|9100|0|0', '6001|3|9200|0|0', '6001|4|9300|0|0',
               '6003|4|1|0|2|8', '6001|1000000001|9001|0|0']
    client = ('<project><menu><mnu_item txt1="Light" ico="have.xaml"/><mnu_item txt1="Blinds" ico="lack.xaml"/>'
              '<mnu_item txt1="Garden" ico="5-100_have.xaml"/></menu><plugins><plugin id="0-5" name="Cam" version="1.1"/><plugin id="0-6" name="News" '
              'version="1.0"/></plugins><templates><template id="0-1" name="t1" version="1.0"/><template id="0-2" '
              'name="t2" version="2.0"/><template id="0-3" name="t3" version="3.0"/></templates><devices>'
              '<device id="10" txt="Kitchen" template="0-1_2"><connect slot="a" tag="70"/></device>'
              '<device id="11" txt="Hall" template="0-2"><connect slot="zz" tag="71"/></device>'
              '<device id="12" txt="Bath" template="0-3"><connect slot="c" tag="72"/></device></devices></project>')
    icons = io.BytesIO()
    with zipfile.ZipFile(icons, 'w') as z:
        z.writestr('5-100_have.xaml', 'x')
    files = {QC + 'CLIENT/CLIENT_PROJECT.XML': client.encode(), QC + 'SYSTEM/TRANS_KO.TXT': b'70|7\r\n',
             QC + 'PLUGINS/PROJECT/0-5_31.XML': b'<x/>', QC + 'PLUGINS/PROJECT/0-6_32.XML': b'<x/>',
             QC + 'CLIENT/DESIGN_1/CLIENT_DESIGN.XML': b'<design><skins/></design>',
             QC + 'CLIENT/DESIGN_0/CLIENT_ICONS.XAML.ZIP': icons.getvalue()}
    return prog, records, files


def run_self_test():
    import shutil
    import tempfile
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='deps_test_'))
    checks = []
    try:
        prog, records, files = _fixture(tmp)
        deps = init_folder(tmp / 'deps')
        items = inventory(records, files, prog, deps)
        by = {(i['kind'], i['id']): i for i in items}
        st = lambda k, i: by[(k, i)]['state']
        checks += [
            ('dependency folder has every subfolder and a README',
             all((deps / s).is_dir() for s in SUBDIRS.values()) and (deps / 'README.txt').exists()),
            ('init never overwrites the README', init_folder(deps) and (deps / 'README.txt').read_text('utf-8') == README),
            ('native module: available, category native',
             st('logic_module', '9001') == 'available' and by[('logic_module', '9001')]['category'] == 'native'),
            ('installed .hsl module: available, category external',
             by[('logic_module', '9100')]['category'] == 'external' and st('logic_module', '9100') == 'available'),
            ('same ID, other definition: differs (definition compared, not the ID)', st('logic_module', '9200') == 'differs'),
            ('custom module: missing, rebuild possible',
             st('logic_module', '9300') == 'missing' and by[('logic_module', '9300')]['category'] == 'custom'
             and by[('logic_module', '9300')]['rebuild']['possible']),
            ('linked objects are named by their QuadClient device',
             by[('logic_module', '9001')]['required_by'][0]['linked_objects'] == [{'object': '7', 'label': 'Kitchen'}]),
            ('template with equal version and slots: available', st('quadclient_template', '0-1') == 'available'),
            ('a slot defined as <internal> (QuadConfig\'s own, e.g. template 1-120\'s colour slots) counts as defined; '
             'a commented-out one does not',
             _slots(b'<slots><slot id="a"/><internal id="slot_color" connect="x"/><!-- <slot id="old"/> --></slots>')
             == ['a', 'slot_color']),
            ('template whose interface lacks a connected slot: differs', st('quadclient_template', '0-2') == 'differs'
             and 'zz' in by[('quadclient_template', '0-2')]['definition_check']),
            ('template not installed: missing, devices named',
             st('quadclient_template', '0-3') == 'missing'
             and by[('quadclient_template', '0-3')]['required_by'][0]['examples'] == ['Bath']),
            ('plug-in: installed version available, other missing with its instances',
             st('quadclient_plugin', '0-5') == 'available' and st('quadclient_plugin', '0-6') == 'missing'
             and by[('quadclient_plugin', '0-6')]['required_by'][0]['instance_ids'] == ['32']),
            ('icons: installed (prefix ignored) and missing', st('quadclient_symbol', 'have.xaml') == 'available'
             and st('quadclient_symbol', 'lack.xaml') == 'missing'),
            ('an icon the project names with its package prefix (5-100_<name>) is found too',
             st('quadclient_symbol', '5-100_have.xaml') == 'available'),
            ('symbol package from the icon prefix', st('quadclient_symbol_package', '5-100') == 'available'),
            ('QuadClient design compared as XML content', st('quadclient_design', 'design_1') == 'available'),
        ]
        # supply: a matching module, a module with another definition, a template package
        (deps / 'hsl' / '9300_Mine.hsl').write_bytes(b'5000|"Mine"|0\r\n5001|1|1|0|0\r\n5002|1|0\r\n')
        pkg = io.BytesIO()
        with zipfile.ZipFile(pkg, 'w') as z:
            z.writestr('version.xml', '<template><header><id>0-3</id><version>3.0</version></header></template>')
            z.writestr('interface.xml', '<template><slots><slot id="c"/></slots></template>')
        (deps / 'quadclient' / 'templates' / '0-3.hst').write_bytes(pkg.getvalue())
        rounds = []

        def scan():
            rounds.append(1)
            return inventory(records, files, prog, deps)
        answers = iter(['1', '2'])
        printed = []
        items2, decision, chosen = resolve(scan, 'ask', ask=lambda _: next(answers), out=printed.append)
        by2 = {(i['kind'], i['id']): i for i in items2}
        text = '\n'.join(printed)
        checks += [
            ('prompt names the file, why, users, place, consequence and the four options',
             'place in:' in text and 'why:' in text and 'without it:' in text and 'used by:' in text
             and all('  %d  ' % n in text for n in (1, 2, 3, 4))),
            ('rescan picks up supplied files without reloading the input', len(rounds) >= 2
             and by2[('logic_module', '9300')]['state'] == 'supplied'
             and by2[('quadclient_template', '0-3')]['state'] == 'supplied'),
            ('continue: the rest is unsupported or another version', decision == 'continue'
             and by2[('quadclient_plugin', '0-6')]['resolution'] == 'unsupported'
             and by2[('logic_module', '9200')]['resolution'] == 'continued with another version'),
            ('supplied template unpacked for the generator',
             (supplied_template_dir(deps, tmp / 'tpl') / '0-3' / 'interface.xml').exists()),
            ('supplied packages listed for the project folder',
             supplied_packages(deps) == [('qc_hst', deps / 'quadclient' / 'templates' / '0-3.hst')]),
        ]
        (deps / 'hsl' / '9300_Mine.hsl').write_bytes(b'5000|"Mine"|0\r\n5001|1|1|0|0\r\n5002|5|0\r\n')
        items3, dec3, _ = resolve(lambda: inventory(records, files, prog, deps), 'rebuild')
        by3 = {(i['kind'], i['id']): i for i in items3}
        checks.append(('a supplied file with another definition is reported, not trusted',
                       by3[('logic_module', '9300')]['state'] == 'supplied_differs'))
        (deps / 'hsl' / '9300_Mine.hsl').unlink()
        items4, dec4, _ = resolve(lambda: inventory(records, files, prog, deps), 'rebuild')
        by4 = {(i['kind'], i['id']): i for i in items4}
        checks.append(('policy rebuild (no terminal): experimental rebuild of the custom module only',
                       dec4 == 'rebuild' and by4[('logic_module', '9300')]['resolution'] == 'experimental rebuild'
                       and by4[('quadclient_plugin', '0-6')]['resolution'] == 'unsupported'))
        _, dec5, _ = resolve(lambda: inventory(records, files, prog, deps), 'stop')
        _, dec6, _ = resolve(lambda: inventory(records, files, prog, deps), 'ask', ask=lambda _: '4', out=lambda _: 0)
        checks.append(('policy stop and choice 4 cancel', dec5 == 'cancel' and dec6 == 'cancel'))
        m = manifest(items4, 'in', prog, deps, 'rebuild', [])
        json.loads(json.dumps(m))
        checks.append(('manifest is JSON with schema, counts and open items',
                       m['schema'] == SCHEMA and m['counts']['logic_module']['missing'] == 1 and m['open']))
        none = inventory(records, files, None, None)
        checks.append(('without --expert every state is unknown, nothing claimed',
                       all(i['state'] in ('unknown', 'generated') or i['kind'] == 'quadclient_symbol_package'
                           and i['state'] == 'unknown' for i in none)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return all(ok for _, ok in checks)


# --------------------------------------------------------------------------- command line

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    ap.add_argument('input', nargs='?', help='PRG.DAT, decoded folder or HST')
    ap.add_argument('--expert', help='Expert program folder')
    ap.add_argument('--deps', help='dependency folder (created with --init)')
    ap.add_argument('--init', action='store_true', help='create the dependency folder and its subfolders')
    ap.add_argument('--manifest', help='write the JSON manifest to this new file')
    ap.add_argument('--deps-policy', choices=POLICIES,
                    help='ask (default on a terminal), continue, rebuild (default otherwise) or stop')
    ap.add_argument('--design-dir', action='append', default=[])
    ap.add_argument('--hsl-dir', action='append', default=[])
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return 0 if run_self_test() else 1
    if a.init:
        if not a.deps:
            ap.error('--init needs --deps')
        print('dependency folder:', init_folder(a.deps))
        if not a.input:
            return 0
    if not a.input:
        ap.error('INPUT is required')
    if a.manifest and pathlib.Path(a.manifest).exists():
        print('ERROR: %s exists; choose a new file' % a.manifest, file=sys.stderr)
        return 1
    import prg_to_hs3
    records, files, _ = prg_to_hs3.load_source(a.input)          # loaded and decoded once; rescans reuse them
    policy = a.deps_policy or default_policy()
    items, decision, chosen = resolve(lambda: inventory(records, files, a.expert, a.deps, a.design_dir, a.hsl_dir),
                                      policy)
    for it in items:
        print('%-26s %-14s %-17s %s' % (it['kind'], it['id'][:14], it['state'], it['resolution']))
    if a.manifest:
        pathlib.Path(a.manifest).write_text(json.dumps(manifest(items, a.input, a.expert, a.deps, policy, chosen),
                                                       indent=1, ensure_ascii=False), 'utf-8')
    return CANCELLED if decision == 'cancel' else 0


if __name__ == '__main__':
    sys.exit(main())
