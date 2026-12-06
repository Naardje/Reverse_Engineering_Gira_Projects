#!/usr/bin/env python3
"""Fingerprint inventory of one Gira Expert version, for import_catalogue.py. Offline; runs on the user's own copy.

SOURCE is one of:
  * a folder: an Expert program folder (its documents folders are found as logic_library does), an extracted
    installer (7z x <installer>.exe), or any folder holding dat/logik.dat, Documents/Gira/<Expert>/logic, designs/
    and quad/ folders;
  * an installer .exe or a .zip holding one: unpacked with 7-Zip into a temporary folder that is removed after.

The inventory holds metadata only: identifiers, names, version strings, file counts and fingerprints (see
catalogue_lookup.py), plus paths relative to SOURCE. No module rows, formulas, images or package contents are
written. The paths stay in this local file; import_catalogue.py does not copy them into catalogue.json.

  python3 inventory_expert.py SOURCE --out inventory-4.4.0.json [--version 4.4.0]
"""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import catalogue_lookup as cl  # noqa: E402
import logic_library  # noqa: E402

SCHEMA = 'gira-expert-inventory'
KINDS = {'.hst': 'template', '.hsp': 'plugin', '.hsm': 'symbol'}
DATA_KINDS = {'templates': 'template', 'plugins': 'plugin', 'symbols': 'symbol'}


def _split_name(name):
    if not name:
        return None, None
    cat, _, short = name.rpartition('\\')
    return short, cat or None


def _text(name):
    """A file name as text: installer file names are often Latin-1, not UTF-8."""
    raw = os.fsencode(name)
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('latin-1')


def builtin_names(dat):
    """{id: (name, None)} of the built-in modules, from dat/<lang>/logstruc.txt ('item|name|subname|icon|id|...'),
    English first."""
    out = {}
    for code in ('en', 'de'):
        p = dat / code / 'logstruc.txt'
        if not p.is_file():
            continue
        for line in p.read_bytes().decode('cp1252', 'replace').splitlines():
            f = [x.strip().strip('"') for x in logic_library.split_fields(line.strip())]
            if len(f) > 4 and f[0] == 'item' and f[4].isdigit():
                out.setdefault(f[4], (' '.join(x for x in f[1:3] if x) or None, None))
    return out


def _program_folder(path):
    """'HS+FS Experte 4.4' from <...>/Gira/HS+FS Experte 4.4/logic/..."""
    parts = path.parts
    for i, p in enumerate(parts[:-1]):
        if p.lower() == 'gira' and i + 1 < len(parts):
            return _text(parts[i + 1])
    return None


def inventory(root, extra_documents=()):
    root = pathlib.Path(root)
    out = {'logic_modules': [], 'designs': [], 'quad_packages': [], 'program_folders': [], 'notes': []}
    files = [p for p in root.rglob('*') if p.is_file()]
    for d in extra_documents:
        files += [p for p in pathlib.Path(d).rglob('*') if p.is_file()]

    def rel(p):
        try:
            text = p.relative_to(root).as_posix()
        except ValueError:
            text = p.as_posix()
        return _text(text)
    folders = set()
    # logic: logik.dat (built-in) and logic/**/*.hsl (bundled)
    for f in files:
        if f.name.lower() == 'logik.dat' and f.parent.name.lower() == 'dat':
            titles = builtin_names(f.parent)
            for mid, mod in logic_library.parse_logik_dat(f.read_bytes().decode('latin-1')).items():
                name, cat = _split_name(mod['name'])
                if name is None and mid in titles:
                    name, cat = titles[mid]
                out['logic_modules'].append({
                    'id': mid, 'name': name, 'category': cat, 'format': 'logik.dat', 'bundling': 'built_in',
                    'language': None, 'raw': cl.raw_fingerprint(mod['rows']),
                    'runtime': cl.runtime_fingerprint(mod['rows']), 'rows': len(mod['rows']), 'path': rel(f)})
        elif f.suffix.lower() == '.hsl' and any(p.lower() == 'logic' for p in f.parent.parts[-2:]):
            mid = f.name.split('_', 1)[0]
            if not mid.isdigit():
                continue
            text = f.read_bytes().decode('latin-1')
            mod = logic_library.parse_hsl(mid, text, f.name)
            name, cat = _split_name(mod['name'])
            lang = f.parent.name.lower() if f.parent.name.lower() != 'logic' else None
            pf = _program_folder(f)
            if pf:
                folders.add(pf)
            out['logic_modules'].append({
                'id': mid, 'name': name, 'category': cat, 'format': 'hsl', 'bundling': 'bundled_hsl',
                'language': lang, 'raw': cl.raw_fingerprint(cl.hsl_raw_rows(text)),
                'runtime': cl.runtime_fingerprint(mod['rows']), 'rows': len(mod['rows']), 'path': rel(f)})
    # designs: designs/<language>/<name>/client.hsc
    for f in files:
        if f.name.lower() == 'client.hsc' and f.parent.parent.parent.name.lower() == 'designs':
            tree, count = cl.folder_tree(f.parent)
            out['designs'].append({'name': _text(f.parent.name), 'language': f.parent.parent.name.lower(),
                                   'descriptor': cl.sha(f.read_bytes())[:cl.FP], 'tree': tree, 'files': count,
                                   'path': rel(f.parent)})
    # QuadClient packages: quad/<kind>s/src/<id>.<ext> ZIPs, else their unpacked quad/<kind>s/data/<id> folders
    seen = set()
    for f in files:
        kind = KINDS.get(f.suffix.lower())
        if kind is None:
            continue
        try:
            with zipfile.ZipFile(f) as zf:
                names = {i.filename.replace('\\', '/').lower(): i for i in zf.infolist()}
                ver = cl.package_version(zf.read(names['version.xml'])) if 'version.xml' in names else (None, None)
                iface = cl.sha(zf.read(names['interface.xml']))[:cl.FP] if 'interface.xml' in names else None
            content, count = cl.zip_tree(f)
        except (zipfile.BadZipFile, OSError, KeyError) as exc:
            out['notes'].append('%s: not a readable package (%s)' % (rel(f), exc))
            continue
        seen.add((kind, _text(f.stem)))
        out['quad_packages'].append({'id': _text(f.stem), 'kind': kind, 'header_id': ver[0], 'version': ver[1],
                                     'package': cl.sha(f.read_bytes())[:cl.FP], 'content': content,
                                     'interface': iface, 'files': count, 'path': rel(f)})
    for f in files:
        if f.name.lower() == 'version.xml' and f.parent.parent.name.lower() == 'data' and \
                f.parent.parent.parent.name.lower() in DATA_KINDS:
            kind, pid = DATA_KINDS[f.parent.parent.parent.name.lower()], _text(f.parent.name)
            if (kind, pid) in seen:
                continue
            seen.add((kind, pid))
            ver = cl.package_version(f.read_bytes())
            content, count = cl.folder_tree(f.parent)
            iface = f.parent / 'interface.xml'
            out['quad_packages'].append({'id': pid, 'kind': kind, 'header_id': ver[0], 'version': ver[1],
                                         'package': None, 'content': content,
                                         'interface': cl.sha(iface.read_bytes())[:cl.FP] if iface.is_file() else None,
                                         'files': count, 'path': rel(f.parent)})
    out['program_folders'] = sorted(folders)
    for k in ('logic_modules', 'designs', 'quad_packages'):
        out[k].sort(key=lambda e: (e.get('kind', ''), e.get('id') or e.get('name'), e.get('language') or '',
                                   e['path']))
    return out


