"""Gira HomeServer project upload (HST) for authorized Gira 4.4 systems - experimental.

Does what Gira's HS Transfer program does for a project saved by Expert with "Save in file" (.hst):
the project inside the HST (hs.dat) goes to the HomeServer over its admin transfer interface.
Expert is not needed.

Protocol evidence (Gira 4.4 firmware, transfer version 145, analysed offline):
  hs_rpc.doUpload receives  4-byte little-endian frame length | ZIP | 32 hex signature,
  acknowledges progress with "x" + uint32 + "y", checks the signature (the same legacy
  construction as the read requests of step 01) and hands the ZIP to hs_load.CLoad.Main.
  Main stores stamm.dat, putemerg.dat and the dat/ files, answers with a signed ZIP holding
  prot.dat ("WRITE OK", "CHECK ERR", "Projekt zu gross", "Falsche Expertenversion", ...)
  and restarts the device. An HST's hs.dat is exactly such a ZIP (version.dat, stamm.dat,
  putemerg.dat, data.bef, dat/...); HS Transfer sends it unchanged.

Safety: private IPv4 LAN only; the HST is checked offline first (structure, firmware version,
info.dat hashes, no restart/delete/firmware/read markers); the current program and the remanent
memory are downloaded as a backup before anything is sent (read protocol of step 01); the user
types a confirmation; no retry. Credentials are not stored or printed.
"""
import datetime as dt
import getpass
import hashlib
import hmac
import importlib.util
import io
import json
import re
import socket
import struct
import sys
import time
import warnings
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
TOOL = 'Gira HomeServer HST Upload v0.1.0'


def _load_read_client():
    """The tested read client of step 01: login, signature, wire reader, backup download."""
    path = HERE.parent / '01-extraction' / 'hs_transfer_readonly.py'
    spec = importlib.util.spec_from_file_location('hs_transfer_readonly', str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rc = _load_read_client()
Blocked = rc.Blocked
require = rc.require
sign = rc.sign

FIRMWARE = '145'
VERSION = rc.VERSION                        # b'145\r\n', the content of version.dat
MAX_HST = 200 * 1024 * 1024
MAX_FRAME = 200000000                       # hs_rpc.doUpload accepts frames below this length
MAX_MEMBERS = 20000
MAX_REPLY = 1024 * 1024
INFO_KEYS = ('FW', 'DEV', 'ID', 'VERID', 'CREATED', 'SAVED', 'VER1', 'VER2', 'IP', 'PORT', 'TT', 'FM',
             'HS1', 'HS2', 'CODE')
REQUIRED_MEMBERS = ('version.dat', 'stamm.dat', 'data.bef')
TOP_MEMBERS = ('version.dat', 'stamm.dat', 'putemerg.dat', 'data.bef')
DAT_DIRS = ('dat/ico/', 'dat/bg/', 'dat/cl/', 'dat/isdn/')
# Markers hs_load.Main acts on that an HST from Expert never holds: restart, delete remanent memory,
# firmware, remanent upload, read requests. A file holding one is refused.
REFUSED_MEMBERS = ('reset.bef', 'delrem.bef', 'firm.dat', 'rem.dat', 'prg.dat', 'getrem.bef', 'getprg.bef',
                   'getdbg.bef')
PROT_ERRORS = (b'ERR', b'Falsche Expertenversion', b'zu gross', b'zu klein', b'Error')
SALT = re.compile(rb'EXP_V24:[\x20-\x7e]+')


# --------------------------------------------------------------------------- offline check

def find_salt(expert):
    """The salt of info.dat's CODE line, read from a local experte.exe (never stored)."""
    path = Path(expert)
    if path.is_dir():
        path = path / 'experte.exe'
    m = SALT.search(path.read_bytes())
    require(m is not None, 'experte.exe holds no HST signature salt; CODE not checked.')
    return m.group(0)


def check_hst(raw, salt=None):
    """Offline check of an Expert HST. Returns (hs_dat bytes, report dict); raises Blocked."""
    require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_HST, 'HST missing or larger than 200 MiB.')
    require(raw[:4] == b'PK\x03\x04', 'Not an HST (no ZIP archive).')
    try:
        outer = zipfile.ZipFile(io.BytesIO(raw))
        names = outer.namelist()
        if 'project/version.dat' in names or any(n.endswith('.hash') for n in names):
            raise Blocked('This HST has the flat layout of a newer Expert (seen with 4.13); '
                          'only firmware 145 (Expert 4.4) uploads are supported.')
        require(sorted(names) == ['hs.dat', 'info.dat'],
                'Not a project HST: expected exactly info.dat and hs.dat (function-template or other archive?).')
        info_raw = outer.read('info.dat')
        hs_dat = outer.read('hs.dat')
    except zipfile.BadZipFile:
        raise Blocked('HST archive is damaged.') from None
    require(len(info_raw) <= 4096, 'info.dat too large.')
    text = info_raw.decode('latin-1')
    info = {}
    for line in text.split('\r\n'):
        if not line:
            continue
        key, sep, value = line.partition('=')
        require(sep and key in INFO_KEYS and key not in info,
                'info.dat holds an unknown or repeated entry (%s); a tied or password-protected '
                'HST is not supported.' % key[:20])
        info[key] = value
    require(info.get('FW') == FIRMWARE, 'HST was made for firmware %s; only %s is supported.'
            % (info.get('FW', '?')[:10], FIRMWARE))
    require(info.get('DEV') in ('HS', 'FS'), 'Unknown device type in info.dat.')
    md5 = hashlib.md5(hs_dat).hexdigest().upper()
    require(info.get('HS1', '').upper() == md5, 'info.dat hash HS1 does not match hs.dat: file changed or damaged.')
    require(info.get('HS2', '').upper() == md5, 'info.dat hash HS2 differs from hs.dat (tied or protected HST?).')
    code = 'absent'
    if 'CODE' in info:
        code = 'not checked (no experte.exe given)'
        if salt is not None:
            pre = text.partition('CODE=')[0]
            ok = hashlib.md5(salt + pre.encode('latin-1')).hexdigest().upper() == info['CODE'].strip().upper()
            require(ok, 'info.dat signature CODE is wrong: the HST was changed after Expert saved it.')
            code = 'valid'
    members = check_project_zip(hs_dat)
    report = {'hst_sha256': hashlib.sha256(raw).hexdigest(), 'hs_dat_bytes': len(hs_dat),
              'firmware': info['FW'], 'device': info['DEV'], 'expert': info.get('VER2', ''),
              'saved': info.get('SAVED', ''), 'transfer_type': info.get('TT', ''), 'code': code,
              'members': members}
    return hs_dat, report


