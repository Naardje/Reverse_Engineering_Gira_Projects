"""Gira HomeServer read-only recovery client for authorized Gira 4.4 systems.

Private IPv4 LAN only. No arbitrary request archives, upload, reset, delete,
firmware, access bypass or remote file path selection. Normal admin auth only.
Protocol evidence: Gira 4.4 hs_main, hs_load.Main/getPrg/getRemanent,
hs_rpc.doAdminInit/doUpload/checkCodeInt/getCodePart1/getCodePart2.
This is an experimental client; no live claim. Server faults can cause restart.
"""
import datetime as dt
import getpass
import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import socket
import struct
import sys
import time
import warnings
import zipfile
import xml.etree.ElementTree as ET
import xml.parsers.expat
from pathlib import Path

VERSION = b'145\r\n'
MAX_REQUEST = 2048
MAX_ZIP = 64 * 1024 * 1024
MAX_PROGRAM = 96 * 1024 * 1024
MAX_REMANENT = 16 * 1024 * 1024
MODES = {'rem': ('getrem.bef', 'rem.dat', MAX_REMANENT),
         'prg': ('getprg.bef', 'prg.dat', MAX_PROGRAM)}

class Blocked(Exception):
    """Only controlled messages are displayed; no credentials or raw response."""


def require(ok, message):
    if not ok:
        raise Blocked(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def digest_hex(data):
    return hashlib.md5(data).hexdigest().upper().encode('ascii')


def sign(password, tan, data):
    # The original Gira admin challenge uses this legacy construction, not HMAC-MD5.
    # No password is sent as plaintext. Only supplied account credentials are used.
    require(isinstance(password, bytes) and 1 <= len(password) <= 64,
            'Wachtwoord moet 1-64 ISO-8859-1 bytes bevatten.')
    require(isinstance(tan, bytes) and re.fullmatch(rb'[1-9][0-9]{0,8}', tan),
            'Ongeldige TAN in antwoord van server.')
    padded = password.ljust(64, b'\x00')
    key1 = bytes(v ^ 0x5c for v in padded)
    key2 = bytes(v ^ 0x36 for v in padded)
    inner = digest_hex(key2 + tan + data)
    return digest_hex(key1 + tan + inner)


def request_archive(mode):
    require(mode in MODES, 'Onbekende modus; geblokkeerd.')
    marker, _, _ = MODES[mode]
    mem = io.BytesIO()
    # Build two entries from literal data only. No disk file or path can be supplied.
    with zipfile.ZipFile(mem, 'w', compression=zipfile.ZIP_STORED,
                         allowZip64=False) as z:
        for name, data in [('version.dat', VERSION), (marker, b'')]:
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED
            z.writestr(info, data)
    payload = mem.getvalue()
    validate_request_archive(mode, payload)
    return payload


def validate_request_archive(mode, payload):
    require(mode in MODES and isinstance(payload, bytes) and
            0 < len(payload) <= MAX_REQUEST, 'Ongeldig aanvraagarchief.')
    marker, _, _ = MODES[mode]
    with zipfile.ZipFile(io.BytesIO(payload), 'r') as z:
        entries = z.infolist()
        require(len(entries) == 2 and {e.filename for e in entries} ==
                {'version.dat', marker}, 'Niet-toegestane ZIP-inhoud: transfer geblokkeerd.')
        require(not z.comment and all(not e.is_dir() and not e.extra and
                not e.comment and e.compress_type == zipfile.ZIP_STORED and
                not e.flag_bits and e.file_size <= len(VERSION) and
                e.compress_size == e.file_size for e in entries),
                'Onverwachte ZIP-eigenschappen: transfer geblokkeerd.')
        require(z.read('version.dat') == VERSION and z.read(marker) == b'',
                'Versie of leesmarkering onjuist; transfer geblokkeerd.')
        require(z.testzip() is None, 'ZIP-controle mislukt.')


def init_request(username):
    require(isinstance(username, str) and
            re.fullmatch(r'[A-Za-z0-9._-]{1,64}', username),
            'Gebruik de bestaande admin-gebruikersnaam (ASCII letters/cijfers/punt/streepje).')
    return ('get /hsadmin?cmd=init&user=' + username + ' HTTP/1.0\r\n\r\n').encode('ascii')


def transfer_request(mode, password, tan, handle):
    require(mode in MODES, 'Onbekende modus; geblokkeerd.')
    require(isinstance(handle, bytes) and re.fullmatch(rb'[0-9]{1,10}', handle),
            'Ongeldig admin-handle.')
    # Gira names the original bidirectional transfer endpoint 'upload'.
    # The content is *only* a version and an empty read marker.
    query = b'cmd=upload&hnd=' + handle
    proof = sign(password, tan, query)
    archive = request_archive(mode)
    validate_request_archive(mode, archive)
    # 4-byte little-endian total frame length, ZIP payload, 32 ASCII hex signature.
    prefix = struct.pack('<I', len(archive) + 36)
    body = prefix + archive + sign(password, tan, prefix + archive)
    require(len(body) == struct.unpack('<I', body[:4])[0] and
            len(archive) <= MAX_REQUEST, 'Interne lengtecontrole mislukt.')
    return b'get /hsadmin?' + query + b'&code=' + proof + b' HTTP/1.0\r\n\r\n', body


class WireReader:
    def __init__(self, sock, seconds):
        self.sock = sock
        self.deadline = time.monotonic() + seconds
        self.buffer = bytearray()
        self.eof = False

    def more(self):
        if self.eof:
            return False
        remaining = self.deadline - time.monotonic()
        require(remaining > 0, 'Totale leestijd overschreden; geen herhaling.')
        self.sock.settimeout(min(remaining, 45))
        part = self.sock.recv(65536)
        if not part:
            self.eof = True
            return False
        self.buffer.extend(part)
        return True

    def need(self, count):
        while len(self.buffer) < count:
            require(self.more(), 'Verbinding voortijdig gesloten.')

    def consume(self, count):
        self.need(count)
        data = bytes(self.buffer[:count])
        del self.buffer[:count]
        return data

    def header(self, expected_type, ack_max=None):
        # Gira sends progress acknowledgements before the HTTP response.
        previous = -1
        count = 0
        self.need(1)
        while self.buffer[0] == ord('x'):
            require(ack_max is not None, 'Onverwachte voortgangsmarkering.')
            ack = self.consume(6)
            n = struct.unpack('<I', ack[1:5])[0]
            require(ack[5:] == b'y' and previous <= n <= ack_max and count < 64,
                    'Ongeldige transferbevestiging.')
            previous = n
            count += 1
            self.need(1)
        require(self.buffer[0] == ord('H'), 'Geen herkenbaar HTTP-antwoord.')
        while b'\r\n\r\n' not in self.buffer:
            require(len(self.buffer) < 16384, 'HTTP-header te groot.')
            require(self.more(), 'Onvolledig HTTP-antwoord.')
        at = self.buffer.index(b'\r\n\r\n')
        require(at <= 16384, 'HTTP-header te groot.')
        raw = self.consume(at + 4)[:-4]
        lines = raw.split(b'\r\n')
        require(re.fullmatch(rb'HTTP/1\.[01] 200(?: .*)?', lines[0]),
                'HTTP-aanvraag niet aanvaard.')
        headers = {}
        for line in lines[1:]:
            k, sep, v = line.partition(b':')
            require(sep and k and k.lower() not in headers, 'Onverwachte HTTP-header.')
            headers[k.lower()] = v.strip()
        require(headers.get(b'content-type', b'').split(b';')[0].strip().lower() == expected_type,
                'Onverwacht antwoordtype; gestopt.')
        require(not headers.get(b'transfer-encoding') and
                headers.get(b'content-encoding', b'identity').lower() == b'identity',
                'Onverwachte HTTP-encoding; gestopt.')
        return headers, count

    def body(self, headers, max_size):
        declared = headers.get(b'content-length')
        if declared is not None:
            require(re.fullmatch(rb'[0-9]{1,10}', declared), 'Ongeldige antwoordlengte.')
            length = int(declared)
            require(length <= max_size, 'Antwoord te groot.')
        else:
            length = None
        while True:
            require(len(self.buffer) <= max_size, 'Antwoord te groot.')
            if length is not None and len(self.buffer) >= length:
                require(len(self.buffer) == length, 'Onverwachte extra antwoordbytes.')
                break
            if not self.more():
                break
        if length is not None:
            require(len(self.buffer) == length, 'Onvolledig antwoord.')
        result = bytes(self.buffer)
        self.buffer.clear()
        return result


def connect_local():
    raise Blocked('Explicit local connection required.')


def refuse_dtd(body):
    """Refuse a DTD or entity declaration in any encoding: expat reports them after decoding, so a
    UTF-16 document cannot hide them from the check (a byte search alone would miss it)."""
    def refuse(*_args):
        raise Blocked('Admin-init antwoord met DTD of entiteiten geweigerd.')
    parser = xml.parsers.expat.ParserCreate()
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.UnparsedEntityDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    try:
        parser.Parse(body, True)
    except (xml.parsers.expat.ExpatError, LookupError, ValueError):
        raise Blocked('Geen geldig admin-init XML; login niet bevestigd.') from None


def parse_init(body):
    require(0 < len(body) <= 32768 and b'<!DOCTYPE' not in body.upper() and
            b'<!ENTITY' not in body.upper(), 'Ongeldig admin-init antwoord.')
    refuse_dtd(body)
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise Blocked('Geen geldig admin-init XML; login niet bevestigd.') from None
    require(root.tag == 'HS' and len(root.findall('HND')) == 1 and
            len(root.findall('KEY')) == 1 and len(root.findall('SNO')) == 1,
            'Admin-init antwoord komt niet overeen met Gira 4.4.')
    try:
        tan = root.get('tan', '').encode('ascii')
        handle = (root.findtext('HND') or '').strip().encode('ascii')
    except UnicodeError:
        raise Blocked('Ongeldige admin-init waarden.') from None
    require(re.fullmatch(rb'[1-9][0-9]{0,8}', tan) and
            re.fullmatch(rb'[0-9]{1,10}', handle), 'Ongeldige admin-init waarden.')
    return tan, handle


def parse_result(mode, signed_response, password, tan):
    require(mode in MODES, 'Onbekende modus.')
    require(32 < len(signed_response) <= MAX_ZIP + 32, 'Geen geldig ondertekend antwoord.')
    payload, signature = signed_response[:-32], signed_response[-32:]
    require(re.fullmatch(rb'[0-9A-F]{32}', signature) and
            hmac.compare_digest(sign(password, tan, payload), signature),
            'Antwoordhandtekening ongeldig; geen bestanden opgeslagen.')
    _, expected, limit = MODES[mode]
    require(payload.startswith(b'PK\x03\x04'), 'Ondertekend antwoord is geen ZIP.')
    # Only read specific names, never extract arbitrary paths.
    with zipfile.ZipFile(io.BytesIO(payload), 'r') as z:
        infos = z.infolist()
        names = [e.filename for e in infos]
        allowed = {expected, 'version.dat', 'prot.dat'}
        require(len(infos) <= 3 and len(set(names)) == len(names) and
                set(names) <= allowed and 'version.dat' in names,
                'Onverwachte inhoud van het serverarchief; geen bestanden opgeslagen.')
        for e in infos:
            cap = limit if e.filename == expected else 1024 * 1024
            require(not e.is_dir() and not (e.flag_bits & 1) and
                    e.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and
                    0 <= e.file_size <= cap, 'Onverwachte grootte of ZIP-inhoud.')
        require(z.read('version.dat').strip() == VERSION.strip(),
                'Serverversie wijkt af van gecontroleerde protocolversie.')
        require(expected in names, 'Server antwoordde geldig, maar het gevraagde bestand ontbreekt.')
        data = z.read(expected)
        require(len(data) > 0, 'Gevraagd bestand is leeg.')
        if mode == 'prg':
            # Exact size field read by firmware getPrg before returning its storage segment.
            require(len(data) >= 29 and struct.unpack_from('<i', data, 25)[0] == len(data),
                    'prg.dat komt niet overeen met de in firmware aangetoonde lengte.')
        result = {expected: data, 'version.dat': z.read('version.dat')}
        if 'prot.dat' in names:
            result['prot.dat'] = z.read('prot.dat')
    return result


def fetch(mode, username, password, progress=print, connector=connect_local):
    # Check before connecting; any error aborts the current run. No retry loop.
    require(mode in MODES, 'Onbekende modus; geblokkeerd.')
    require(isinstance(password, bytes) and 1 <= len(password) <= 64,
            'Ongeldig wachtwoordformaat.')
    req = init_request(username)
    request_archive(mode)
    progress('Starting authenticated admin session ...')
    with connector() as sock:
        sock.settimeout(15)
        sock.sendall(req)
        wire = WireReader(sock, 30)
        header, _ = wire.header(b'text/html')
        tan, handle = parse_init(wire.body(header, 32768))
    progress('Admin-init received; constructing read-only request locally.')
    head, body = transfer_request(mode, password, tan, handle)
    # Independent final archive guard immediately before transmit.
    require(len(body) <= MAX_REQUEST + 36 and
            struct.unpack('<I', body[:4])[0] == len(body), 'Aanvraaglengte ongeldig.')
    validate_request_archive(mode, body[4:-32])
    require(hmac.compare_digest(sign(password, tan, body[:-32]), body[-32:]),
            'Interne handtekeningcontrole mislukt.')
    progress('Sending only version.dat and empty ' + MODES[mode][0] + ' ...')
    with connector() as sock:
        sock.settimeout(20)
        sock.sendall(head + body)
        progress('Waiting for response; do not interrupt the connection.')
        wire = WireReader(sock, 240)
        header, ack_count = wire.header(b'application/octet-stream', ack_max=len(body))
        response = wire.body(header, MAX_ZIP + 32)
    progress('Response received; validating signature, ZIP and file ...')
    files = parse_result(mode, response, password, tan)
    return files, {'authenticated_response': True, 'progress_acknowledgements': ack_count,
                   'response_bytes': len(response), 'request_archive_members':
                       ['version.dat', MODES[mode][0]],
                   'files': {n: {'bytes': len(data), 'sha256': sha256(data)}
                             for n, data in files.items()}}


def write_new(path, data):
    """Create a new file atomically, never overwriting: the content is written to a hidden temporary
    file and then hard-linked to the final name (which fails if it exists). Without hard-link support
    the name is reserved exclusively and replaced by the complete file."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(17, 'File exists', str(path))
    tmp = path.with_name('.%s.%s.partial' % (path.name, os.urandom(4).hex()))
    try:
        with tmp.open('xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(str(tmp), str(path))
        except FileExistsError:
            raise
        except (OSError, NotImplementedError, AttributeError):
            with path.open('xb'):
                pass
            os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            tmp.unlink()


def save_files(root, mode, files):
    for name in files:
        require(name in {MODES[mode][1], 'version.dat', 'prot.dat'},
                'Onverwachte uitvoernaam.')
    dest = root / mode
    dest.mkdir(exist_ok=False)
    for name, data in files.items():
        write_new(dest / name, data)
    return dest


def local_target(host, port, tunnel=False):
    """(address, port) of the HomeServer: an RFC 1918 private IPv4 address only. With tunnel (an explicit opt-in,
    for a tunnel such as an SSH port forward that ends on this computer) a loopback address 127.x is accepted too;
    a host name or a public address never is."""
    try:
        address = ipaddress.IPv4Address(host)
        number = int(port or '8000')
    except ValueError:
        raise Blocked('Enter a valid local IPv4 address and TCP port.') from None
    networks = ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16') + (('127.0.0.0/8',) if tunnel else ())
    require(any(address in ipaddress.IPv4Network(n) for n in networks),
            'Only RFC 1918 private IPv4 addresses are supported%s.' % (
                ' (or 127.x through a local tunnel)' if tunnel else ''))
    require(1 <= number <= 65535, 'TCP port must be between 1 and 65535.')
    return str(address), number


def interactive():
    print('Gira HomeServer PRG.DAT Extractor v0.1.0 (experimental)')
    print('Gira 4.4 transfer protocol 145. Read-only request; no project upload.')
    print('Use only on your own or explicitly authorized HomeServer on a trusted LAN.')
    print('Legacy transport is not encrypted. Internal server errors may cause a restart.')
    host_text, port_text = input('HomeServer IP address: ').strip(), input('HomeServer Expert port [8000]: ').strip()
    local_target(host_text, port_text)
    user = input('HomeServer Expert username: ').strip()
    init_request(user)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            password = getpass.getpass('HomeServer Expert password: ').encode('latin-1')
    except (UnicodeError, getpass.GetPassWarning):
        raise Blocked('Secure password input unavailable or unsupported encoding.') from None
    try:
        return extract(host_text, port_text, user, password,
                       lambda: input('Type PRG to confirm the read request and possible interruption: ') == 'PRG')
    finally:
        del password


def extract(host_text, port_text, user, password, confirm, progress=None, base=None, connector=None, tunnel=False):
    """Read PRG.DAT from the HomeServer into a new HS-Recovery-<time> folder in base (default: this folder).
    The inputs are checked first; confirm() is asked before anything is sent and must return True. Used by the
    console (interactive) and by the recovery window, which passes the password from a masked field. tunnel: also
    accept 127.x, for a tunnel ending on this computer (explicit opt-in of the window)."""
    progress = progress or (lambda s: print(s, flush=True))
    host, port = local_target(host_text.strip(), port_text.strip(), tunnel)
    user = user.strip()
    init_request(user)
    require(isinstance(password, bytes) and 1 <= len(password) <= 64, 'Password must be 1-64 ISO-8859-1 bytes.')
    require(confirm(), 'Cancelled; nothing sent.')
    folder = Path(base or Path(__file__).resolve().parent) / ('HS-Recovery-' + dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    folder.mkdir(exist_ok=False)
    report = {'tool': 'Gira HomeServer PRG.DAT Extractor v0.1.0',
              'firmware_transfer_version': 145,
              'started_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
              'complete': False, 'results': {}, 'through_local_tunnel': bool(tunnel)}
    code = 1
    try:
        files, details = fetch('prg', user, password, progress=progress,
                               connector=connector or (lambda: socket.create_connection((host, port), timeout=8)))
        dest = save_files(folder, 'prg', files)
        report['results']['prg'] = {'status': 'verified_download', **details}
        report['complete'] = True
        progress('Verified download: ' + str(dest / 'prg.dat'))
        progress('SHA-256: ' + details['files']['prg.dat']['sha256'])
        code = 0
    except Blocked as e:
        report['results']['prg'] = {'status': 'blocked_or_incomplete', 'reason': str(e)}
        progress('Stopped: ' + str(e))
    except (OSError, EOFError, zipfile.BadZipFile, RuntimeError, ValueError, struct.error) as e:
        report['results']['prg'] = {'status': 'failed', 'error_type': type(e).__name__}
        progress('Stopped: ' + type(e).__name__ + '. No automatic retry.')
    finally:
        report['finished_utc'] = dt.datetime.now(dt.timezone.utc).isoformat()
        write_new(folder / 'manifest.json', json.dumps(report, indent=2).encode('utf-8'))
        progress('Local report: ' + str(folder / 'manifest.json'))
        progress('Project files may contain confidential data. Do not publish them.')
    return code


def selftest():
    # No real network connections in these tests. A scripted transport provides
    # fragmented HTTP headers, progress ACKs and signed fixture ZIPs.
    import unittest
    from unittest.mock import patch

    class MockSocket:
        def __init__(self, response):
            self.response = bytearray(response)
            self.sent = bytearray()
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def settimeout(self, value): pass
        def sendall(self, data): self.sent.extend(data)
        def recv(self, count):
            n = min(count, 7, len(self.response))
            out = bytes(self.response[:n]); del self.response[:n]; return out

    def zip_fixture(entries):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as z:
            for k, v in entries:
                z.writestr(k, v)
        return stream.getvalue()

    class Tests(unittest.TestCase):
        def test_local_target(self):
            self.assertEqual(local_target('192.168.1.10', ''), ('192.168.1.10', 8000))
            self.assertEqual(local_target('10.0.0.5', '8123'), ('10.0.0.5', 8123))
            for host, port in [('8.8.8.8', '8000'), ('localhost', '8000'), ('127.0.0.1', '8000'), ('192.168.1.1', '0'), ('192.168.1.1', '65536')]:
                with self.assertRaises(Blocked): local_target(host, port)
        def test_local_target_tunnel(self):
            # opt-in for a tunnel ending on this computer: 127.x too, but never a host name or a public address
            self.assertEqual(local_target('127.0.0.1', '18000', tunnel=True), ('127.0.0.1', 18000))
            self.assertEqual(local_target('192.168.1.10', '', tunnel=True), ('192.168.1.10', 8000))
            for host in ('8.8.8.8', 'localhost', '169.254.1.1', '100.64.0.1'):
                with self.assertRaises(Blocked): local_target(host, '8000', tunnel=True)
        def test_signed_vector(self):
            # Fixed vector calculated independently from the recovered legacy formula.
            self.assertEqual(sign(b'example', b'123456', b'test'),
                             b'944BCA717C24A5A3D6FD7892ED54C2E5')
        def test_only_read_archives(self):
            for mode in MODES:
                b = request_archive(mode)
                validate_request_archive(mode, b)
                with zipfile.ZipFile(io.BytesIO(b)) as z:
                    self.assertEqual(z.namelist(), ['version.dat', MODES[mode][0]])
        def test_reject_arbitrary_archives(self):
            for entry in ['prg.dat', 'rem.dat', 'stamm.dat', 'firm.dat', 'reset.bef',
                          'delrem.bef', 'data.bef', '../getprg.bef', 'getdbg.bef', 'putemerg.dat']:
                b = zip_fixture([('version.dat', VERSION), (entry, b'')])
                with self.assertRaises(Blocked): validate_request_archive('prg', b)
            with self.assertRaises(Blocked): request_archive('put')
            with self.assertRaises(Blocked): validate_request_archive('rem', request_archive('prg'))
            b = zip_fixture([('version.dat', VERSION), ('getprg.bef', b'write')])
            with self.assertRaises(Blocked): validate_request_archive('prg', b)
            b = zip_fixture([('version.dat', b'999'), ('getprg.bef', b'')])
            with self.assertRaises(Blocked): validate_request_archive('prg', b)
        def test_no_query_injection(self):
            for name in ['a&cmd=upload', 'a\r\n', 'x?reset', 'a/b']:
                with self.assertRaises(Blocked): init_request(name)
            with self.assertRaises(Blocked): transfer_request('prg', b'example', b'123', b'1&x=2')
        def test_extract_confirms_before_sending(self):
            import tempfile
            asked, calls = [], []
            def connector():
                calls.append(1)
                raise AssertionError('no connection before the confirmation')
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(Blocked):            # refused confirmation: nothing sent, nothing written
                    extract('10.0.0.5', '', 'admin', b'example', lambda: False, lambda _: None, tmp, connector)
                with self.assertRaises(Blocked):            # bad input: refused before the confirmation is asked
                    extract('8.8.8.8', '', 'admin', b'example', lambda: asked.append(1) or True, lambda _: None,
                            tmp, connector)
                with self.assertRaises(Blocked):
                    extract('10.0.0.5', '', 'admin', b'', lambda: asked.append(1) or True, lambda _: None, tmp, connector)
                self.assertEqual((asked, calls, list(Path(tmp).iterdir())), ([], [], []))
        def test_extract_writes_download_and_report(self):
            import tempfile
            tan, data = b'123456', bytearray(128)
            struct.pack_into('<i', data, 25, len(data))
            output = zip_fixture([('version.dat', VERSION), ('prg.dat', bytes(data)), ('prot.dat', b'OK')])
            s1 = MockSocket(b'HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=ISO-8859-1\r\n\r\n<HS tan="123456"><HND>9999</HND><KEY>example</KEY><SNO>example</SNO></HS>')
            s2 = MockSocket(b'HTTP/1.0 200 OK\r\nContent-Type: Application/octet-stream\r\n\r\n' + output + sign(b'example', tan, output))
            sockets, lines = iter([s1, s2]), []
            with tempfile.TemporaryDirectory() as tmp:
                code = extract('10.0.0.5', '8000', 'admin', b'example', lambda: True, lines.append, tmp, lambda: next(sockets))
                folder = next(Path(tmp).iterdir())
                manifest = (folder / 'manifest.json').read_text('utf-8')
                self.assertEqual(code, 0)
                self.assertEqual((folder / 'prg' / 'prg.dat').read_bytes(), bytes(data))
                self.assertIn('"complete": true', manifest)
                self.assertNotIn('example', manifest)        # the password is never written
                self.assertTrue(any(l.startswith('Verified download: ') for l in lines))
        def test_complete_mock_transfer(self):
            for mode in MODES:
                tan = b'123456'
                data = bytearray(128)
                struct.pack_into('<i', data, 25, len(data))
                output = zip_fixture([('version.dat', VERSION), (MODES[mode][1], bytes(data)), ('prot.dat', b'OK')])
                signed = output + sign(b'example', tan, output)
                head, body = transfer_request(mode, b'example', tan, b'9999')
                s1 = MockSocket(b'HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=ISO-8859-1\r\n\r\n<HS tan="123456"><HND>9999</HND><KEY>example</KEY><SNO>example</SNO></HS>')
                s2 = MockSocket(b'x' + struct.pack('<I', len(body)) + b'y' + b'HTTP/1.0 200 OK\r\nContent-Type: Application/octet-stream\r\n\r\n' + signed)
                sockets = iter([s1, s2])
                files, report = fetch(mode, 'admin', b'example', progress=lambda _: None, connector=lambda: next(sockets))
                self.assertEqual(files[MODES[mode][1]], data)
                self.assertEqual(report['progress_acknowledgements'], 1)
                self.assertEqual(bytes(s1.sent), init_request('admin'))
                self.assertEqual(bytes(s2.sent), head + body)
                self.assertEqual(struct.unpack('<I', body[:4])[0], len(body))
                validate_request_archive(mode, body[4:-32])
        def test_bad_signature_and_unexpected_file(self):
            z = zip_fixture([('version.dat', VERSION), ('rem.dat', b'data')])
            with self.assertRaises(Blocked): parse_result('rem', z + b'0'*32, b'example', b'123')
            z = zip_fixture([('version.dat', VERSION), ('rem.dat', b'data'), ('../evil', b'x')])
            with self.assertRaises(Blocked): parse_result('rem', z + sign(b'example', b'123', z), b'example', b'123')
            z = zip_fixture([('version.dat', VERSION), ('prg.dat', b'bad')])
            with self.assertRaises(Blocked): parse_result('prg', z + sign(b'example', b'123', z), b'example', b'123')
        def test_bad_init_stops_before_transfer(self):
            s = MockSocket(b'HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n\r\n<html>Denied</html>')
            with patch(__name__ + '.connect_local', side_effect=AssertionError('network')):
                with self.assertRaises(Blocked): fetch('prg', 'admin', b'example', progress=lambda _: None, connector=lambda: s)
            self.assertEqual(bytes(s.sent), init_request('admin'))
        def test_dtd_refused_in_any_encoding(self):
            # Regression: the byte search for <!DOCTYPE missed a UTF-16 document.
            doc = ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE HS [<!ENTITY e "1">]>'
                   '<HS tan="123456"><HND>&e;</HND><KEY>k</KEY><SNO>s</SNO></HS>').encode('utf-16')
            with self.assertRaises(Blocked): parse_init(doc)
            ok = '<HS tan="123456"><HND>9999</HND><KEY>k</KEY><SNO>s</SNO></HS>'
            self.assertEqual(parse_init(ok.encode('utf-16')), (b'123456', b'9999'))
            self.assertEqual(parse_init(ok.encode('ascii')), (b'123456', b'9999'))
        def test_save_files_atomic_and_no_overwrite(self):
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                with self.assertRaises(Blocked): save_files(root, 'prg', {'../x': b'1'})
                self.assertEqual(list(root.iterdir()), [])          # refused before anything is written
                dest = save_files(root, 'prg', {'prg.dat': b'abc', 'version.dat': VERSION})
                self.assertEqual(sorted(p.name for p in dest.iterdir()), ['prg.dat', 'version.dat'])
                self.assertEqual((dest / 'prg.dat').read_bytes(), b'abc')
                with self.assertRaises(FileExistsError): write_new(dest / 'prg.dat', b'other')
                self.assertEqual((dest / 'prg.dat').read_bytes(), b'abc')
                self.assertEqual(sorted(p.name for p in dest.iterdir()), ['prg.dat', 'version.dat'])
        def test_bad_ack(self):
            r = WireReader(MockSocket(b'x' + struct.pack('<I', 999999) + b'y'), 10)
            with self.assertRaises(Blocked): r.header(b'application/octet-stream', ack_max=512)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    try:
        if len(sys.argv) == 2 and sys.argv[1] == '--self-test':
            sys.exit(selftest())
        require(len(sys.argv) == 1, 'Unknown argument; no network traffic.')
        sys.exit(interactive())
    except (Blocked, KeyboardInterrupt, EOFError) as e:
        print('Stopped: ' + (str(e) if isinstance(e, Blocked) else 'Cancelled.'))
        sys.exit(1)