def unpack(source, work):
    """An installer .exe, or a .zip holding installers, unpacked with 7-Zip into work/installer_<n>."""
    seven = shutil.which('7z') or shutil.which('7za')
    if seven is None:
        raise SystemExit('7-Zip (7z) is needed to unpack an installer; unpack it yourself and give the folder')
    exes = [source]
    if source.suffix.lower() == '.zip':
        exes = []
        with zipfile.ZipFile(source) as zf:
            for i in zf.infolist():
                if i.filename.lower().endswith('.exe'):
                    target = work / ('setup_%d.exe' % len(exes))
                    target.write_bytes(zf.read(i))
                    exes.append(target)
    for n, exe in enumerate(exes):
        subprocess.run([seven, 'x', '-y', '-bd', '-o%s' % (work / ('installer_%d' % n)), str(exe)], check=True,
                       stdout=subprocess.DEVNULL)
    return work


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('source', help='Expert program folder, extracted installer folder, installer .exe or .zip')
    ap.add_argument('--out', required=True, help='inventory file to write (keep it local)')
    ap.add_argument('--version', help='Expert version (e.g. 4.4.0); default: from the documents folder or file name')
    ap.add_argument('--documents', action='append', default=[],
                    help='Expert documents folder (Documents/Gira/<Expert>), if not inside SOURCE (repeatable)')
    args = ap.parse_args(argv)
    src = pathlib.Path(args.source)
    info = {'name': src.name}
    with tempfile.TemporaryDirectory() as tmp:
        if src.is_file():
            info['sha256'] = hashlib.sha256(src.read_bytes()).hexdigest()
            root = unpack(src, pathlib.Path(tmp))
        else:
            root = src
            docs = list(args.documents) or logic_library.documents_dirs(src)
            args.documents = [str(d) for d in docs if not str(pathlib.Path(d).resolve()).startswith(str(src.resolve()))]
        inv = inventory(root, args.documents)
    key = cl.version_key(args.version) if args.version else None
    evidence = 'given'
    if key is None and inv['program_folders']:
        key, evidence = cl.version_key(inv['program_folders'][0]), 'documents folder name'
    if key is None:
        key, evidence = cl.version_key(src.name), 'source name'
    if key is None:
        raise SystemExit('the Expert version cannot be told from the source; give --version')
    doc = {'schema': SCHEMA, 'schema_version': 1, 'tool_version': '1.0.0', 'version': key,
           'version_evidence': evidence, 'source': info, 'program_folders': inv['program_folders'],
           'counts': {k: len(inv[k]) for k in ('logic_modules', 'designs', 'quad_packages')},
           'logic_modules': inv['logic_modules'], 'designs': inv['designs'], 'quad_packages': inv['quad_packages'],
           'notes': inv['notes']}
    with open(args.out, 'x', encoding='utf-8') as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    print('Expert %s (%s): %d logic modules, %d designs, %d QuadClient packages -> %s'
          % (key, evidence, *doc['counts'].values(), args.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
