#!/usr/bin/env python3
"""Carry a project's logic over to another Expert version's module definitions (step 06). Python 3.8+.

Gira changes a logic module between Expert versions by adding inputs, giving an input another default value, filling
in a definition row that was missing, or changing its formula. Expert's own import keeps the old project's module
file and leaves the blocks as they are. This module works out, per module and per block, what the new definition
means for the block and converts it:

- ports (inputs and outputs) are matched by name where both versions name them (hs_dat/logstruc.txt of the project
  and dat/<language>/logstruc.txt of the target Expert for the built-in modules, the 5000 line of an HSL file for the
  bundled ones), else by position. A link (20105) or constant (20111) on a port that moved is moved with it;
- an input that relied on its default value (no link, no constant) whose default changed gets the old default as a
  constant, so that the block behaves as before;
- a new input gets its default, which is reported;
- a link or constant on a port the new definition no longer has cannot be converted: that is a problem, and step 06
  then keeps the project's own module file;
- other changes (formula, internal state, remanence) cannot be converted by a project tool: they are reported.

Only the project's own source records change (20105 connections, 20111 constants). Nothing here reads or writes
vendor files except the definitions the caller passes in.

  python3 logic_update.py --self-test
"""
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '03-reconstruction'))
import logic_library  # noqa: E402

NUMBER = re.compile(r'-?\d+(\.\d+)?$')
LANGUAGES = ('de', 'en', 'fr', 'it')


def _fields(line):
    return logic_library.split_fields(line)


def _unquote(s):
    s = s.strip()
    return s[1:-1] if len(s) > 1 and s[0] == s[-1] == '"' else s


def _key(name):
    """Comparable port name: without quotes, the leading E1/A1 token, case and spacing; None when nothing is left."""
    if name is None:
        return None
    n = re.sub(r'^[EA]\d+\b', '', _unquote(name)).strip().lower()
    n = re.sub(r'\s+', ' ', n)
    return n or None


# ------------------------------------------------------------------------------------------------ port names

def names_logstruc(text):
    """{module ID: (input names, output names)} from a logstruc.txt: item|group|name|icon|ID|x|n|inputs|n|outputs."""
    out = {}
    for line in text.splitlines():
        if not line.startswith('item|'):
            continue
        f = _fields(line)
        try:
            mid, n_in = f[4], int(f[6])
            ins = [_unquote(x) for x in f[7:7 + n_in]]
            n_out = int(f[7 + n_in])
            outs = [_unquote(x) for x in f[8 + n_in:8 + n_in + n_out]]
        except (IndexError, ValueError):
            continue
        out[mid] = (ins, outs)
    return out


def names_hsl(text):
    """(input names, output names) from the 5000 line of an HSL file: 5000|name|remanent|n|inputs|n|outputs."""
    for line in text.splitlines():
        if line.startswith('5000|'):
            f = _fields(line)
            try:
                n_in = int(f[3])
                ins = [_unquote(x) for x in f[4:4 + n_in]]
                n_out = int(f[4 + n_in])
                return ins, [_unquote(x) for x in f[5 + n_in:5 + n_in + n_out]]
            except (IndexError, ValueError):
                return None
    return None


def _read(p):
    return pathlib.Path(p).read_bytes().decode('latin-1')


def _hsl_names(folder):
    out = {}
    for f in sorted(pathlib.Path(folder).glob('*.hsl')) if folder and pathlib.Path(folder).is_dir() else []:
        mid = f.name.split('_', 1)[0]
        n = names_hsl(_read(f)) if mid.isdigit() else None
        if n:
            out[mid] = n
    return out


def project_names(project_dir):
    """Port names the project folder holds: hs_dat/logstruc.txt and hs_logic/*.hsl."""
    d = pathlib.Path(project_dir)
    ls = d / 'hs_dat' / 'logstruc.txt'
    out = names_logstruc(_read(ls)) if ls.is_file() else {}
    out.update(_hsl_names(d / 'hs_logic'))
    return out


def expert_names(expert, like=None):
    """Port names of an Expert program folder: dat/<language>/logstruc.txt (the language whose names agree most
    with `like`, the project's names; German without them) and the bundled HSL files."""
    if not expert:
        return {}
    program = pathlib.Path(expert)
    best, score = {}, -1
    for lang in LANGUAGES:
        p = program / 'dat' / lang / 'logstruc.txt'
        if not p.is_file():
            continue
        names = names_logstruc(_read(p))
        s = sum(1 for m, v in names.items() if like and like.get(m) == v) if like else (1 if lang == 'de' else 0)
        if s > score:
            best, score = names, s
    out = dict(best)
    for d in logic_library.documents_dirs(program):
        out.update(_hsl_names(pathlib.Path(d) / 'logic'))
    return out


