"""Read and write Gira HS/FS Expert 4.4 HS3 project sources (text, CP1252, CRLF).

The body is every line after `<@START>` up to `<@END>`. Its integrity value is
md5(b"DC\\n" + body) written in the header's SIGN line and on the line after `<@HEADER ...>`.
See FORMAT-NOTES.md. Experimental; only Expert 4.4 files were observed.

Expert 4.13 saves HS4 sources (.hs4): the same records, without header and sections, the first line a 99999
record, the last line `99991|<SIGN>` with SIGN = MD5 of b"DC\\n" + every line before it (CRLF-terminated),
encoded as ASCII ("?" for other characters), in upper-case hex. read() returns HS4_HEADER plus the 99999 line as their
header (that line must stay first), and write() with such a header writes that format.
"""
import hashlib
import re

ENCODING = 'cp1252'


class SourceError(ValueError):
    pass


def split_fields(line):
    """HS3 source lines are plain pipe-separated (no quoting, unlike runtime records)."""
    return line.split('|')


HS4_HEADER = ['#HS4']


def is_hs4(header):
    return header[:1] == HS4_HEADER


def read(raw):
    """Return (header_lines, body_lines) of an HS3 file (or an HS4 file: HS4_HEADER, every line but the
    signature) given as bytes."""
    text = raw.decode(ENCODING)
    if '\r\n' not in text:
        raise SourceError('not an HS3 source (no CRLF line endings)')
    lines = text.split('\r\n')
    if text.startswith('99999|') and '<@START>' not in lines:
        if lines and lines[-1] == '':
            lines = lines[:-1]
        if not lines or not lines[-1].startswith('99991|'):
            raise SourceError('not an HS4 source (no 99991 signature line)')
        # the leading 99999 record must stay the first line: it is kept in the header, not in the body
        return list(HS4_HEADER) + lines[:1], lines[1:-1]
    try:
        start = lines.index('<@START>')
        end = lines.index('<@END>', start)
    except ValueError:
        raise SourceError('not an HS3 source (<@START>/<@END> missing)')
    header = lines[:start + 1]
    if not any(l.startswith('<@HEADER') for l in header):
        raise SourceError('not an HS3 source (<@HEADER> missing)')
    return header, lines[start + 1:end]


def checksum(body_lines):
    body = ''.join(l + '\r\n' for l in body_lines).encode(ENCODING)
    return hashlib.md5(b'DC\\n' + body).hexdigest()


def checksum4(body_lines):
    text = 'DC\\n' + ''.join(l + '\r\n' for l in body_lines)
    return hashlib.md5(text.encode('ascii', 'replace')).hexdigest().upper()


def verify(raw):
    header, body = read(raw)
    if is_hs4(header):
        expected = checksum4(header[1:] + body)
        found = [raw.decode(ENCODING).rstrip('\r\n').rsplit('\r\n', 1)[-1].split('|', 1)[1]]
        return found == [expected], expected, found
    expected = checksum(body)
    found = [l.split(':', 1)[1].strip() for l in header if l.startswith('# SIGN:')]
    i = next(i for i, l in enumerate(header) if l.startswith('<@HEADER'))
    found.append(header[i + 1].strip())
    return all(f == expected for f in found), expected, found


def write(header, body_lines, filename=None):
    """Return the bytes of an HS3 file with the integrity value recomputed."""
    for l in body_lines:
        if '\r' in l or '\n' in l:
            raise SourceError('line break inside a record: %r' % l[:60])
    if is_hs4(header):
        lines = header[1:] + list(body_lines)
        if filename:
            lines = rename_body(lines, filename)
        text = ''.join(l + '\r\n' for l in lines)
        return (text + '99991|' + checksum4(lines) + '\r\n').encode(ENCODING)
    sign = checksum(body_lines)
    out = []
    after_header = False
    for l in header:
        if l.startswith('# SIGN:'):
            l = '# SIGN:     ' + sign
        elif after_header:
            l = sign
            after_header = False
        elif filename and l.startswith('# FILENAME:'):
            l = '# FILENAME: ' + filename
        if l.startswith('<@HEADER'):
            after_header = True
        out.append(l)
    text = '\r\n'.join(out) + '\r\n' + ''.join(l + '\r\n' for l in body_lines) + '<@END>\r\n'
    return text.encode(ENCODING)


def rename_body(body_lines, filename, windows_path=None):
    """Point the project-name records (99999 file name, 99996 last save path) to a new file name."""
    out = []
    for l in body_lines:
        f = split_fields(l)
        if f[0] == '99999' and len(f) > 2:
            f[2] = filename
        elif f[0] == '99996' and windows_path and len(f) > 8:
            f[8] = windows_path
        out.append('|'.join(f))
    return out


def records(body_lines, code):
    return [split_fields(l) for l in body_lines if l.split('|', 1)[0] == code]


def is_record(line):
    return bool(re.match(r'^\d+\|', line))
