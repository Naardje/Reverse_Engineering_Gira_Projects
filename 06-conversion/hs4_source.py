"""Read, sign and write Gira HS/FS Expert 4.13 project sources (.hs4). Experimental.

An .hs4 file holds the same pipe-separated source records as an Expert 4.4 .hs3 file (text, CP1252, CRLF), but
without the header and the <@START>/<@END> sections:
- the first line is the 99999 record (file name, dates, Expert version and build, ...);
- the last line is `99991|<SIGN>`, with SIGN = MD5 of b"DC\\n" + every line before it, each CRLF-terminated,
  encoded as ASCII ("?" for every other character), in upper-case hex.

Observed on projects saved by Expert 4.13 (build 4.13.0.250731). Expert 4.13 opens a signed file and refuses a
changed one. Step 03 (hs3_source.py) reads and writes .hs4 templates through this module; step 06 converts .hs3
projects to .hs4 with it.
"""
import hashlib

ENCODING = 'cp1252'

# read() returns this marker plus the 99999 line as the header of an .hs4 file: that line must stay first
HS4_HEADER = ['#HS4']


class SourceError(ValueError):
    pass


def is_hs4(header):
    return header[:1] == HS4_HEADER


def looks_like_hs4(text, lines):
    """An .hs4 source starts with its 99999 record and has no .hs3 sections."""
    return text.startswith('99999|') and '<@START>' not in lines


def read(raw):
    """Return (header, body) of an .hs4 file given as bytes: header = HS4_HEADER + [the 99999 line], body = every
    line between it and the signature line."""
    text = raw.decode(ENCODING)
    if '\r\n' not in text:
        raise SourceError('not an HS4 source (no CRLF line endings)')
    lines = text.split('\r\n')
    return read_lines(text, lines)


def read_lines(text, lines):
    if not looks_like_hs4(text, lines):
        raise SourceError('not an HS4 source (the first line is not a 99999 record)')
    if lines and lines[-1] == '':
        lines = lines[:-1]
    if not lines or not lines[-1].startswith('99991|'):
        raise SourceError('not an HS4 source (no 99991 signature line)')
    return list(HS4_HEADER) + lines[:1], lines[1:-1]


def checksum(lines):
    """Signature of an .hs4 file over every line before the signature line (the 99999 line included)."""
    text = 'DC\\n' + ''.join(l + '\r\n' for l in lines)
    return hashlib.md5(text.encode('ascii', 'replace')).hexdigest().upper()


def verify(raw):
    """Return (ok, expected, [found]) for an .hs4 file given as bytes."""
    header, body = read(raw)
    expected = checksum(header[1:] + body)
    found = [raw.decode(ENCODING).rstrip('\r\n').rsplit('\r\n', 1)[-1].split('|', 1)[1]]
    return found == [expected], expected, found


def rename(lines, filename):
    """Point the 99999 record (field 2: file name) to a new file name."""
    out = []
    for l in lines:
        f = l.split('|')
        if f[0] == '99999' and len(f) > 2:
            f[2] = filename
        out.append('|'.join(f))
    return out


def write(header, body_lines, filename=None):
    """Return the bytes of an .hs4 file, signed, for a header from read() (or first_line())."""
    if not is_hs4(header) or len(header) != 2 or not header[1].startswith('99999|'):
        raise SourceError('an HS4 header is %r plus one 99999 line' % HS4_HEADER)
    for l in body_lines:
        if '\r' in l or '\n' in l:
            raise SourceError('line break inside a record: %r' % l[:60])
        if l.startswith(('99999|', '99991|')):
            raise SourceError('a 99999 or 99991 line belongs in the header or the signature, not the body')
    lines = header[1:] + list(body_lines)
    if filename:
        lines = rename(lines, filename)
    text = ''.join(l + '\r\n' for l in lines)
    return (text + '99991|' + checksum(lines) + '\r\n').encode(ENCODING)


def header_from(reference_first_line, filename):
    """The header of a new .hs4 file: the 99999 line of a project saved by the target Expert (same Expert version
    and build), with the new file name. Its dates and the project's time stamp are kept as they are; Expert writes
    its own on the next save."""
    f = reference_first_line.split('|')
    if f[0] != '99999' or len(f) < 7:
        raise SourceError('not a 99999 line of an .hs4 file: %r' % reference_first_line[:60])
    f[2] = filename
    return list(HS4_HEADER) + ['|'.join(f)]


def expert_version(header):
    """(version, build) from the 99999 line of an .hs4 header, for example ('4.13', '4.13.0.250731')."""
    f = header[1].split('|')
    return f[4], f[6]


def run_self_test():
    first = '99999|1|t.hs4|01.01.26 10:00|4.13|01.01.26|4.13.0.250731|01012026100000000|8'
    body = ['1001|x', '11001|5|System\\Ä|0|0|0|1|0||||1|1', '99008|1']
    raw = ('\r\n'.join([first] + body) + '\r\n99991|' + checksum([first] + body) + '\r\n').encode(ENCODING)
    h, b = read(raw)
    renamed = write(h, b + ['1002|y'], 'n.hs4')
    checks = [
        ('read keeps the 99999 line in the header', is_hs4(h) and h[1] == first and b == body),
        ('write gives back the same bytes', write(h, b) == raw),
        ('signature: MD5 over "DC\\n" and every line, ASCII with "?", upper case',
         checksum([first] + body) == hashlib.md5(('DC\\n' + ''.join(l + '\r\n' for l in [first] + body))
                                                 .encode('ascii', 'replace')).hexdigest().upper()),
        ('verify accepts a signed file', verify(raw)[0]),
        ('verify refuses a changed line', not verify(raw.replace(b'1001|x', b'1001|z'))[0]),
        ('a renamed file is signed again and names itself', verify(renamed)[0]
         and renamed.startswith(b'99999|1|n.hs4|')),
        ('header_from keeps version and build, sets the file name',
         header_from(first, 'p.hs4') == HS4_HEADER + [first.replace('t.hs4', 'p.hs4')]
         and expert_version(h) == ('4.13', '4.13.0.250731')),
    ]
    for bad, why in ((b'1001|x\r\n', 'no 99999 line'), (first.encode() + b'\r\n1001|x\r\n', 'no signature')):
        try:
            read(bad)
            checks.append(('refuse: ' + why, False))
        except SourceError:
            checks.append(('refuse: ' + why, True))
    try:
        write(h, ['99991|X'])
        checks.append(('refuse a signature line in the body', False))
    except SourceError:
        checks.append(('refuse a signature line in the body', True))
    for name, ok in checks:
        print('%s %s' % ('ok  ' if ok else 'FAIL', name))
    return all(ok for _, ok in checks)


if __name__ == '__main__':
    import sys
    sys.exit(0 if run_self_test() else 1)
