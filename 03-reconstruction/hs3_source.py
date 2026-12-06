"""Read and write Gira HS/FS Expert 4.4 HS3 project sources (text, CP1252, CRLF).

The body is every line after `<@START>` up to `<@END>`. Its integrity value is
md5(b"DC\\n" + body) written in the header's SIGN line and on the line after `<@HEADER ...>`.
See FORMAT-NOTES.md. Experimental; only Expert 4.4 files were observed.

Expert 4.13 sources (.hs4) are handled by step 06's hs4_source.py: read() and verify() recognise them, and
write() with an HS4 header (HS4_HEADER plus the 99999 line) writes and signs that format. Converting an existing
.hs3 project to .hs4 is step 06 (hs3_to_hs4.py).
"""
import hashlib
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / '06-conversion'))
import hs4_source  # noqa: E402  (the .hs4 format lives in step 06)

ENCODING = 'cp1252'


class SourceError(ValueError):
    pass


def split_fields(line):
    """HS3 source lines are plain pipe-separated (no quoting, unlike runtime records)."""
    return line.split('|')


HS4_HEADER = hs4_source.HS4_HEADER
is_hs4 = hs4_source.is_hs4
checksum4 = hs4_source.checksum


def read(raw):
    """Return (header_lines, body_lines) of an HS3 file (or an HS4 file: HS4_HEADER, every line but the
    signature) given as bytes."""
    text = raw.decode(ENCODING)
    if '\r\n' not in text:
        raise SourceError('not an HS3 source (no CRLF line endings)')
    lines = text.split('\r\n')
    if hs4_source.looks_like_hs4(text, lines):
        try:
            return hs4_source.read_lines(text, lines)
        except hs4_source.SourceError as e:
            raise SourceError(str(e))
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


def verify(raw):
    header, body = read(raw)
    if is_hs4(header):
        return hs4_source.verify(raw)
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
        try:
            return hs4_source.write(header, body_lines, filename)
        except hs4_source.SourceError as e:
            raise SourceError(str(e))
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
