#!/usr/bin/env python3
"""Learn how an Expert version compiles HS3 source records into runtime records, from one exact pair
(an HS3 project and the HST that this Expert version exported from it). Experimental.

No knowledge of individual record types is built in. For every runtime record type the learner tries
every source record type: rows are aligned in file order (the compiler keeps the order of the source),
and each runtime field is explained by a source field through one of a few generic transforms:

    same        the value itself (quotes removed)
    colour      source decimal BGR colour  -> runtime RRGGBB hex
    decimals    source number of decimals  -> runtime printf format (%.0f, %0.Nf)
    separator   source ',' list            -> runtime '_' list
    ref:T       source ID of a record of type T -> runtime ordinal of that record (1-based, file order)
    object      source object ID           -> runtime object number (objects are numbered in file order)
    const       the same value in every row

The result is a mapping profile (JSON) and a list of runtime fields that no transform explains. Every rule
is a candidate hypothesis (status "hypothesis"): it fits the rows of the pair it was learned from, which
does not prove it. A rule only explains values that occur in that pair; a field that is constant there,
or a pair of fields that happen to be equal, gives a rule that may not hold for other projects. Confirm a
rule by a controlled recompilation (change one source field, compile, compare) before a generator relies
on it; the generator (prg_to_hs3.py) does not read these profiles.

Usage: learn_mapping.py PROJECT.hs3 EXPORT.hst [-o profile.json]
"""
import argparse
import collections
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hs3_source  # noqa: E402
import prg_to_hs3  # noqa: E402

MIN_SHARE = 0.9           # a rule must explain this share of the aligned rows (the compiler may sort
                          # children, so a few rows can be out of file order)


def unq(v):
    return prg_to_hs3.unq(v)


def colour(v):
    try:
        n = int(v)
    except ValueError:
        return None
    if not 0 <= n <= 0xFFFFFF:
        return None
    return '%02X%02X%02X' % (n & 255, (n >> 8) & 255, n >> 16)


def decimals(v):
    if not v.isdigit():
        return None
    return '%.0f' if v == '0' else '%%0.%sf' % v


class Source:
    def __init__(self, body):
        self.rows = collections.defaultdict(list)
        for line in body:
            if hs3_source.is_record(line):
                f = hs3_source.split_fields(line)
                self.rows[f[0]].append(f)
        # ordinal of every ID within its record type, and the object numbering (11001-11004 in file order)
        self.ordinal = collections.defaultdict(dict)
        for code, rows in self.rows.items():
            for k, f in enumerate(rows, 1):
                if len(f) > 1 and f[1].isdigit() and f[1] != '0':
                    self.ordinal[code][f[1]] = str(k)
        # fields that hold short unique codes (e.g. image codes) are candidates for lookups by ID
        self.code_fields = []
        for code, rows in self.rows.items():
            if len(rows) < 2 or not all(len(f) > 1 and f[1].isdigit() for f in rows):
                continue
            for k in range(2, min(len(f) for f in rows)):
                vals = [f[k] for f in rows]
                if len(set(vals)) >= 0.9 * len(vals) and all(re.match(r'^[A-Za-z][A-Za-z0-9_]{0,15}$', v) for v in vals):
                    self.code_fields.append((code, k))
        self.objects = {}
        n = 0
        for line in body:
            code = line.split('|', 1)[0]
            if code in ('11001', '11002', '11003', '11004'):
                n += 1
                self.objects[line.split('|')[1]] = str(n)


def nullable(fn):
    """References keep 0 / empty as 'none'."""
    return lambda v: v if v in ('0', '', '-1') else fn(v)


def transforms(src):
    out = [('same', lambda v: v), ('colour', colour), ('decimals', decimals),
           ('basename', None),
           ('separator', lambda v: v.replace(',', '_')), ('object', nullable(lambda v: src.objects.get(v)))]
    for code, table in src.ordinal.items():
        if len(table) >= 1:
            out.append(('ref:' + code, nullable(lambda v, t=table: t.get(v))))
    for code, field in src.code_fields:
        table = {f[1]: unq(f[field]) for f in src.rows[code] if len(f) > field}
        out.append(('lookup:%s.%d' % (code, field), nullable(lambda v, t=table: t.get(v))))
    return out


VIRTUAL = ('row', 'index1', 'index2')


def with_numbering(rows):
    """Append virtual columns: 'row' (1-based row number), 'index1'/'index2' (0-based position among rows
    with the same field 1 / field 2, i.e. children of one parent)."""
    seen1, seen2 = collections.Counter(), collections.Counter()
    out = []
    for k, f in enumerate(rows, 1):
        k1, k2 = (f[1] if len(f) > 1 else ''), (f[2] if len(f) > 2 else '')
        out.append(list(f) + [str(k), str(seen1[k1]), str(seen2[k2])])
        seen1[k1] += 1
        seen2[k2] += 1
    return out


