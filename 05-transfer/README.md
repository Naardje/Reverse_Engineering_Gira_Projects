# Step 05 — HST upload

Puts a project file (`.hst`) on a Gira HomeServer, the way Gira's HS Transfer program does. Expert is not needed.

[Back to project overview](../README.md)

## HST Upload v0.1.0

**Experimental. Not yet tested against a real HomeServer.** An upload replaces the project that runs on the device and restarts it. Use it only on a HomeServer you own or may maintain, in a maintenance window, with someone on site.

### What it does

1. **Offline check of the HST**, before anything is sent:
   - The file must be a project HST saved by Expert 4.4 (firmware 145): `info.dat` plus `hs.dat`.
   - The hashes `HS1`/`HS2` in `info.dat` must match `hs.dat`.
   - With `--expert`, the signature `CODE` is also checked against the local `experte.exe`. The signature salt is read at run time and never stored.
   - The project inside must hold `version.dat` (145), `stamm.dat` and `data.bef`, plus only the known files and `dat/` folders.
   - A file holding a restart, delete, firmware or read marker (`reset.bef`, `delrem.bef`, `firm.dat`, `get*.bef`, …) is refused.
   - HSTs of newer Expert versions (the flat layout seen with 4.13), tied HSTs and password-protected HSTs are refused.
2. **Backup.** The current program (`prg.dat`) and the remanent memory (`rem.dat`) are downloaded through the read protocol of [step 01](../01-extraction/). The download also confirms that the device speaks transfer version 145.
3. **Confirmation.** You type `UPLOAD`.
4. **Upload.** `hs.dat` is sent unchanged, as HS Transfer does. The device answers with a signed report (`prot.dat`). The upload counts as accepted only when that report says `WRITE OK` and names no error. The HomeServer then restarts.

There is one attempt and no automatic retry. Credentials are not stored or printed.

### Quick start

```sh
python3 hs_transfer_upload.py --self-test
python3 hs_transfer_upload.py --check project.hst [--expert "C:\Program Files\Gira\HS+FS Experte 4.4"]
python3 hs_transfer_upload.py [--expert …] project.hst
```

On Windows, drop the `.hst` file on `HS-Transfer-Upload.bat`, or start the launcher and type the path. The launcher runs the offline tests first and sends nothing if they fail. The same upload is also tab **5 · Upload** under *Advanced tools* of the [recovery window](../gui/README.md). It makes the backup first and asks for `UPLOAD` only after that. It is deliberately not part of the guided recovery, and the tab marks an HST that did not pass the guided recovery's audit.

`--check` sends nothing: it only checks the file. Without `--check`, the tool asks for:
- the HomeServer's IP address (RFC 1918 private IPv4 only; `127.x` only with the window's opt-in tunnel tick box, recorded as `through_local_tunnel`) and its Expert port (default 8000). Do an upload on site rather than through a tunnel: if the connection drops halfway, someone has to be at the device;
- an Expert user with administrator rights and that user's password.

### Output

Each run creates a new `HS-Upload-<time>/` folder next to the tool (ignored by Git). It holds:
- `prg/` and `rem/`, the backup;
- `prot.dat`, the device's report;
- `manifest.json`, with the HST check, hashes, the steps done and the result.

Nothing is overwritten.

| Exit status | Meaning |
| --- | --- |
| 0 | Upload accepted (`WRITE OK`); the device restarts. `--check`: the file passed. |
| 1 | Stopped or not confirmed: invalid file, cancelled, refused login, a connection error, or a report without `WRITE OK`. See the message and `manifest.json`. |

### How the protocol was determined

From the Gira 4.4 firmware that ships with Expert, analysed offline. No vendor code is in this repository.
- `hs_rpc.doUpload` receives a frame: a 4-byte length, a ZIP and a 32-character signature. While receiving, it sends progress marks (`x` + count + `y`).
- It checks the signature. The legacy construction is the same as the read requests of step 01.
- It passes the ZIP to `hs_load.CLoad.Main`. Main stores `stamm.dat`, `putemerg.dat` and the `dat/` files, writes `prot.dat` and restarts the device.
- An HST's `hs.dat` is exactly such a ZIP. HS Transfer holds no restart or delete markers, so it sends `hs.dat` unchanged. Restoring remanent memory and uploading firmware are not offered here.

The offline tests use a simulated HomeServer that follows this behaviour:
- login;
- read requests (for the backup);
- the upload with acknowledgement, signature and report;
- refusals (`CHECK ERR`, project too large, wrong password);
- a forged reply.

One test runs the whole exchange over real sockets.

### Limitations

- Only transfer version 145 (Expert 4.4 firmware). HSTs of newer versions use another layout, and their protocol has not been examined.
- Not live-tested. The first real upload should be done deliberately, with the backup at hand and access to the device's serial port, Gira's documented way back.
- The firmware stores nothing until the whole frame has arrived and its signature is correct. What happens when power or the device fails while it writes has not been examined. If the device does not come back, restore it the way Gira documents (serial connection, Expert).
- The `rem/` backup is a record of the retentive memory, made with the read protocol. Whether it can be restored has not been examined, and this tool cannot restore it. Take HS Transfer's "Save retentive memory" backup as well if you may need to restore retentive values.
- The transport is unencrypted. Use a trusted LAN only, and never expose the Expert port to the internet.

Independent project; not affiliated with or endorsed by Gira.