# ------------------------------------------------------------------------------------------------ the plan

def ports(rows):
    """(inputs, outputs, n_in, n_out): {index: definition fields after the index}, sized by the 5001 row."""
    n_in = n_out = 0
    ins, outs = {}, {}
    for r in rows:
        f = logic_library.norm(r)
        if f[0] == '5001' and len(f) > 3:
            n_in, n_out = int(f[2] or 0), int(f[3] or 0)
        elif f[0] == '5002' and len(f) > 2 and f[2].isdigit():
            ins[int(f[2])] = f[3:]
        elif f[0] == '5004' and len(f) > 2 and f[2].isdigit():
            outs[int(f[2])] = f[3:]
    return ({i: ins.get(i) for i in range(1, n_in + 1)}, {i: outs.get(i) for i in range(1, n_out + 1)}, n_in, n_out)


def _match(old, new, old_names, new_names):
    """{old index: (new index or None, how)}: by a name both versions give uniquely, else by position."""
    ok = [_key(n) for n in old_names] if old_names else []
    nk = [_key(n) for n in new_names] if new_names else []
    by_name = {}
    for j, k in enumerate(nk, 1):
        if k:
            by_name.setdefault(k, []).append(j)
    out = {}
    for i in old:
        k = ok[i - 1] if i - 1 < len(ok) else None
        cands = by_name.get(k, []) if k else []
        if len(cands) == 1 and cands[0] in new:
            out[i] = (cands[0], 'name')
        elif i in new:
            same_pos = nk[i - 1] if i - 1 < len(nk) else None
            out[i] = (i, 'position' if not (k and same_pos) or k == same_pos else 'position, renamed')
        else:
            out[i] = (None, 'gone')
    targets = [j for j, _ in out.values() if j is not None]
    if len(targets) != len(set(targets)):            # two old ports on one new port: names are not reliable
        out = {i: ((i, 'position') if i in new else (None, 'gone')) for i in old}
    taken = {j for j, _ in out.values() if j is not None}
    return out, sorted(j for j in new if j not in taken)


def _other_changes(old_rows, new_rows):
    """What changed besides the ports: the module header after its port counts, internal state, formula, rest."""
    def part(rows, test):
        return [r[4:] if r[0] == '5001' else r for r in (logic_library.norm(x) for x in rows) if test(r[0])]
    kinds = (('module header', lambda c: c == '5001'), ('internal state', lambda c: c == '5003'),
             ('formula', lambda c: c == '5012'),
             ('other definition rows', lambda c: c not in ('5001', '5002', '5003', '5004', '5012')))
    return [what for what, test in kinds if part(old_rows, test) != part(new_rows, test)]


def plan(old_rows, new_rows, old_names=None, new_names=None):
    """How a module's ports carry over: {'inputs': {old: [new, how]}, 'outputs': ..., 'added_inputs': {new: default},
    'added_outputs': [...], 'defaults': {old input: [old default, new default]}, 'other': [...], 'summary': str}."""
    oi, oo, n_oi, n_oo = ports(old_rows)
    ni, no, n_ni, n_no = ports(new_rows)
    on, nn = old_names or ([], []), new_names or ([], [])
    ins, added_in = _match(oi, ni, on[0], nn[0])
    outs, added_out = _match(oo, no, on[1], nn[1])
    defaults = {}
    for i, (j, _) in ins.items():
        od = (oi[i] or [None])[0]
        nd = (ni[j] or [None])[0] if j else None
        if j and od is not None and nd is not None and od != nd:
            defaults[i] = [od, nd]
    renamed = {}
    for side, m, names in (('inputs', ins, on[0]), ('outputs', outs, on[1])):
        new_side = nn[0] if side == 'inputs' else nn[1]
        for i, (j, how) in m.items():
            if how == 'position, renamed':
                renamed.setdefault(side, {})[i] = [names[i - 1], new_side[j - 1]]
    return {'inputs': {i: list(v) for i, v in ins.items()}, 'outputs': {i: list(v) for i, v in outs.items()},
            'renamed': renamed,
            'added_inputs': {j: (ni[j] or [None])[0] for j in added_in}, 'added_outputs': added_out,
            'defaults': defaults, 'other': _other_changes(old_rows, new_rows),
            'summary': '%d -> %d inputs, %d -> %d outputs' % (n_oi, n_ni, n_oo, n_no)}


