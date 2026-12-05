"""Visualisation design: runtime records of a compiled HomeServer project -> HS3 design records.

A design is compiled from the design records of the HS3 (17101-17503, one set per design) and from the
design folder of the Expert installation in the project language (header, client data and texts are read
from <Expert>/designs/<lang>/<design>/client.hsc and are not stored in the HS3). Mapping, measured on the
vendor sample project and on a real project (see FORMAT-NOTES.md):

    8012 design list            -> 10005|id|DESIGN|DESIGN|1|1
    8021 images                 -> 17301|id|DESIGN|label|CODE|file|mime
    8015/8016 dynamic images    -> 17201|id|DESIGN|label|CODE|1|image id  /  17202|0|parent|from|to|image id|
    8018/8019 dynamic texts     -> 17101|id|DESIGN|label|CODE|fields...   /  17102|0|parent|from|to|text
                                   (8018 numbers 1-3 are the design's built-in formats, texts start at 5)
    8040/8041 dynamic colours   -> 17401|id|DESIGN|label|CODE|colour      /  17402|0|parent|from|to|colour
    8044 fonts                  -> 17501|id|DESIGN|label|font|size|bold|font|size|bold|number
    8074 text styles            -> 17502|id|DESIGN|label|CODE|font id|colour
    colours: runtime RRGGBB hex, source decimal BGR.

Codes and labels of dynamic images and texts are not compiled; they are taken from the installed design
definition when its entries line up with the runtime ones, otherwise neutral ones are generated.
"""
import pathlib
import re

DESIGN_RECORDS = ('10005', '17101', '17102', '17201', '17202', '17301', '17302', '17303', '17304', '17308',
                  '17401', '17402', '17501', '17502', '17503')


def unq(v):
    return v[1:-1].replace('""', '"') if len(v) >= 2 and v[0] == '"' and v[-1] == '"' else v


def split(line):
    """Split a runtime record, keeping quoted fields (which may contain '|') together."""
    out, cur, quoted = [], '', False
    for ch in line:
        if ch == '"':
            quoted = not quoted
        if ch == '|' and not quoted:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    out.append(cur)
    return out


def bgr(hexcolour):
    h = hexcolour.strip()
    if not re.match(r'^[0-9A-Fa-f]{6}$', h):
        return None
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return str(b << 16 | g << 8 | r)


# --------------------------------------------------------------------------- installed design

def read_hsc(path):
    """Parse a client.hsc into {type: [fields...]} (fields after the type)."""
    out = {}
    for raw in pathlib.Path(path).read_bytes().decode('latin-1').splitlines():
        line = raw.rstrip('\r')
        if not line or line.startswith(('#', '!')) or '|' not in line:
            continue
        p = line.split('|')
        out.setdefault(p[0], []).append(p[1:])
    return out


def languages(expert_root):
    """[(code, name)] from dat/langopt.dat of the installation."""
    p = pathlib.Path(expert_root, 'dat', 'langopt.dat')
    if not p.exists():
        return []
    return [(f[1], f[2]) for f in (l.split('|') for l in p.read_bytes().decode('latin-1').splitlines())
            if len(f) >= 3 and f[0] == 'LNG']


def supplied_design(design, design_dirs):
    """client.hsc of a design folder the user supplied (--design-dir): a folder holding client.hsc, or a folder
    of such folders (a project folder, Expert's designs/<lang>), whose client.hsc names the design (type 1 field 1;
    the folder name may differ). None when no supplied folder holds it."""
    for d in design_dirs or ():
        d = pathlib.Path(d)
        for hsc in [d / 'client.hsc'] + sorted(d.glob('*/client.hsc')):
            if not hsc.is_file():
                continue
            head = read_hsc(hsc).get('1', [])
            if head and head[0] and head[0][0].upper() == design.upper():
                return hsc
    return None