def check_project_zip(hs_dat):
    """Check the project ZIP that is sent; returns member counts by kind."""
    require(len(hs_dat) + 36 < MAX_FRAME, 'Project too large for one transfer.')
    try:
        z = zipfile.ZipFile(io.BytesIO(hs_dat))
        infos = z.infolist()
        require(0 < len(infos) <= MAX_MEMBERS, 'Project ZIP is empty or has too many members.')
        names = [i.filename for i in infos]
        require(len(set(names)) == len(names), 'Project ZIP has duplicate members.')
        counts = {'top': 0, 'dat': 0}
        for i in infos:
            n = i.filename
            p = PurePosixPath(n)
            require(n and '\\' not in n and not p.is_absolute() and '..' not in p.parts and not i.is_dir(),
                    'Project ZIP has an unsafe member name.')
            require(not (i.flag_bits & 1) and i.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    'Project ZIP has an encrypted or unsupported member.')
            require(n.lower() not in REFUSED_MEMBERS,
                    'Project ZIP holds %s (restart, delete, firmware or read marker); refused.' % n)
            if n in TOP_MEMBERS:
                counts['top'] += 1
            elif n.startswith(DAT_DIRS):
                counts['dat'] += 1
            else:
                raise Blocked('Project ZIP holds an unexpected member: %s' % n[:60])
        for n in REQUIRED_MEMBERS:
            require(n in names, 'Project ZIP lacks %s.' % n)
        require(z.read('version.dat') == VERSION, 'version.dat is not firmware %s.' % FIRMWARE)
        require(z.read('data.bef').strip() == b'', 'data.bef has unexpected content.')
        stamm = z.read('stamm.dat')
        require(len(stamm) > 0 and b'\r\n' in stamm, 'stamm.dat is empty or not a record file.')
        require(z.testzip() is None, 'Project ZIP failed its CRC check.')
    except zipfile.BadZipFile:
        raise Blocked('hs.dat is not a valid ZIP.') from None
    return counts


