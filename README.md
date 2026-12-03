# Reverse Engineering Gira Projects

Independent research and recovery tools for Gira HomeServer installations whose original engineering project files are missing.

## Step 1 — PRG.DAT Extractor v0.1.0

**Experimental.** Retrieves compiled program data from an authorized Gira HomeServer using its existing Expert admin credentials. No ISE tunnel or cloud service is required for the local version.

### Quick start

1. Download this repository via [Code → Download ZIP](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/archive/refs/heads/main.zip).
2. Extract into a writable directory on a PC connected to your trusted HomeServer LAN.
3. Install Python 3.8 or newer if it is not already available (standard library only).
4. On Windows, double-click `HS-Transfer-ReadOnly.bat`. On other platforms, run the commands below.

```sh
python3 hs_transfer_readonly.py --self-test
python3 hs_transfer_readonly.py
```

Only proceed if all nine offline tests pass. The Windows launcher checks this automatically.

Enter your own connection details when prompted:

```text
HomeServer IP address: 192.168.1.100
HomeServer Expert port [8000]:
HomeServer Expert username: admin
HomeServer Expert password: [hidden input]
Type PRG to confirm the read request and possible interruption:
```

The IP address and username above are examples. Port 8000 is the default from the original pilot; use the actual Expert transfer port on your installation, not necessarily the visualization web port. Only RFC 1918 private IPv4 addresses are accepted. Hostnames and public IPs are not supported.

### Output

A new timestamped `HS-Recovery-*/` directory is created for each attempt. A successful response produces `prg/prg.dat`, `prg/version.dat`, optionally `prg/prot.dat`, and `manifest.json` with validation status, byte counts and SHA-256 checksums. Existing exports are not overwritten. The output remains local.

### Compatibility and verification

- Original authenticated proof of concept: Gira HomeServer 4.4, transfer protocol 145, through an authorized ISE connection.
- This LAN adaptation passed nine offline tests under Linux/Python, including mock transfers, malformed response rejection, read-only archive validation and address/port validation.
- Direct LAN transfer and Windows launcher execution have not yet been live-tested. Other firmware versions are unverified.
- Existing authorized Expert admin account required; ASCII usernames and passwords of 1–64 ISO-8859-1 bytes.
- Some low-level diagnostic messages are still in Dutch.

### Safety and limitations

Use only on systems you own or have explicit permission to maintain. The legacy transport is not encrypted; use a trusted isolated LAN, never expose the service to the internet. Credentials are not stored or printed. Python cannot guarantee erasure of secrets from RAM.

The client constructs only allowlisted read requests, validates the response signature, ZIP members, version and program length, and stops on errors without retrying. It does not upload project content, modify configuration, send KNX writes, or request a restart. The underlying Gira bidirectional transfer endpoint is named 'upload' even for read requests. A server-side fault or memory shortage could still cause an interruption or restart. Choose a suitable maintenance window.

**A compiled PRG.DAT is not a complete editable Expert project backup.** Never publicly share project exports, credentials, manifests containing private information, or device-specific logs. Generated recovery folders are ignored by Git.

### Roadmap

- [x] Publish standalone experimental LAN extractor.
- [ ] Validate direct LAN transfer on real hardware.
- [ ] Expand firmware compatibility documentation.
- [ ] Investigate offline PRG.DAT structure using synthetic or sanitized fixtures.
- [ ] Explore offline reconstruction of editable HS3/HS4 engineering projects.

Independent project; not affiliated with or endorsed by Gira. No reconstruction or production project upload is supported at this stage.