def detect(records, expert_root, design_dirs=()):
    """Design name and project language of the compiled project: the design comes from 8012, the language
    is the one whose installed design texts (client.hsc type 900) match the runtime texts (8043). A design the
    user supplied (design_dirs) is used before an installed one; its language is still told by the installed
    designs, as its own texts are the project's.
    Returns (design, title, language code, language name, hsc path) or None when no design is compiled."""
    heads = [split(l) for l in records if l.startswith('8012|')]
    if not heads:
        return None
    design, title = unq(heads[0][2]), unq(heads[0][3])
    texts = {(f[2], unq(f[3])) for f in (split(l) for l in records if l.startswith('8043|')) if f[1] == heads[0][1]}
    own = supplied_design(design, design_dirs)
    best = None
    for code, name in languages(expert_root) if expert_root else []:
        # a project's own copy of a standard design may carry a language suffix (D1024V_EN = English D1024V)
        base = design[:-3] if design.upper().endswith('_' + code.upper()) else design
        hscs = [pathlib.Path(expert_root, 'designs', code, base, 'client.hsc')]
        if own is not None:          # language only: every installed design of the language counts
            hscs = sorted(pathlib.Path(expert_root, 'designs', code).glob('*/client.hsc'))
        for hsc in hscs:
            if not hsc.exists():
                continue
            d = read_hsc(hsc)
            score = len(texts & {(f[0], f[1]) for f in d.get('900', []) if len(f) >= 2})
            score += 1 if any(len(f) >= 2 and f[1] == title for f in d.get('1', [])) else 0
            if best is None or score > best[0]:
                best = (score, code, name, hsc)
    if own is not None:
        return design, title, best[1] if best else None, best[2] if best else None, own
    if best is None:
        return design, title, None, None, None
    return design, title, best[1], best[2], best[3]


# --------------------------------------------------------------------------- conversion

def compile_text(fields):
    """Runtime form (8018 fields after the number) of a dynamic text definition (17101 fields after the code):
    type 2 numbers carry their decimals as a printf format, type 3 (14-byte text) compiles to an empty type 2."""
    f = list(fields)
    if f and f[0] == '3':
        return ['2', '', '', '%.0f', '']
    if f and f[0] == '2' and len(f) > 3 and f[3].isdigit():
        f[3] = '%.0f' if f[3] == '0' else '%%0.%sf' % f[3]
    return f