# --------------------------------------------------------------------------- transfer

def upload_request(password, tan, handle, hs_dat):
    """Request line and frame of an upload: the frame carries hs.dat unchanged."""
    require(isinstance(handle, bytes) and re.fullmatch(rb'[0-9]{1,10}', handle), 'Invalid admin handle.')
    query = b'cmd=upload&hnd=' + handle
    prefix = struct.pack('<I', len(hs_dat) + 36)
    body = prefix + hs_dat + sign(password, tan, prefix + hs_dat)
    require(len(body) == struct.unpack('<I', body[:4])[0] < MAX_FRAME, 'Internal length check failed.')
    return b'get /hsadmin?' + query + b'&code=' + sign(password, tan, query) + b' HTTP/1.0\r\n\r\n', body


class SlowWireReader(rc.WireReader):
    """The device writes the project to flash before it answers: allow long silences."""
    def more(self):
        if self.eof:
            return False
        remaining = self.deadline - time.monotonic()
        require(remaining > 0, 'No answer within the time limit; not repeated.')
        self.sock.settimeout(min(remaining, 300))
        part = self.sock.recv(65536)
        if not part:
            self.eof = True
            return False
        self.buffer.extend(part)
        return True


def parse_reply(signed, password, tan):
    """Signed reply ZIP of an upload -> (prot.dat bytes, accepted)."""
    require(32 < len(signed) <= MAX_REPLY + 32, 'No valid signed reply.')
    payload, signature = signed[:-32], signed[-32:]
    require(re.fullmatch(rb'[0-9A-F]{32}', signature) and hmac.compare_digest(sign(password, tan, payload), signature),
            'Reply signature invalid; the result is unknown.')
    require(payload.startswith(b'PK\x03\x04'), 'Signed reply is not a ZIP.')
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        infos = z.infolist()
        require(len(infos) <= 2 and {i.filename for i in infos} <= {'prot.dat', 'version.dat'}
                and all(i.file_size <= MAX_REPLY for i in infos), 'Unexpected reply content.')
        require('prot.dat' in z.namelist(), 'Reply holds no prot.dat; the result is unknown.')
        prot = z.read('prot.dat')
    accepted = b'WRITE OK' in prot and not any(e in prot for e in PROT_ERRORS)
    return prot, accepted


def upload(username, password, hs_dat, progress=print, connector=None):
    """Log in, send hs.dat, return (prot.dat, accepted, details). One attempt, no retry."""
    require(connector is not None, 'Explicit connection required.')
    check_project_zip(hs_dat)
    with connector() as sock:
        sock.settimeout(15)
        sock.sendall(rc.init_request(username))
        wire = rc.WireReader(sock, 30)
        header, _ = wire.header(b'text/html')
        tan, handle = rc.parse_init(wire.body(header, 32768))
    head, body = upload_request(password, tan, handle, hs_dat)
    require(body[4:-32] == hs_dat and hmac.compare_digest(sign(password, tan, body[:-32]), body[-32:]),
            'Internal signature check failed.')
    progress('Sending the project (%d bytes); do not interrupt the connection.' % len(hs_dat))
    with connector() as sock:
        sock.settimeout(60)
        sock.sendall(head + body)
        progress('Project sent; waiting while the HomeServer stores it ...')
        wire = SlowWireReader(sock, 1200)
        header, acks = wire.header(b'application/octet-stream', ack_max=len(body))
        signed = wire.body(header, MAX_REPLY + 32)
    prot, accepted = parse_reply(signed, password, tan)
    return prot, accepted, {'progress_acknowledgements': acks, 'sent_bytes': len(body),
                            'hs_dat_sha256': hashlib.sha256(hs_dat).hexdigest()}


def backup(folder, username, password, progress, connector):
    """Download the current program and the remanent memory before the upload (step 01 protocol)."""
    saved = {}
    for mode in ('prg', 'rem'):
        files, details = rc.fetch(mode, username, password, progress=progress, connector=connector)
        dest = rc.save_files(folder, mode, files)
        saved[mode] = {'folder': dest.name, **details}
    return saved


