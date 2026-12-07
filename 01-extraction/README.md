# Step 01 — PRG.DAT extraction

Independent research and recovery tools for Gira HomeServer installations whose original engineering project files are missing.

[Back to project overview](../README.md)

## PRG.DAT Extractor v0.1.0

**Experimental.** Retrieves compiled program data from an authorized Gira HomeServer using its existing Expert admin credentials. No ISE tunnel or cloud service is required for the local version.

### Quick start

1. Download this repository via [Code → Download ZIP](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/archive/refs/heads/main.zip).
2. Extract into a writable directory on a PC connected to your trusted HomeServer LAN.
3. Open the `01-extraction` directory. Install Python 3.8 or newer if it is not already available (standard library only).
4. On Windows, double-click `HS-Transfer-ReadOnly.bat`. On other platforms, run the commands below from this directory.

```sh
python3 hs_transfer_readonly.py --self-test
python3 hs_transfer_readonly.py
```

Only proceed if all offline tests pass. The Windows launcher checks this automatically.

The same read is also tab **1 · Extract** under *Advanced tools* of the [recovery window](../gui/README.md); in the guided recovery, **Read it from the HomeServer…** opens that tab and puts the download in the recovery folder. It uses the same checks and asks for the same `PRG` confirmation.

Enter your own connection details when prompted:

```text
HomeServer IP address: 192.168.1.100
HomeServer Expert port [8000]:
HomeServer Expert username: admin
HomeServer Expert password: [hidden input]
Type PRG to confirm the read request and possible interruption:
```

The IP address and username above are examples. Port 8000 is the default from the original pilot; use the actual Expert transfer port on your installation, not necessarily the visualization web port. Only RFC 1918 private IPv4 addresses are accepted. Hostnames and public IPs are not supported. Through a VPN that routes your home network (WireGuard, OpenVPN, a Tailscale subnet router), enter the HomeServer's own address. For a tunnel that ends on your own computer, such as an SSH port forward, the recovery window has an opt-in tick box (off by default) that also accepts `127.x`; the run's manifest then records `through_local_tunnel`. A tunnel is slower and can drop; the read is safe to repeat.

### Output

A new timestamped `HS-Recovery-*/` directory is created for each attempt. A successful response produces `prg/prg.dat`, `prg/version.dat`, optionally `prg/prot.dat`, and `manifest.json` with validation status, byte counts and SHA-256 checksums. Existing exports are not overwritten. The output remains local.

Each file is written to a hidden temporary file and only then given its final name, so an interrupted run never leaves a partially written `prg.dat`. `manifest.json` is written in every case and says whether the download completed (`"complete": true`).

| Exit status | Meaning |
| --- | --- |
| 0 | Verified download saved |
| 1 | Stopped: invalid input, a refused or unverifiable response, a connection error, self-test failure, or cancellation. Nothing is retried automatically. |

The accepted `prg.dat` is at most 96 MiB, the same limit as the [decoder](../02-decoding/). See the [tool reference](../docs/reference.md) for backup types and troubleshooting.

### Compatibility and verification

- Original authenticated proof of concept: Gira HomeServer 4.4, transfer protocol 145, through an authorized ISE connection.
- This LAN adaptation passes thirteen offline tests, including:
  - mock transfers and malformed response rejection;
  - read-only archive validation and address/port validation;
  - refusal of a DTD in any XML encoding;
  - atomic, never-overwriting output;
  - no connection and no folder when the input is invalid or the confirmation is refused.

  GitHub Actions runs them on Linux and Windows for Python 3.8–3.14 (see [compatibility](../docs/reference.md#compatibility)).
- Direct LAN transfer and Windows launcher execution against a device have not yet been live-tested. Other firmware versions are unverified.
- Existing authorized Expert admin account required; ASCII usernames and passwords of 1–64 ISO-8859-1 bytes.
- Some low-level diagnostic messages are still in Dutch.

### Safety and limitations

Use only on systems you own or have explicit permission to maintain. The legacy transport is not encrypted; use a trusted isolated LAN, never expose the service to the internet. Credentials are not stored or printed. Python cannot guarantee erasure of secrets from RAM.

The client constructs only allowlisted read requests, validates the response signature, ZIP members, version and program length, and stops on errors without retrying. It does not upload project content, modify configuration, send KNX writes, or request a restart. The underlying Gira bidirectional transfer endpoint is named 'upload' even for read requests. A server-side fault or memory shortage could still cause an interruption or restart. Choose a suitable maintenance window.

**A compiled PRG.DAT is not a complete editable Expert project backup.** Never publicly share project exports, credentials, manifests containing private information, or device-specific logs. Generated recovery folders are ignored by Git.

This tool never uploads. Uploading a project is the separate, experimental [step 05](../05-transfer/). Step 05 uses this client's login and read requests for its backup before an upload.

Independent project; not affiliated with or endorsed by Gira.