def block_actions(p, used):
    """What one block needs: {'move_inputs': {old: new}, 'move_outputs': {...}, 'constants': {new input: value},
    'gone': [(side, index)], 'review': [text]}. used: {'inputs', 'outputs', 'constants'} of logic_usage (from 1)."""
    act = {'move_inputs': {}, 'move_outputs': {}, 'constants': {}, 'gone': [], 'review': []}
    for side, key in (('inputs', 'move_inputs'), ('outputs', 'move_outputs')):
        for i in sorted(used[side]):
            j, _ = p[side].get(i, [None, 'gone'])
            if j is None:
                act['gone'].append((side[:-1], i))
            elif j != i:
                act[key][i] = j
    for side in ('inputs', 'outputs'):
        for i, (old, new) in sorted(p.get('renamed', {}).get(side, {}).items()):
            if i in used[side]:
                act['review'].append('%s %d is used and now named "%s" (was "%s")' % (side[:-1], i, new, old))
    for i, (od, nd) in sorted(p['defaults'].items()):
        if i in used['inputs']:
            continue                               # linked or set: the default does not matter
        j = p['inputs'][i][0]
        if NUMBER.match(od):
            act['constants'][j] = od
        else:
            act['review'].append('input %d relied on its default %s, which is %s now' % (i, od, nd))
    return act


def apply(body, module_actions):
    """The source records with the block actions done: links and constants moved, constants added after the block's
    last constant (else its last connection, else its block record). module_actions: {block ID: actions}. Returns
    (new body, [change texts])."""
    acts = {b: a for b, a in module_actions.items() if a['move_inputs'] or a['move_outputs'] or a['constants']}
    if not acts:
        return list(body), []
    out, changes = [], []
    last = {}
    for line in body:
        code = line.split('|', 1)[0]
        if code in ('20105', '20111', '20101'):
            f = line.split('|')
            if code == '20105' and len(f) > 7:
                if f[4] in acts and f[5].isdigit():
                    new = acts[f[4]]['move_inputs'].get(int(f[5]) + 1)
                    if new:
                        changes.append('block %s: link to input %d moved to input %d' % (f[4], int(f[5]) + 1, new))
                        f[5] = str(new - 1)
                if f[6] in acts and f[7].isdigit():
                    new = acts[f[6]]['move_outputs'].get(int(f[7]) + 1)
                    if new:
                        changes.append('block %s: link from output %d moved to output %d'
                                       % (f[6], int(f[7]) + 1, new))
                        f[7] = str(new - 1)
                line = '|'.join(f)
                for b in (f[4], f[6]):
                    if b in acts:
                        last[b] = (len(out), 1, f[2])
            elif code == '20111' and len(f) > 5 and f[3] in acts:
                new = acts[f[3]]['move_inputs'].get(int(f[5]) + 1) if f[5].isdigit() else None
                if new:
                    changes.append('block %s: constant on input %d moved to input %d' % (f[3], int(f[5]) + 1, new))
                    f[5] = str(new - 1)
                line = '|'.join(f)
                last[f[3]] = (len(out), 2, f[2])
            elif code == '20101' and len(f) > 2 and f[1] in acts:
                last[f[1]] = (len(out), 0, f[2])
        out.append(line)
    inserts = {}
    for b, a in acts.items():
        if not a['constants'] or b not in last:
            continue
        pos, _, ws = last[b]
        for j, value in sorted(a['constants'].items()):
            inserts.setdefault(pos, []).append('20111|0|%s|%s||%d|%s' % (ws, b, j - 1, value))
            changes.append('block %s: input %d keeps its old default %s as a constant' % (b, j, value))
    for pos in sorted(inserts, reverse=True):
        out[pos + 1:pos + 1] = inserts[pos]
    return out, changes


# ------------------------------------------------------------------------------------------------ self-test

def _def(mid, ins, n_out, formula='EN[1]', state=()):
    rows = ['5001|%s|%d|%d|0|%d|1' % (mid, len(ins), n_out, len(state))]
    rows += ['5002|%s|%d|%s' % (mid, i, d) for i, d in enumerate(ins, 1)]
    rows += ['5003|%s|%d|0|%s' % (mid, i, s) for i, s in enumerate(state, 1)]
    rows += ['5004|%s|%d|0|0|1' % (mid, i) for i in range(1, n_out + 1)]
    rows.append('5012|%s|0|""|"%s"|""|1|0|0|0' % (mid, formula))
    return rows