# --------------------------------------------------------------------------- interactive

def interactive(path, salt=None):
    print(TOOL + ' (experimental)')
    print('Firmware transfer version 145 (Expert 4.4). Replaces the project on the HomeServer and restarts it.')
    print('Use only on your own or explicitly authorized HomeServer on a trusted LAN.')
    checked = check_hst(Path(path).read_bytes(), salt)
    describe(checked[1], print)
    host_text, port_text = input('HomeServer IP address: ').strip(), input('HomeServer Expert port [8000]: ').strip()
    host, _ = rc.local_target(host_text, port_text)
    user = input('HomeServer Expert username: ').strip()
    rc.init_request(user)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            password = getpass.getpass('HomeServer Expert password: ').encode('latin-1')
    except (UnicodeError, getpass.GetPassWarning):
        raise Blocked('Secure password input unavailable or unsupported encoding.') from None
    try:
        return upload_flow(path, host_text, port_text, user, password,
                           lambda: input('Type UPLOAD to replace the project on %s and restart it: ' % host) == 'UPLOAD',
                           salt=salt, checked=checked)
    finally:
        del password


def describe(report, progress):
    progress('HST checked: %s, Expert %s, saved %s, signature %s, %d dat files.'
             % (report['device'], report['expert'] or '?', report['saved'] or '?', report['code'],
                report['members']['dat']))
    progress('SHA-256: ' + report['hst_sha256'])