def design_lines(records, design, hsc, first_id, report):
    """Runtime design records of design number 1 -> HS3 design records. Returns (lines, image files used)."""
    d = read_hsc(hsc) if hsc else {}
    rec = {}
    for l in records:
        rec.setdefault(l.split('|', 1)[0], []).append(split(l))
    num = '1'
    nid = [first_id]

    def new():
        nid[0] += 1
        return str(nid[0] - 1)

    lines = []
    head = next((f for f in rec.get('8012', []) if f[1] == num), None)
    lines.append('10005|%s|%s|%s|1|1' % (new(), design, design))
    if len([f for f in rec.get('8012', [])]) > 1:
        report['problems'].append('design: %d designs compiled; only the first is reconstructed' % len(rec['8012']))

    # images: every image of the installed design, plus compiled images it does not have
    img, files = {}, {}
    known = {}
    for f in d.get('100', []) + d.get('101', []):
        if len(f) >= 4:
            known[f[0].upper()] = (f[1], f[0], f[2], f[3])
    compiled = [f for f in rec.get('8021', []) if f[1] == num]
    for code, (label, c, file, mime) in known.items():
        img[code] = new()
        lines.append('17301|%s|%s|%s|%s|%s|%s' % (img[code], design, label, c, file, mime))
    for f in compiled:
        code = unq(f[2]).upper()
        path = unq(f[3])
        files[code] = path
        if code not in img:
            img[code] = new()
            lines.append('17301|%s|%s|Recovered\\%s|%s|%s|%s' % (img[code], design, unq(f[2]), unq(f[2]),
                                                                path.rsplit('/', 1)[-1], unq(f[4])))

    def image(name, what):
        i = img.get(unq(name).upper())
        if i is None and unq(name):
            report['problems'].append('design: %s refers to image %s, which is not compiled' % (what, unq(name)))
        return i or ''

    # dynamic images
    heads, rows = rec.get('8015', []), rec.get('8016', [])
    inst = d.get('300', [])
    aligned = len(inst) == len(heads)
    parent = {}
    for k, f in enumerate(heads):
        code, label = (inst[k][1], inst[k][2]) if aligned else ('RS%s' % f[1], 'Recovered\\Dynamic image %s' % f[1])
        parent[f[1]] = new()
        lines.append('17201|%s|%s|%s|%s|1|%s' % (parent[f[1]], design, label, code, image(f[2], 'dynamic image %s' % f[1])))
    # the installed definition decides whether a row has its (empty) last field; the runtime always has it
    inst_rows = d.get('301', []) if aligned and len(d.get('301', [])) == len(rows) else None
    for k, f in enumerate(rows):
        if f[1] in parent:
            row = [parent[f[1]], f[3], f[4], image(f[5], 'dynamic image %s' % f[1])]
            last = unq(f[6]) if len(f) > 6 else ''
            if last or inst_rows is None or len(inst_rows[k]) > 5:
                row.append(last)
            lines.append('17202|0|' + '|'.join(row))
    if heads and not aligned:
        report['problems'].append('design: %d dynamic images compiled, %d in the installed design; neutral codes '
                                  'and labels written' % (len(heads), len(inst)))

    # dynamic texts (8018 numbers below 5 are built-in formats of the design header)
    heads = [f for f in rec.get('8018', []) if int(f[1]) >= 5]
    inst = d.get('200', [])
    aligned = len(inst) == len(heads)
    parent = texts = {}
    for k, f in enumerate(heads):
        code, label = (inst[k][1], inst[k][2]) if aligned else ('RT%s' % f[1], 'Recovered\\Dynamic text %s' % f[1])
        parent[f[1]] = new()
        rest = [unq(v) for v in f[2:]]
        if aligned and compile_text(inst[k][3:]) == rest:
            rest = inst[k][3:]          # the installed entry compiles to exactly this (type 3 is not reversible)
        elif len(rest) > 3 and re.match(r'^%0?\.\d+f$', rest[3]):
            rest[3] = re.match(r'^%0?\.(\d+)f$', rest[3]).group(1)     # number format -> decimals
        lines.append('17101|%s|%s|%s|%s|%s' % (parent[f[1]], design, label, code, '|'.join(rest)))
    for f in rec.get('8019', []):
        if f[1] in parent:
            lines.append('17102|0|%s|%s|%s|%s' % (parent[f[1]], f[3], f[4], unq(f[5])))
    if heads and not aligned:
        report['problems'].append('design: %d dynamic texts compiled, %d in the installed design; neutral codes '
                                  'and labels written' % (len(heads), len(inst)))

    # dynamic colours (the code is compiled)
    labels = {f[1]: f[2] for f in d.get('400', []) if len(f) >= 3}
    parent = {}
    for f in rec.get('8040', []):
        code = unq(f[2])
        parent[f[1]] = new()
        lines.append('17401|%s|%s|%s|%s|%s' % (parent[f[1]], design, labels.get(code, 'Recovered\\' + code), code,
                                               bgr(unq(f[3])) or '0'))
    for f in rec.get('8041', []):
        if f[1] in parent:
            lines.append('17402|0|%s|%s|%s|%s' % (parent[f[1]], f[3], f[4], bgr(unq(f[5])) or '0'))

    # fonts and text styles
    labels = {f[0]: f[1] for f in d.get('700', []) if len(f) >= 2}
    font = {}
    for f in rec.get('8044', []):
        if f[1] != num:
            continue
        font[f[2]] = new()
        label = labels.get(f[2]) or '%s %s%s' % (unq(f[3]), f[4], ' Bold' if f[5] == '1' else '')
        lines.append('17501|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s' % (font[f[2]], design, label, unq(f[3]), f[4], f[5],
                                                             unq(f[6]), f[7], f[8], f[2]))
    labels = {f[1]: f[0] for f in d.get('701', []) if len(f) >= 2}
    styles = []
    for f in rec.get('8074', []):
        if f[1] != num:
            continue
        code = unq(f[2])
        if f[3] not in font:
            report['problems'].append('design: text style %s refers to font %s, which is not compiled' % (code, f[3]))
            continue
        styles.append(new())
        lines.append('17502|%s|%s|%s|%s|%s|%s' % (styles[-1], design, labels.get(code, 'Recovered\\' + code), code,
                                                  font[f[3]], bgr(unq(f[4])) or '0'))

    # symbol lists and default font come from the installed design
    for t, code in (('110', '17302'), ('111', '17303'), ('112', '17304'), ('116', '17308')):
        for f in d.get(t, []):
            lines.append('%s|0|%s|%s' % (code, design, '|'.join(img.get(c.upper(), '') for c in f)))
    for f in d.get('117', []):
        if f and f[0] in font:
            lines.append('17503|0|%s|%s' % (design, font[f[0]]))
    if head is None:
        report['problems'].append('design: no design header for design 1')
    maps = {'image': img, 'text': texts, 'font': font, 'style': {str(k): v for k, v in enumerate(styles, 1)},
            'next_id': nid[0]}
    return lines, files, maps