def run_self_test():
    checks = []
    # appended input with a default that keeps the old behaviour (as 9069/9070 in Expert 4.13)
    p = plan(_def('1', ['0', '1'], 2), _def('1', ['0', '1', '0'], 2))
    checks.append(('an appended input: links stay, the new input is reported with its default',
                   p['inputs'] == {1: [1, 'position'], 2: [2, 'position']} and p['added_inputs'] == {3: '0'}
                   and p['other'] == []))
    # an input inserted in front, found by name
    old_n = (['E1 Wert', 'E2 Sperre'], ['A1'])
    new_n = (['E1 Modus', 'E2 Wert', 'E3 Sperre'], ['A1'])
    p = plan(_def('2', ['0', '0'], 1), _def('2', ['1', '0', '0'], 1), old_n, new_n)
    checks.append(('an input inserted in front: the old inputs are found by name and move',
                   p['inputs'] == {1: [2, 'name'], 2: [3, 'name']} and p['added_inputs'] == {1: '1'}))
    used = {'inputs': {1, 2}, 'outputs': {1}, 'constants': {2}}
    a = block_actions(p, used)
    body = ['20101|7|5|0|x|0|0|2|0|0|0|0', '20105|0|5|0|7|0|3|0|0', '20105|0|5|0|4|0|7|0|0', '20111|0|5|7||1|9']
    nb, ch = apply(body, {'7': a})
    checks.append(('links and constants move with their input; outputs stay',
                   nb == ['20101|7|5|0|x|0|0|2|0|0|0|0', '20105|0|5|0|7|1|3|0|0', '20105|0|5|0|4|0|7|0|0',
                          '20111|0|5|7||2|9'] and len(ch) == 2))
    # changed default on an input the block left at its default (as 18052 in Expert 4.13)
    p = plan(_def('3', ['0', '0'], 1), _def('3', ['0', '-1'], 1))
    a = block_actions(p, {'inputs': {1}, 'outputs': set(), 'constants': set()})
    nb, ch = apply(['20101|8|5|0|x|0|0|3|0|0|0|0', '20105|0|5|0|8|0|3|0|0', '20107|9|5|0|y|0|0|2|0'], {'8': a})
    checks.append(('a changed default on an unused input: the old default becomes a constant after the block\'s '
                   'last link', nb[2] == '20111|0|5|8||1|0' and nb[3].startswith('20107|') and len(ch) == 1))
    a2 = block_actions(p, {'inputs': {1, 2}, 'outputs': set(), 'constants': {2}})
    checks.append(('a changed default on an input that is set: nothing to do', a2['constants'] == {}))
    # removed input that a block uses
    p = plan(_def('4', ['0', '0'], 1), _def('4', ['0'], 1))
    a = block_actions(p, {'inputs': {2}, 'outputs': set(), 'constants': set()})
    checks.append(('a used input the new version lacks cannot be converted', a['gone'] == [('input', 2)]))
    # formula and state changes are reported, not converted
    p = plan(_def('5', ['0'], 1, state=['-1']), _def('5', ['0'], 1, formula='EN[1]+1', state=['0']))
    checks.append(('formula and internal state changes are reported', p['other'] == ['internal state', 'formula']))
    # ambiguous names fall back to positions
    p = plan(_def('6', ['0', '0'], 1), _def('6', ['0', '0', '0'], 1), (['E1 a', 'E2 b'], []),
             (['E1 b', 'E2 x', 'E3 c'], []))
    p2 = plan(_def('7', ['0'], 1), _def('7', ['0'], 1), (['E1 Trigger'], []), (['E1 On/Off'], []))
    checks.append(('a used port with another name at the same place is reported',
                   block_actions(p2, {'inputs': {1}, 'outputs': set(), 'constants': set()})['review']
                   == ['input 1 is used and now named "E1 On/Off" (was "E1 Trigger")']))
    checks.append(('names that would put two ports on one: positions are used',
                   p['inputs'] == {1: [1, 'position'], 2: [2, 'position']}))
    # logstruc and HSL names
    ls = names_logstruc('item|"Gate"|"AND"|2|9002|0|2|"E1"|"E2"|2|"A1"|"A2 neg"|"HS (A1)"|"HS (A2)"\n')
    hs = names_hsl('5000|"G\\M"|0|2|"E1 x"|"E2 y"|1|"A1 z"\n')
    checks.append(('port names from logstruc.txt and from an HSL 5000 line',
                   ls == {'9002': (['E1', 'E2'], ['A1', 'A2 neg'])} and hs == (['E1 x', 'E2 y'], ['A1 z'])))
    checks.append(('bare E1/A1 labels carry no name', _key('"E1"') is None and _key('E2 Wert') == 'wert'))
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', n))
    print('Ran %d checks, %d failed' % (len(checks), len(failed)))
    return not failed


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        sys.exit(0 if run_self_test() else 1)
    print(__doc__)