def upload_flow(path, host_text, port_text, user, password, confirm_upload, progress=None, salt=None, base=None,
                connector=None, checked=None, tunnel=False):
    """Check the HST, back up the current program and remanent memory into a new HS-Upload-<time> folder in base
    (default: this folder), then ask confirm_upload() and only if it returns True upload the HST. Used by the
    console (interactive) and by the recovery window, which passes the password from a masked field."""
    progress = progress or (lambda s: print(s, flush=True))
    if checked is None:
        checked = check_hst(Path(path).read_bytes(), salt)
        describe(checked[1], progress)
    hs_dat, report = checked
    host, port = rc.local_target(host_text.strip(), port_text.strip(), tunnel)   # tunnel: 127.x too (opt-in)
    user = user.strip()
    rc.init_request(user)
    require(isinstance(password, bytes) and 1 <= len(password) <= 64, 'Password must be 1-64 ISO-8859-1 bytes.')
    folder = Path(base or HERE) / ('HS-Upload-' + dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    folder.mkdir(exist_ok=False)
    manifest = {'tool': TOOL, 'firmware_transfer_version': 145, 'hst': report,
                'started_utc': dt.datetime.now(dt.timezone.utc).isoformat(), 'backup': None,
                'upload': None, 'complete': False, 'through_local_tunnel': bool(tunnel)}
    connect = connector or (lambda: socket.create_connection((host, port), timeout=8))
    code = 1
    try:
        progress('Step 1/2: backup of the current program and remanent memory (read only).')
        manifest['backup'] = backup(folder, user, password, progress, connect)
        progress('Backup saved in ' + str(folder))
        require(confirm_upload(), 'Cancelled after the backup; nothing uploaded.')
        progress('Step 2/2: upload.')
        prot, accepted, details = upload(user, password, hs_dat, progress, connect)
        rc.write_new(folder / 'prot.dat', prot)
        manifest['upload'] = {'status': 'accepted' if accepted else 'refused_or_unclear', **details}
        manifest['complete'] = accepted
        progress('HomeServer report (prot.dat):')
        progress(prot.decode('latin-1', 'replace').strip()[:4000])
        if accepted:
            progress('Upload accepted. The HomeServer restarts now; wait until it answers again.')
            code = 0
        else:
            progress('The HomeServer did not confirm "WRITE OK". Check prot.dat; the backup is in ' + str(folder))
    except Blocked as e:
        manifest['error'] = str(e)
        progress('Stopped: ' + str(e))
    except (OSError, EOFError, zipfile.BadZipFile, RuntimeError, ValueError, struct.error) as e:
        manifest['error'] = type(e).__name__
        progress('Stopped: %s. No automatic retry.' % type(e).__name__)
    finally:
        manifest['finished_utc'] = dt.datetime.now(dt.timezone.utc).isoformat()
        rc.write_new(folder / 'manifest.json', json.dumps(manifest, indent=2).encode('utf-8'))
        progress('Local report: ' + str(folder / 'manifest.json'))
    return code


# --------------------------------------------------------------------------- self-test

def selftest():
    """Offline only: a simulated HomeServer that follows the firmware's doUpload and Main."""
    import tempfile
    import threading
    import unittest

    PW, TAN, HND = b'example', b'123456', b'9999'

    def zipped(entries, method=zipfile.ZIP_DEFLATED):
        s = io.BytesIO()
        with zipfile.ZipFile(s, 'w', compression=method) as z:
            for k, v in entries:
                z.writestr(k, v)
        return s.getvalue()

    def project(extra=(), version=VERSION):
        return zipped([('version.dat', version), ('stamm.dat', b'1005|"x"\r\n4000|1|2|1|""\r\n'),
                       ('putemerg.dat', b'1005|"x"\r\n'), ('data.bef', b'\r\n'),
                       ('dat/ico/D1/a.gif', b'GIF89a')] + list(extra))

    def hst(hs_dat, salt=None, extra=b'', hs2=None, fw='145'):
        md5 = hashlib.md5(hs_dat).hexdigest().upper()
        text = ('FW=%s\r\nDEV=HS\r\nID=%s\r\nVERID=1\r\nCREATED=01.01.26\r\nSAVED=01.01.26 00:00\r\nVER1=4.4\r\n'
                'VER2=4.4.0.150929\r\nIP=192.0.2.1\r\nPORT=8000\r\nTT=ALL\r\nFM=0\r\nHS1=%s\r\nHS2=%s\r\n'
                % (fw, '0' * 32, md5, hs2 or md5)).encode('latin-1') + extra
        if salt:
            text += b'CODE=' + hashlib.md5(salt + text).hexdigest().upper().encode() + b'\r\n'
        return zipped([('info.dat', text), ('hs.dat', hs_dat)])

    class HomeServer:
        """Answers like hs_rpc: init, read requests (getprg/getrem) and doUpload with hs_load.Main."""
        def __init__(self, prot=b'Projektgroesse: 1\r\nWRITE OK 1 \r\nproject save complete : 1\r\n'):
            self.prot = prot
            self.received = []

        def answer(self, req):
            head, _, rest = req.partition(b'\r\n\r\n')
            line = head.split(b' ')[1]
            if line.startswith(b'/hsadmin?cmd=init'):
                return (b'HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n\r\n<HS tan="%s"><HND>%s</HND><KEY>k</KEY>'
                        b'<SNO>s</SNO></HS>' % (TAN, HND)), True
            query, _, code = line[len(b'/hsadmin?'):].partition(b'&code=')
            if code != sign(PW, TAN, query) or len(rest) < 4:
                return b'HTTP/1.0 403 Forbidden\r\n\r\n', True
            total = struct.unpack('<I', rest[:4])[0]
            if len(rest) < total:
                return None, False                     # wait for more data
            data, sig = rest[4:total - 32], rest[total - 32:total]
            if sig != sign(PW, TAN, rest[:total - 32]):
                return b'HTTP/1.0 403 Forbidden\r\n\r\n', True
            z = zipfile.ZipFile(io.BytesIO(data))
            names = z.namelist()
            out = [('version.dat', VERSION)]
            if 'getprg.bef' in names:
                prg = bytearray(64)
                struct.pack_into('<i', prg, 25, len(prg))
                out.append(('prg.dat', bytes(prg)))
            elif 'getrem.bef' in names:
                out.append(('rem.dat', b'remanent'))
            else:
                self.received.append(data)
                prot = self.prot if z.read('version.dat') == VERSION else b'Falsche Expertenversion\r\n'
                out = [('prot.dat', prot)]
            reply = zipped(out)
            ack = b'x' + struct.pack('<I', total) + b'y'
            return ack + b'HTTP/1.0 200 OK\r\nContent-Type: application/octet-stream\r\n\r\n' + reply + \
                sign(PW, TAN, reply), True

        def connection(self):
            server = self

            class Conn:
                def __init__(self):
                    self.inbox, self.outbox = bytearray(), bytearray()
                def __enter__(self): return self
                def __exit__(self, *a): return False
                def settimeout(self, v): pass
                def sendall(self, data):
                    self.inbox.extend(data)
                    if b'\r\n\r\n' in self.inbox:
                        reply, done = server.answer(bytes(self.inbox))
                        if done:
                            self.outbox.extend(reply)
                def recv(self, n):
                    k = min(n, 9, len(self.outbox))
                    out = bytes(self.outbox[:k]); del self.outbox[:k]; return out
            return Conn()

    class Tests(unittest.TestCase):
        def test_valid_hst_checked(self):
            hs = project()
            got, rep = check_hst(hst(hs))
            self.assertEqual(got, hs)
            self.assertEqual((rep['firmware'], rep['code'], rep['members']), ('145', 'absent', {'top': 4, 'dat': 1}))

        def test_code_checked_with_salt(self):
            salt = b'EXP_V24:synthetic'
            self.assertEqual(check_hst(hst(project(), salt=salt), salt)[1]['code'], 'valid')
            self.assertEqual(check_hst(hst(project(), salt=salt))[1]['code'], 'not checked (no experte.exe given)')
            with self.assertRaises(Blocked):
                check_hst(hst(project(), salt=salt), b'EXP_V24:other')

        def test_changed_or_foreign_files_refused(self):
            hs = project()
            good = hst(hs)
            outer = zipfile.ZipFile(io.BytesIO(good))
            changed = zipped([('info.dat', outer.read('info.dat')), ('hs.dat', project([('dat/bg/D1/b.png', b'x')]))])
            cases = [b'not a zip', changed, hst(hs, hs2='0' * 32), hst(hs, extra=b'SNO=123\r\n'),
                     zipped([('project/version.dat', b'207'), ('project/stamm.dat', b'x')]),
                     zipped([('info.dat', b'FW=145'), ('hs.dat', hs), ('x', b'')])]
            for raw in cases:
                with self.assertRaises(Blocked):
                    check_hst(raw)
            with self.assertRaises(Blocked):
                check_hst(hst(hs, fw='207'))

        def test_dangerous_members_refused(self):
            for extra in [('reset.bef', b''), ('delrem.bef', b''), ('firm.dat', b'x'), ('getprg.bef', b''),
                          ('../stamm.dat', b'x'), ('/etc/x', b'x'), ('dat/../../x', b'x'), ('other.txt', b'x')]:
                with self.assertRaises(Blocked):
                    check_project_zip(project([extra]))
            with self.assertRaises(Blocked):
                check_project_zip(project(version=b'207\r\n'))
            with self.assertRaises(Blocked):
                check_project_zip(zipped([('version.dat', VERSION), ('data.bef', b'')]))

        def test_upload_against_simulated_homeserver(self):
            hs = project()
            server = HomeServer()
            prot, accepted, det = upload('admin', PW, hs, progress=lambda _: None, connector=server.connection)
            self.assertTrue(accepted)
            self.assertEqual(server.received, [hs])           # hs.dat arrives unchanged
            self.assertEqual(det['progress_acknowledgements'], 1)
            self.assertIn(b'WRITE OK', prot)

        def test_upload_flow_backup_before_confirmation(self):
            hs = project()
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / 'p.hst').write_bytes(hst(hs))
                server, asked = HomeServer(), []
                def refuse():
                    asked.append(sorted(p.name for p in next(Path(tmp, 'out').iterdir()).iterdir()))
                    return False
                Path(tmp, 'out').mkdir()
                code = upload_flow(Path(tmp) / 'p.hst', '10.0.0.5', '', 'admin', PW, refuse, lambda _: None,
                                   base=Path(tmp, 'out'), connector=server.connection)
                self.assertEqual((code, server.received), (1, []))    # refused: nothing uploaded
                self.assertEqual(asked, [['prg', 'rem']])             # asked only once the backup was saved
                server = HomeServer()
                code = upload_flow(Path(tmp) / 'p.hst', '10.0.0.5', '8000', 'admin', PW, lambda: True,
                                   lambda _: None, base=Path(tmp, 'out'), connector=server.connection)
                self.assertEqual((code, server.received), (0, [hs]))
                for m in Path(tmp, 'out').glob('*/manifest.json'):
                    self.assertNotIn(PW.decode('latin-1'), m.read_text('utf-8'))
                with self.assertRaises(Blocked):                      # bad input: refused before any connection
                    upload_flow(Path(tmp) / 'p.hst', '8.8.8.8', '', 'admin', PW, lambda: True, lambda _: None,
                                base=Path(tmp, 'out'), connector=lambda: self.fail('connected'))

        def test_refusals_reported(self):
            for prot in (b'CHECK ERR stamm\r\n', b'Projekt zu gross: 1/2\r\n', b'nothing\r\n'):
                _, accepted, _ = upload('admin', PW, project(), progress=lambda _: None,
                                        connector=HomeServer(prot).connection)
                self.assertFalse(accepted)

        def test_wrong_password_stops(self):
            server = HomeServer()
            with self.assertRaises(Blocked):
                upload('admin', b'wrong', project(), progress=lambda _: None, connector=server.connection)
            self.assertEqual(server.received, [])

        def test_forged_reply_refused(self):
            reply = zipped([('prot.dat', b'WRITE OK')])
            with self.assertRaises(Blocked):
                parse_reply(reply + b'0' * 32, PW, TAN)
            evil = zipped([('prot.dat', b'WRITE OK'), ('../x', b'')])
            with self.assertRaises(Blocked):
                parse_reply(evil + sign(PW, TAN, evil), PW, TAN)

        def test_backup_then_upload(self):
            server = HomeServer()
            with tempfile.TemporaryDirectory() as tmp:
                saved = backup(Path(tmp), 'admin', PW, lambda _: None, server.connection)
                self.assertEqual(sorted(saved), ['prg', 'rem'])
                self.assertTrue((Path(tmp) / 'prg' / 'prg.dat').is_file())
                self.assertEqual((Path(tmp) / 'rem' / 'rem.dat').read_bytes(), b'remanent')
            self.assertEqual(server.received, [])            # the backup sends no project

        def test_real_socket_pair(self):
            # the same conversation over real sockets, in small chunks, with a thread as the device
            hs = project([('dat/bg/D1/big.jpg', bytes(range(256)) * 400)])
            server = HomeServer()

            def device(sock):
                buf = bytearray()
                with sock:
                    while True:
                        part = sock.recv(4096)
                        if not part:
                            return
                        buf.extend(part)
                        if b'\r\n\r\n' in buf:
                            reply, done = server.answer(bytes(buf))
                            if done:
                                sock.sendall(reply)
                                return

            def connect():
                a, b = socket.socketpair()
                threading.Thread(target=device, args=(b,), daemon=True).start()
                return a

            prot, accepted, _ = upload('admin', PW, hs, progress=lambda _: None, connector=connect)
            self.assertTrue(accepted)
            self.assertEqual(server.received, [hs])

        def test_salt_read_from_file(self):
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / 'experte.exe'
                p.write_bytes(b'MZ..EXP_V24:abc\x00..')
                self.assertEqual(find_salt(tmp), b'EXP_V24:abc')
                p.write_bytes(b'MZ')
                with self.assertRaises(Blocked):
                    find_salt(p)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def main(argv):
    if argv == ['--self-test']:
        return selftest()
    salt = None
    if '--expert' in argv:
        i = argv.index('--expert')
        require(i + 1 < len(argv), '--expert needs a path.')
        salt = find_salt(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    if len(argv) == 2 and argv[0] == '--check':
        _, report = check_hst(Path(argv[1]).read_bytes(), salt)
        print(json.dumps(report, indent=2))
        print('HST check passed. Nothing was sent.')
        return 0
    if len(argv) == 1 and not argv[0].startswith('-'):
        return interactive(argv[0], salt)
    if not argv:
        path = input('HST file to upload: ').strip().strip('"')
        require(path, 'No file given; nothing sent.')
        return interactive(path, salt)
    raise Blocked('Usage: hs_transfer_upload.py [--expert experte.exe] [--check] FILE.hst | --self-test')


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (Blocked, KeyboardInterrupt, EOFError, FileNotFoundError, IsADirectoryError) as e:
        print('Stopped: ' + (str(e) if isinstance(e, Blocked) else
                             'Cancelled.' if isinstance(e, (KeyboardInterrupt, EOFError)) else 'File not found.'))
        sys.exit(1)