def explain(rt_rows, src_rows, src, trans):
    """Rules for each runtime field (index from 1) given aligned rows; None where nothing explains it."""
    n = min(len(rt_rows), len(src_rows))
    width = max(len(r) for r in rt_rows)
    rules = {}
    for j in range(1, width):
        col = [unq(r[j]) if j < len(r) else None for r in rt_rows[:n]]
        best = None
        if len(set(col)) == 1:
            best = ('const', col[0], 1.0)
        nv = len(VIRTUAL)
        for i in list(range(1, max(len(s) for s in src_rows[:n]) - nv)) + list(VIRTUAL):
            if i in VIRTUAL:
                scol = [s[len(s) - nv + VIRTUAL.index(i)] for s in src_rows[:n]]
            else:
                scol = [s[i] if i < len(s) - nv else None for s in src_rows[:n]]
            # a value table: a consistent function from few source values to runtime values (type codes,
            # enumerations); needs every source value seen at least twice
            pairs = [(b, a) for a, b in zip(col, scol) if a is not None and b is not None]
            table = {}
            for b, a in pairs:
                table.setdefault(b, collections.Counter())[a] += 1
            ok = sum(c.most_common(1)[0][1] for c in table.values())
            if (pairs and 1 < len(table) <= 12 and min(sum(c.values()) for c in table.values()) >= 3
                    and ok / n >= MIN_SHARE
                    and any(b != c.most_common(1)[0][0] for b, c in table.items())
                    and len(set(col)) > 1 and (best is None or best[0] == 'const')):
                best = ('table', i, ok / n, {b: c.most_common(1)[0][0] for b, c in table.items()})
            # a constant numeric offset (runtime numbering that starts after built-in entries), also after a
            # reference (the ordinal of the referenced record plus built-in entries)
            for name, fn in [('', None)] + [t for t in trans if t[0].startswith('ref:')]:
                vals = scol if fn is None else [fn(b) if b is not None else None for b in scol]
                diffs = collections.Counter(int(a) - int(b) for a, b in zip(col, vals)
                                            if a and b and a.lstrip('-').isdigit() and b.lstrip('-').isdigit())
                if diffs and len(set(col)) > 1:
                    off, cnt = diffs.most_common(1)[0]
                    if off and cnt / n >= MIN_SHARE and (best is None or best[0] in ('const', 'table')):
                        best = ((name + ' ' if name else '') + 'offset%+d' % off, i, cnt / n)
            for name, fn in trans:
                hit = 0
                for a, b in zip(col, scol):
                    if b is None or a is None:
                        continue
                    if fn is None:
                        hit += '/' in a and a.rsplit('/', 1)[1].lower() == b.lower()
                    elif fn(b) == a:
                        hit += 1
                share = hit / n
                informative = len(set(col)) > 1 or name == 'same'
                weak = best is not None and (best[0] in ('const', 'table') or 'offset' in best[0])
                if share >= MIN_SHARE and informative and (best is None or share > best[2]
                                                           or (weak and share >= best[2])):
                    best = (name, i, share)
                    if share == 1.0:
                        break
            if best and best[0] != 'const' and best[2] == 1.0:
                break
        rules[j] = best
    return rules


def alignments(rows, srows, src, trans):
    """Ways to pair runtime rows with source rows: in order, in order after skipping 1-5 leading runtime rows
    (built-in entries), and joined on a key (a runtime field that equals a unique source field, possibly
    through a transform - for compilers that reorder or compile only part of the records)."""
    yield 'order', rows, srows
    for k in range(1, 6):
        if len(rows) > k:
            yield 'skip %d' % k, rows[k:], srows
    for j in range(1, min(len(r) for r in rows)):
        col = [unq(r[j]) for r in rows]
        if len(set(col)) < 0.9 * len(col):
            continue
        for i in range(1, min(len(s) for s in srows) - len(VIRTUAL)):
            for name, fn in trans:
                if fn is None:
                    continue
                index = {}
                for s in srows:
                    v = fn(s[i])
                    if v is not None:
                        index.setdefault(v, s)
                if len(index) < len(srows) * 0.5:
                    continue
                pairs = [(r, index[unq(r[j])]) for r in rows if unq(r[j]) in index]
                if len(pairs) >= len(rows) * 0.8 and len(pairs) >= 2:
                    yield 'key %d=%s(%d)' % (j, name, i), [p[0] for p in pairs], [p[1] for p in pairs]
                    break
            else:
                continue
            break


