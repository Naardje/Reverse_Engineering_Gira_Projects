#!/usr/bin/env python3
"""Offline inventory of official Gira Expert ZIP installers, for the dependency catalogue. Python 3.8+.

Download the Expert installer ZIP of the version you need from Gira yourself, put it in a folder and run:

  Expert-Catalogue.bat [FOLDER]                                   (Windows; default: the script's folder)
  python3 expert_catalogue.py FOLDER [--catalogue catalogue.json]

Every *.zip in FOLDER is unpacked into a temporary folder, and the installers in it (*.exe) are unpacked with
7-Zip. Installers are never executed. Written next to the ZIPs: expert-catalogue-<time>.json with, per archive,
every logic module, design and QuadClient package, identified by fingerprints. With --catalogue the result is also
merged into that catalogue (import_catalogue.py; idempotent).

The JSON holds metadata only: identifiers, names, version strings, file counts, fingerprints and paths inside the
installer. No module rows, formulas, images or package contents. Schema gira-expert-catalogue v1; the fields
runtime_sha256, content_sha256 and package_version were added to it and older readers ignore them.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import catalogue_lookup as cl  # noqa: E402


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def sevenzip():
    for name in ('7z.exe', '7zz.exe', '7z', '7zz', '7za'):
        p = shutil.which(name)
        if p:
            return p
    for root in (HERE, Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / '7-Zip',
                 Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) / '7-Zip'):
        if (root / '7z.exe').is_file():
            return str(root / '7z.exe')
    return None


def extract_zip(src, dst):
    with zipfile.ZipFile(src) as z:
        root = dst.resolve()
        for i in z.infolist():
            name = i.filename.replace('\\', '/')
            p = (root / name).resolve()
            if root not in p.parents or ':' in name or (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Unsafe ZIP member: ' + name)
        z.extractall(dst)


def modules(path, rel):
    result = []
    titles = cl.builtin_titles(path.parent) if path.name.lower() == 'logik.dat' else {}
    for d in cl.logic_definitions(path.read_bytes(), path.suffix.lower() == '.hsl', path.stem):
        result.append({'id': d['id'], 'name': d['name'], 'kind': d['kind'], 'path': rel,
                       'title': titles.get(d['id']) if d['name'] is None else None,
                       'definition_sha256': cl.raw_fingerprint(d['rows'], full=True),
                       'definition_records': len(d['rows']),
                       'runtime_sha256': cl.runtime_fingerprint(d['runtime_rows'], full=True) if d['id'] else None})
    return result


def package(p):
    """content fingerprint and version.xml version of a package file (None, None if it is not a readable ZIP)."""
    try:
        with zipfile.ZipFile(p) as zf:
            members = {i.filename.replace('\\', '/').lower(): i for i in zf.infolist() if not i.is_dir()}
            content, _ = cl.tree_fingerprint((i.filename, hashlib.sha256(zf.read(i)).hexdigest())
                                             for i in members.values())
            ver = cl.package_version(zf.read(members['version.xml']))[1] if 'version.xml' in members else None
        return content, ver
    except (zipfile.BadZipFile, OSError, KeyError):
        return None, None


def inventory(root):
    result = {'logic_modules': [], 'designs': [], 'quad_packages': [], 'unparsed_logic_files': [], 'errors': []}
    for p in sorted(root.rglob('*')):
        if not p.is_file():
            continue
        rel = cl._text_name(p.relative_to(root).as_posix())
        low = p.name.lower()
        ext = p.suffix.lower()
        try:
            if low == 'logik.dat' or ext == '.hsl':
                rows = modules(p, rel)
                result['logic_modules'].extend(rows)
                if not rows:
                    result['unparsed_logic_files'].append({'path': rel, 'sha256': digest(p)})
            elif ext in ('.hslz', '.hsl2', '.hsl3'):
                result['unparsed_logic_files'].append({'path': rel, 'sha256': digest(p)})
            elif low == 'client.hsc':
                tree, count = cl.design_tree(p.parent, full=True)
                result['designs'].append({'name': cl._text_name(p.parent.name), 'path': rel,
                                          'descriptor_sha256': digest(p), 'file_count': count, 'tree_sha256': tree})
            elif ext in ('.hst', '.hsp', '.hsm') and any(x in rel.lower() for x in ('quad', 'template', 'plugin', 'symbol')):
                content, ver = package(p)
                result['quad_packages'].append({'name': cl._text_name(p.name),
                                                'kind': {'.hst': 'template', '.hsp': 'plugin', '.hsm': 'symbol'}[ext],
                                                'path': rel, 'sha256': digest(p), 'content_sha256': content,
                                                'package_version': ver})
        except (OSError, ValueError, UnicodeError) as e:
            result['errors'].append({'path': rel, 'error': str(e)})
    return result


def scan(src, seven):
    r = {'archive': src.name, 'archive_sha256': digest(src), 'version_hint': None, 'status': 'incomplete',
         'extraction_notes': []}
    m = re.search(r'(?<!\d)([234][._-]\d{1,2}(?:[._-]\d{1,2})?)(?!\d)', src.stem)
    if m:
        r['version_hint'] = re.sub(r'[_-]', '.', m.group(1))
    with tempfile.TemporaryDirectory(prefix='gira-catalogue-') as tmp:
        root = Path(tmp)
        extract_zip(src, root / 'zip')
        # Only unpack installers; never execute them. 7-Zip supports many NSIS installers.
        exes = sorted((root / 'zip').rglob('*.exe'), key=lambda q: str(q).lower())   # Windows order, on every OS
        candidates = [p for p in exes if any(s in p.name.lower() for s in ('setup', 'install', 'experte', 'expert'))]
        if not candidates and len(exes) == 1:
            candidates = exes
        for i, p in enumerate(candidates):
            if not seven:
                r['extraction_notes'].append('7-Zip unavailable: ' + p.name)
                continue
            dst = root / ('installer_%d' % i)
            cp = subprocess.run([seven, 'x', '-y', '-o' + str(dst), str(p)], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=600)
            r['extraction_notes'].append({'installer': p.name, 'sha256': digest(p), 'exit_code': cp.returncode})
        r.update(inventory(root))
        if r['logic_modules'] and r['designs'] and not r['errors'] and not r['unparsed_logic_files'] and \
                all(isinstance(n, dict) and n['exit_code'] == 0 for n in r['extraction_notes']):
            r['status'] = 'inventory_found_not_completeness_verified'
        r['counts'] = {k: len(r[k]) for k in ('logic_modules', 'designs', 'quad_packages', 'unparsed_logic_files')}
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('folder', type=Path, help='folder with Expert installer ZIPs (or one ZIP)')
    ap.add_argument('--catalogue', type=Path, help='also merge the result into this catalogue.json')
    a = ap.parse_args(argv)
    target = a.folder.absolute()
    if target.is_file() and target.suffix.lower() == '.zip':
        folder, archives = target.parent, [target]
    elif target.is_dir():
        folder = target
        archives = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == '.zip')
    else:
        ap.error('Folder does not exist')
    if not archives:
        ap.error('No ZIP files in folder')
    seven = sevenzip()
    print('7-Zip:', seven or 'not found (plain ZIP only)')
    result = {'schema': 'gira-expert-catalogue', 'schema_version': 1, 'created': datetime.now().astimezone().isoformat(),
              'notes': ['Version hints are derived from archive names, not verified build numbers.',
                        'Counts are occurrences; language variants and duplicate IDs are retained.',
                        'definition_sha256 is over the source rows as written; runtime_sha256 over the rows as Expert '
                        'compiles them (comparable with a PRG.DAT).',
                        'title: name of a built-in module from dat/<lang>/logstruc.txt (logik.dat names few).',
                        'Installer extraction does not establish a complete installed inventory.'], 'archives': []}
    for p in archives:
        print('Processing:', p.name, flush=True)
        try:
            r = scan(p, seven)
        except (OSError, ValueError, zipfile.BadZipFile, subprocess.TimeoutExpired) as e:
            r = {'archive': p.name, 'status': 'error', 'error': str(e)}
        result['archives'].append(r)
        print(' ', r['status'], r.get('counts', r.get('error', '')), flush=True)
    output = folder / ('expert-catalogue-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.json')
    with output.open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print('JSON:', output)
    if a.catalogue:
        import import_catalogue
        ok = [x for x in result['archives'] if x['status'] != 'error']
        for x in [x for x in ok if not import_catalogue.cl.version_key(x.get('version_hint') or x['archive'])]:
            print('not merged:', x['archive'], '(no Expert version in the archive name; rename it, e.g. with '
                  '"4.13", and run again)', flush=True)
            ok.remove(x)
        if ok:
            base = json.loads(a.catalogue.read_text(encoding='utf-8')) if a.catalogue.is_file() else None
            doc = import_catalogue.build([(output.name, dict(result, archives=ok))], base)
            import_catalogue.write_atomic(a.catalogue, import_catalogue.dumps(doc))
            print('catalogue updated:', a.catalogue, '(versions: %s)' % ', '.join(v['key'] for v in doc['versions']))
    return 0 if all(x['status'] == 'inventory_found_not_completeness_verified' for x in result['archives']) else 2


if __name__ == '__main__':
    raise SystemExit(main())
