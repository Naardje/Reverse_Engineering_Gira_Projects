#!/usr/bin/env python3
"""Build or extend catalogue.json from fingerprint inventories. Idempotent: importing the same data again changes
nothing, and every input is merged with the existing catalogue (--base), never replacing it.

Accepted inputs (any number, in any order):
  * inventories written by inventory_expert.py (schema gira-expert-inventory): raw and runtime fingerprints;
  * expert-catalogue JSON v1 (per archive) and v2 (deduplicated, with per-archive inventory pairs): raw logic
    fingerprints, design descriptor/tree hashes, QuadClient package file hashes;
  * known external modules: {"known_external": {"<module ID>": [{"name", "source", "runtime"}]}}.

What is merged, and how:
  * one variant per distinct definition; identical definitions of several versions are stored once, with a bit per
    version ("v": bit i = versions[i]);
  * a logic definition known only by its raw fingerprint gets the runtime fingerprint of a definition with the same
    module ID and raw fingerprint (the runtime form is a function of the raw rows); otherwise it stays raw-only and
    is never compared at run time (catalogue_lookup reports such modules for manual review);
  * a design known only by the uploaded tree hash (whose formula is not documented) is linked to our own tree
    fingerprint through an inventory of the same version with the same client.hsc and file count;
  * a QuadClient package known only by its file hash is linked the same way (the file hash changes per version,
    the content fingerprint does not);
  * paths, installer names and per-archive file lists are left out: they stay in the local inputs.

  python3 import_catalogue.py INPUT... [--base catalogue.json] --out catalogue.json
"""
import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import catalogue_lookup as cl  # noqa: E402

FP = cl.FP


def _fp(value):
    return value[:FP] if value else None


def _split(name):
    if not name:
        return None, None
    cat, _, short = name.rpartition('\\')
    return short, cat or None


def _lang(path, folder):
    """'de' from .../<folder>/de/... (the language subfolder of logic/ or designs/)."""
    parts = (path or '').replace('\\', '/').split('/')
    for i, p in enumerate(parts[:-1]):
        if p.lower() == folder and i + 1 < len(parts) - 1 and len(parts[i + 1]) == 2:
            return parts[i + 1].lower()
    return None


