# Reverse Engineering Gira Projects

An independent, community-oriented project for recovering and understanding Gira HomeServer project data when the original engineering project is unavailable.

## Step 1: PRG.DAT extraction (in development)

The goal is a small, read-only tool for owners and authorized maintainers to retrieve the compiled project from their own Gira HomeServer over a trusted local network.

A previous private proof of concept successfully retrieved a PRG.DAT file through an authenticated connection. The standalone LAN implementation is not yet included or validated. This repository does not currently contain a working network extractor.

### Planned interactive inputs

- HomeServer IP address (local network)
- HomeServer Expert / transfer port (configured on the device)
- HomeServer username (authorized account)
- HomeServer password (hidden input; never written to disk by the tool)

The intended output is a local copy of `prg.dat`, with a byte count and SHA-256 checksum for integrity tracking. A checksum identifies the file; it does not by itself prove a valid or complete project.

### Design constraints

- Local execution only; no cloud dependency or telemetry.
- Use only a HomeServer you own or have explicit permission to maintain.
- Respect authentication and permissions; no credential guessing or bypass.
- No project upload, restart, configuration modification or KNX writes.
- No device credentials in command-line arguments, logs or source code.
- Do not overwrite an existing backup without explicit user consent.
- Use a trusted, isolated LAN; do not expose legacy transfer services to the internet.
- Never commit actual project exports, packet captures, passwords or installation-specific data. Compiled project data can contain sensitive information.

## Roadmap

- [ ] Publish a reviewed, standalone LAN extractor.
- [ ] Test direct LAN access on supported HomeServer firmware versions.
- [ ] Document supported devices, limitations and integrity checks.
- [ ] Investigate offline PRG.DAT structure using synthetic or sanitized fixtures.
- [ ] Explore offline reconstruction of editable engineering project files.

A compiled PRG.DAT is not necessarily a complete backup of the original editable Expert project. No reconstruction or upload to a production HomeServer is currently supported.

## Disclaimer

Independent research project, not affiliated with or endorsed by Gira. Use only on systems and project files you are authorized to access. Do not share real project data in public issues.