def composite_alignments(rows, srows, trans):
    """Join on two fields together (e.g. object and index, or position x and y) when no single field is a
    key; each part may go through a transform. Candidate parts are (runtime field, source field, transform)
    whose mapped source values cover most runtime values."""
    width = min(len(r) for r in rows)
    swidth = min(len(s) for s in srows)
    parts = []
    for j in range(1, width):
        col = [unq(r[j]) for r in rows]
        if len(set(col)) < 2:
            continue
        cset = set(col)
        for i in list(range(1, swidth - len(VIRTUAL))) + [swidth - len(VIRTUAL) + k for k in range(len(VIRTUAL))]:
            for name, fn in trans:
                if fn is None:
                    continue
                mapped = [fn(srow[i]) for srow in srows]
                if len(cset & set(mapped)) >= 0.8 * len(cset):
                    parts.append((j, i, name, mapped))
                    break
    for a in range(len(parts)):
        for b in range(a + 1, len(parts)):
            j1, i1, n1, m1 = parts[a]
            j2, i2, n2, m2 = parts[b]
            if j1 == j2 or i1 == i2:
                continue
            keys = [(unq(r[j1]), unq(r[j2])) for r in rows]
            if len(set(keys)) < 0.9 * len(keys):
                continue
            index = {}
            for k, srow in enumerate(srows):
                index.setdefault((m1[k], m2[k]), srow)
            pairs = [(r, index[k]) for r, k in zip(rows, keys) if k in index]
            if len(pairs) >= len(rows) * 0.8 and len(pairs) >= 3:
                yield ('key %d+%d=%s(%s)+%s(%s)' % (j1, j2, n1, i1, n2, i2), [p[0] for p in pairs], [p[1] for p in pairs])
                return


def learn(hs3, hst, rt_types=None):
    _, body = hs3_source.read(pathlib.Path(hs3).read_bytes())
    src = Source(body)
    records, _ = prg_to_hs3.load_input(hst)
    rt = collections.defaultdict(list)
    for line in records:
        f, _ = prg_to_hs3.prg_decode.split_record(line)
        rt[f[0]].append(f)
    objs = [f[1] for f in rt.get('4000', [])]
    order = list(src.objects)
    if objs:
        src.objects = {sid: objs[k] for k, sid in enumerate(order) if k < len(objs)}
    trans = transforms(src)
    profile = {}
    for code in sorted(rt, key=int):
        if rt_types and code not in rt_types:
            continue
        rows = rt[code]
        candidates = []
        for scode, srows0 in src.rows.items():
            if not srows0 or len(srows0) < len(rows) * 0.5 or len(srows0) > len(rows) * 4 + 2:
                continue
            srows = with_numbering(srows0)
            ways = list(alignments(rows, srows, src, trans))
            if len(rows) <= 600:
                ways += list(composite_alignments(rows, srows, trans))
            for how, rrows, arows in ways:
                rules = explain(rrows, arows, src, trans)
                explained = [j for j, r in rules.items() if r and r[0] != 'const']
                score = sum(1 for j, r in rules.items() if r) + len(explained)
                candidates.append((score, len(explained), scode, rules, how))
        if not candidates:
            profile[code] = {'source': None, 'rows': len(rows)}
            continue
        candidates.sort(key=lambda c: (-c[0], -c[1]))
        score, n_expl, scode, rules, how = candidates[0]
        profile[code] = {
            'source': scode, 'rows': len(rows), 'source_rows': len(src.rows[scode]), 'alignment': how,
            'fields': {str(j): (None if r is None else dict({'rule': r[0], 'source_field': r[1], 'share': round(r[2], 3)},
                                                              **({'table': r[3]} if len(r) > 3 else {}))
                                if r[0] != 'const'
                                else {'rule': 'const', 'value': r[1]}) for j, r in rules.items()},
            'unexplained': [j for j, r in rules.items() if r is None],
            'status': 'hypothesis',
            'evidence': {'pairs': 1, 'aligned_rows': len(rows),
                         'note': 'fits one exact pair; unconfirmed until a controlled recompilation'},
        }
    return profile


def summary(profile):
    full = [c for c, p in profile.items() if p.get('source') and not p['unexplained']]
    part = [c for c, p in profile.items() if p.get('source') and p['unexplained']]
    none = [c for c, p in profile.items() if not p.get('source')]
    return {'fully_explained': full, 'partly_explained': {c: profile[c]['unexplained'] for c in part},
            'no_source_found': none}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('hs3')
    ap.add_argument('hst')
    ap.add_argument('-o', '--output')
    ap.add_argument('--types', help='comma-separated runtime record types (default: all)')
    args = ap.parse_args(argv)
    profile = learn(args.hs3, args.hst, set(args.types.split(',')) if args.types else None)
    if args.output:
        out = {'status': 'hypothesis', 'learned_from': {'hs3': pathlib.Path(args.hs3).name,
                                                       'hst': pathlib.Path(args.hst).name},
               'note': 'candidate mapping rules; confirm each by a controlled recompilation before use',
               'records': profile}
        pathlib.Path(args.output).write_text(json.dumps(out, indent=1), 'utf-8')
    print(json.dumps(summary(profile), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