class Store:
    def __init__(self):
        self.logic, self.designs, self.packages, self.external = [], [], [], {}
        self.versions = {}

    def version(self, key, **meta):
        v = self.versions.setdefault(key, {'key': key, 'evidence': set(), 'archive_sha256': set(), 'status': set()})
        for k in ('evidence', 'archive_sha256', 'status'):
            if meta.get(k):
                v[k].add(meta[k])
        return key

    # ---- inputs
    def add_inventory(self, inv, label):
        key = self.version(cl.version_key(inv['version']), evidence='fingerprint inventory of %s (version from %s)'
                           % (inv.get('source', {}).get('name') or label, inv.get('version_evidence', '?')), archive_sha256=inv.get('source', {}).get('sha256'),
                           status='inventory_found_not_completeness_verified')
        for m in inv['logic_modules']:
            self.logic.append(dict(m, version=key, prio=0))
        for d in inv['designs']:
            self.designs.append({'name': d['name'], 'language': d.get('language'), 'descriptor': d['descriptor'],
                                 'tree': d.get('tree'), 'tree_x': None, 'files': d.get('files'), 'version': key,
                                 'prio': 0})
        for p in inv['quad_packages']:
            self.packages.append({'kind': p['kind'], 'id': p['id'], 'version_str': p.get('version'),
                                  'package': p.get('package'), 'content': p.get('content'),
                                  'interface': p.get('interface'), 'version': key, 'prio': 0})

    def add_archive(self, archive, entries):
        """entries: (category, entry, path) of one archive of an uploaded v1/v2 catalogue."""
        key = self.version(cl.version_key(archive.get('version_hint') or archive.get('archive')),
                           evidence='uploaded inventory of %s (version from the archive name)' % archive.get('archive'),
                           archive_sha256=archive.get('archive_sha256'), status=archive.get('status'))
        for cat, e, path in entries:
            path = path or e.get('path')
            if cat == 'logic_modules':
                name, category = _split(e.get('name'))
                built = e.get('kind') == 'built_in'
                self.logic.append({'id': e['id'], 'name': name, 'category': category,
                                   'bundling': 'built_in' if built else 'bundled_hsl',
                                   'language': None if built else _lang(path, 'logic'),
                                   'raw': _fp(e.get('definition_sha256')), 'runtime': None, 'version': key, 'prio': 1})
            elif cat == 'designs':
                self.designs.append({'name': e['name'], 'language': _lang(path, 'designs'),
                                     'descriptor': _fp(e.get('descriptor_sha256')), 'tree': None,
                                     'tree_x': _fp(e.get('tree_sha256')), 'files': e.get('file_count'),
                                     'version': key, 'prio': 1})
            elif cat == 'quad_packages':
                pid = e['name'].rsplit('.', 1)[0]
                self.packages.append({'kind': e.get('kind'), 'id': pid, 'version_str': None,
                                      'package': _fp(e.get('sha256')), 'content': None, 'interface': None,
                                      'version': key, 'prio': 1})

    def add_uploaded(self, doc):
        if doc.get('schema_version') == 2 or 'catalogue' in doc:
            cats = doc['catalogue']
            paths = doc.get('paths', [])
            for a in doc['archives']:
                entries = []
                for cat in ('logic_modules', 'designs', 'quad_packages'):
                    for pair in a.get('inventory', {}).get(cat, []):
                        entries.append((cat, cats[cat][pair[0]], paths[pair[1]] if pair[1] is not None else None))
                if not a.get('inventory'):      # no per-archive pairs: fall back to the version lists
                    for cat in ('logic_modules', 'designs', 'quad_packages'):
                        for e in cats.get(cat, []):
                            if cl.version_key(a['version_hint']) in {cl.version_key(v) for v in e.get('versions', [])}:
                                entries.append((cat, e, None))
                self.add_archive(a, entries)
        else:
            for a in doc['archives']:
                self.add_archive(a, [(cat, e, None) for cat in ('logic_modules', 'designs', 'quad_packages')
                                     for e in a.get(cat, [])])

    def add_catalogue(self, doc):
        """An existing catalogue.json, expanded back into one observation per version."""
        cat = cl.Catalogue(doc)
        for v in doc['versions']:
            self.version(v['key'])
            meta = self.versions[v['key']]
            for k in ('evidence', 'archive_sha256', 'status'):
                val = v.get(k)
                meta[k] |= set(val if isinstance(val, list) else [val] if val else [])
        for mid, variants in cat.modules.items():
            for x in variants:
                for key in cat.names(x['v']):
                    raws = x['raw'] if isinstance(x['raw'], list) else [x['raw']]
                    langs = x.get('lang') or [None]
                    for raw in raws:
                        for lang in langs:
                            self.logic.append({'id': mid, 'name': x.get('name'), 'category': x.get('category'),
                                               'bundling': x.get('bundling'), 'language': lang, 'raw': raw,
                                               'runtime': x.get('runtime'), 'version': key, 'prio': 2})
        for name, variants in cat.designs.items():
            for x in variants:
                for key in cat.names(x['v']):
                    for lang in x.get('lang') or [None]:
                        self.designs.append({'name': name, 'language': lang, 'descriptor': x.get('descriptor'),
                                             'tree': x.get('tree'), 'tree_x': x.get('tree_x'), 'files': x.get('files'),
                                             'version': key, 'prio': 2})
        for kid, variants in cat.packages.items():
            kind, pid = kid.split(':', 1)
            for x in variants:
                for key in cat.names(x['v']):
                    for pkg in x.get('package') or [None]:
                        self.packages.append({'kind': kind, 'id': pid, 'version_str': x.get('version'),
                                              'package': pkg, 'content': x.get('content'),
                                              'interface': x.get('interface'), 'version': key, 'prio': 2})
        for mid, entries in cat.external.items():
            self.add_external(mid, entries)

    def add_external(self, mid, entries):
        have = self.external.setdefault(str(mid), [])
        for e in entries:
            e = {k: e.get(k) for k in ('name', 'source', 'runtime') if e.get(k)}
            if e.get('runtime') and e not in have:
                have.append(e)

    # ---- output
    def build(self):
        keys = sorted(self.versions, key=cl.version_sort)
        bit = {k: 1 << i for i, k in enumerate(keys)}
        # logic: propagate runtime fingerprints through (ID, raw fingerprint)
        rt = {}
        for o in self.logic:
            if o.get('runtime') and o.get('raw'):
                rt.setdefault((o['id'], o['raw']), o['runtime'])
        for o in self.logic:
            if not o.get('runtime'):
                o['runtime'] = rt.get((o['id'], o['raw']))
        logic = {}
        for o in sorted(self.logic, key=lambda o: o['prio']):
            vkey = o['runtime'] or 'raw:' + (o['raw'] or '')
            var = logic.setdefault(o['id'], {}).setdefault(vkey, {'name': None, 'category': None, 'bundling': None,
                                                                  'raw': set(), 'runtime': o['runtime'], 'lang': set(),
                                                                  'v': 0})
            for k in ('name', 'category', 'bundling'):
                if var[k] is None and o.get(k):
                    var[k] = o[k]
            if o.get('raw'):
                var['raw'].add(o['raw'])
            if o.get('language'):
                var['lang'].add(o['language'])
            var['v'] |= bit[o['version']]
        # designs: link the uploaded tree hash with our tree fingerprint (same version, client.hsc, file count)
        link = {}
        for o in self.designs:
            if o.get('tree') and o.get('tree_x') is None:
                link.setdefault((o['version'], o['name'], o['language'], o['descriptor'], o['files']), o['tree'])
        for o in self.designs:
            if o.get('tree_x') and not o.get('tree'):
                o['tree'] = link.get((o['version'], o['name'], o['language'], o['descriptor'], o['files']))
        xlink = {o['tree_x']: o['tree'] for o in self.designs if o.get('tree_x') and o.get('tree')}
        for o in self.designs:
            if o.get('tree_x') and not o.get('tree'):
                o['tree'] = xlink.get(o['tree_x'])
        # and the other way round, so a design known by both stays one variant
        back = {o['tree']: o['tree_x'] for o in self.designs if o.get('tree_x') and o.get('tree')}
        for o in self.designs:
            if o.get('tree') and not o.get('tree_x'):
                o['tree_x'] = back.get(o['tree'])
        designs = {}
        for o in sorted(self.designs, key=lambda o: o['prio']):
            vkey = (o['descriptor'], o['tree'] or 'x:%s' % o['tree_x'])
            var = designs.setdefault(o['name'], {}).setdefault(vkey, {'descriptor': o['descriptor'], 'tree': o['tree'],
                                                                      'tree_x': o['tree_x'], 'files': o['files'],
                                                                      'lang': set(), 'v': 0})
            if o.get('language'):
                var['lang'].add(o['language'])
            var['v'] |= bit[o['version']]
        # packages: link file hash -> content (same version)
        plink = {}
        for o in self.packages:
            if o.get('content') and o.get('package'):
                plink.setdefault((o['version'], o['kind'], o['id'], o['package']), o)
        for o in self.packages:
            if not o.get('content'):
                hit = plink.get((o['version'], o['kind'], o['id'], o['package']))
                if hit:
                    o.update(content=hit['content'], interface=hit['interface'], version_str=hit['version_str'])
        packages = {}
        for o in sorted(self.packages, key=lambda o: o['prio']):
            vkey = o['content'] or 'p:%s' % o['package']
            var = packages.setdefault('%s:%s' % (o['kind'], o['id']), {}).setdefault(
                vkey, {'version': o['version_str'], 'content': o['content'], 'interface': o['interface'],
                       'package': set(), 'v': 0})
            if var['version'] is None and o.get('version_str'):
                var['version'] = o['version_str']
            if o.get('package'):
                var['package'].add(o['package'])
            var['v'] |= bit[o['version']]

        def clean(var, lists=('raw', 'lang', 'package'), single=('raw',)):
            out = {}
            for k, val in var.items():
                if k in lists:
                    val = sorted(val)
                    if k in single and len(val) == 1:
                        val = val[0]
                    if not val:
                        continue
                if val is None:
                    continue
                out[k] = val
            return out

        def order(variants):
            return sorted((clean(v) for v in variants.values()), key=lambda v: (v['v'] & -v['v'], v['v'],
                                                                                json.dumps(v, sort_keys=True)))
        versions = []
        for k in keys:
            meta = self.versions[k]
            mods = [v for vs in logic.values() for v in vs.values() if v['v'] & bit[k]]
            n_rt = sum(1 for v in mods if v['runtime'])
            versions.append({'key': k, 'evidence': sorted(meta['evidence']),
                             'archive_sha256': sorted(meta['archive_sha256']),
                             'status': sorted(meta['status'])[0] if len(meta['status']) == 1 else sorted(meta['status']),
                             'runtime_fingerprints': 'all' if mods and n_rt == len(mods) else
                             'none' if not n_rt else '%d of %d' % (n_rt, len(mods)),
                             'complete': False})
        return {'schema': cl.SCHEMA, 'schema_version': cl.SCHEMA_VERSION,
                'notes': ['Metadata only: identifiers, names, fingerprints (sha256, first %d hex digits) and version '
                          'associations. No vendor content.' % FP,
                          '"v" is a bit set over "versions" (bit i = versions[i]).',
                          'Version keys come from archive or folder names, not verified build numbers.',
                          'No version is verified complete: absence from the catalogue proves nothing.',
                          'Logic definitions without "runtime" are known only by their raw fingerprint and are not '
                          'compared at run time.',
                          '"tree" is our own design fingerprint (catalogue_lookup.tree_fingerprint); "tree_x" is the '
                          'uploaded inventory\'s tree hash (formula not documented), kept as an opaque marker.'],
                'versions': versions,
                'logic_modules': {mid: order(logic[mid]) for mid in sorted(logic, key=lambda m: (len(m), m))},
                'designs': {n: order(designs[n]) for n in sorted(designs)},
                'quad_packages': {k: order(packages[k]) for k in sorted(packages)},
                'known_external': {m: self.external[m] for m in sorted(self.external, key=lambda m: (len(m), m))}}