# --------------------------------------------------------------------------- QuadClient visualisation pages

ACTIONS = {'1': '1'}        # runtime element action -> source action (1 = go to page); others are reported


def qc_pages(records, design, maps, objects, first_id, report):
    """Runtime visualisation pages 8035 (backgrounds), 8036 (pages), 8038 (text elements) and 8022 (element
    actions) -> 18101, 18001, 18005. Returns (lines, background files {code: runtime path}, page ids in order)."""
    rec = {}
    for l in records:
        rec.setdefault(l.split('|', 1)[0], []).append(split(l))
    nid = [first_id]

    def new():
        nid[0] += 1
        return str(nid[0] - 1)

    lines, bg, bg_files, pages = [], {}, {}, {}
    for f in rec.get('8035', []):
        code = unq(f[2])
        if code.upper() in bg:
            continue
        bg[code.upper()] = new()
        path = unq(f[3])
        bg_files[code] = path
        lines.append('18101|%s|%s|Recovered\\Background %s|%s|%s|%s' % (bg[code.upper()], design, code, code,
                                                                       path.rsplit('/', 1)[-1], unq(f[4])))
    for f in rec.get('8036', []):
        pages[f[1]] = new()
        title = unq(f[2])
        logo = maps['image'].get(unq(f[4]).upper(), '')
        if unq(f[4]) and not logo:
            report['problems'].append('visu page %s: title image %s not found' % (f[1], unq(f[4])))
        if unq(f[5]).upper() not in bg:
            report['problems'].append('visu page %s: background %s not found' % (f[1], unq(f[5])))
        lines.append('18001|%s|%s|QC Visu\\%s|%s|%s|%s|%s|1' % (pages[f[1]], design, title.replace('\\', '/'),
                                                               bg.get(unq(f[5]).upper(), ''), title, unq(f[3]), logo))
    actions = {f[1]: f for f in rec.get('8022', [])}
    if rec.get('8037'):
        report['problems'].append('visu: %d image elements (8037) not reconstructed yet' % len(rec['8037']))
    for f in sorted(rec.get('8038', []), key=lambda f: int(f[2])):
        if f[1] not in pages or len(f) < 17:
            report['problems'].append('visu element %s has an unknown form or page' % f[2])
            continue
        text = unq(f[15])
        obj = ''
        if f[13] == '1':
            obj = objects.get(f[14], '')
            if not obj:
                report['problems'].append('visu element %s refers to object %s, which is not reconstructed' % (f[2], f[14]))
        dyn = maps['text'].get(f[12], '0') if f[12] != '0' else '0'
        style = maps['font'].get(f[7])         # runtime font number -> font record
        if style is None:
            report['problems'].append('visu element %s: font %s not found' % (f[2], f[7]))
            continue
        colour = bgr(unq(f[8])) or '0'
        action, params = '0', []
        a = actions.get(f[2])
        if a is not None:
            if a[2] in ACTIONS and a[2] == '1' and len(a) == 4 and a[3] in pages:
                action, params = ACTIONS[a[2]], [pages[a[3]]]
            else:
                report['problems'].append('visu element %s: action %s not reconstructed' % (f[2], '|'.join(a[2:])))
        name = 'T ' + (text or 'Element %s' % f[2]).replace('\\', '/')
        row = [new(), pages[f[1]], name, f[3], f[4], f[5], f[6], action, '0', obj or '0', f[13], text, dyn, style,
               str(int(f[11]) - 1), f[10], colour,
               bgr(unq(f[9])) or '-1',           # background colour, -1 = none
               unq(f[16]) if len(f) > 16 else '1']
        row += params + ['', '', '0', '0', '0']
        lines.append('18005|' + '|'.join(row))
    return lines, bg_files, [pages[k] for k in sorted(pages, key=int)]