def dumps(doc):
    """Compact, but one entry per line, so a re-import shows as a readable diff."""
    out = ['{']
    keys = list(doc)
    for i, k in enumerate(keys):
        tail = ',' if i < len(keys) - 1 else ''
        val = doc[k]
        if isinstance(val, dict) and val:
            out.append('%s:{' % json.dumps(k))
            items = list(val.items())
            for j, (kk, vv) in enumerate(items):
                out.append('%s:%s%s' % (json.dumps(kk, ensure_ascii=False),
                                        json.dumps(vv, ensure_ascii=False, separators=(',', ':')),
                                        ',' if j < len(items) - 1 else ''))
            out.append('}' + tail)
        elif isinstance(val, list) and val and k == 'versions':
            out.append('%s:[' % json.dumps(k))
            out += [json.dumps(v, ensure_ascii=False, separators=(',', ':')) + (',' if j < len(val) - 1 else '')
                    for j, v in enumerate(val)]
            out.append(']' + tail)
        else:
            out.append('%s:%s%s' % (json.dumps(k), json.dumps(val, ensure_ascii=False, separators=(',', ':')), tail))
    out.append('}')
    return '\n'.join(out) + '\n'


def build(inputs, base=None):
    st = Store()
    if base:
        st.add_catalogue(base)
    for label, doc in inputs:
        if doc.get('schema') == 'gira-expert-inventory':
            st.add_inventory(doc, label)
        elif doc.get('schema') == cl.SCHEMA:
            st.add_catalogue(doc)
        elif 'archives' in doc:
            st.add_uploaded(doc)
        elif 'known_external' in doc:
            for mid, entries in doc['known_external'].items():
                st.add_external(mid, entries)
        else:
            raise ValueError('%s: not an inventory, catalogue or known-external file' % label)
    return st.build()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('inputs', nargs='*', help='inventories, uploaded catalogues, known-external files')
    ap.add_argument('--base', help='existing catalogue to extend (default: none; use the shipped catalogue.json to '
                                   'extend it)')
    ap.add_argument('--out', required=True, help='catalogue file to write (replaced)')
    args = ap.parse_args(argv)
    base = json.loads(pathlib.Path(args.base).read_text(encoding='utf-8')) if args.base else None
    inputs = [(pathlib.Path(p).name, json.loads(pathlib.Path(p).read_text(encoding='utf-8'))) for p in args.inputs]
    doc = build(inputs, base)
    text = dumps(doc)
    pathlib.Path(args.out).write_text(text, encoding='utf-8')
    n = lambda g: sum(len(v) for v in doc[g].values())
    print('%d versions, %d logic module IDs (%d definitions), %d designs (%d variants), %d QuadClient packages '
          '(%d variants), %d bytes -> %s' % (len(doc['versions']), len(doc['logic_modules']), n('logic_modules'),
                                             len(doc['designs']), n('designs'), len(doc['quad_packages']),
                                             n('quad_packages'), len(text.encode('utf-8')), args.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
