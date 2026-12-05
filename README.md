# Reverse Engineering Gira Projects

Independent, open-source research and recovery tools for authorized owners and maintainers of Gira HomeServer installations whose original engineering projects are missing.
I went crazy because my installer fled to the Bahamas and didn't provide the original HS3 file.

## Recovery roadmap

```text
HomeServer
    |
    v
01  Extract compiled PRG.DAT
    |
    v
02  Decode project data
    |
    v
03  Reconstruct editable HS3 / HS4
    |
    v
04  Validate in Gira Expert (offline)
```

| Step | Component | Status |
| --- | --- | --- |
| 01 | [PRG.DAT extraction](01-extraction/) | Available — experimental v0.1.0 (with the v0.3.0 maintenance fixes); LAN hardware test pending |
| 02 | [Project data decoding](02-decoding/) | Available — experimental v0.3.0 decoder (PRG.DAT → JSON); v0.1.0 verified on one 4.4 installation, later versions on synthetic fixtures |
| 03 | [Editable project reconstruction](03-reconstruction/) | Available — experimental v0.3.0 generator (decoded PRG.DAT or HST → Expert 4.4 project with QuadConfig; object, worksheet and block names from the QuadClient semantic model); verified on one 4.4 installation (private result) and the vendor sample project; refuses unverified versions and damaged inputs by default |
| 04 | [Offline Expert validation](04-validation/) | Available — experimental v0.3.0 HST audit (HST vs PRG.DAT or HST); v0.1.0 verified on one 4.4 installation, later versions on synthetic fixtures |

### Result so far

One Gira HomeServer 4.4 installation without its original project was recovered end to end (2026-12-04):
- its PRG.DAT was decoded;
- an editable project was reconstructed with private tooling and compiled by Expert;
- the export was audited against the program download;
- its owner transferred it to the original device after a retentive-memory backup.

The device's debug page showed identical record counts (except deliberately omitted types), identical logic-module checksums and no errors, and the first functional tests passed ([details](04-validation/AUDIT.md#confirmation-on-the-device)).

This shows that the method works for that installation. That private result has since been turned into the public, experimental step 03 generator. It has been verified on that installation and on the vendor sample project, but not yet on other installations; always audit its output with step 04.

## Research notebook

- [Chronological research log](docs/research-log.md)
- [Compiled format notes](02-decoding/FORMAT-NOTES.md)
- [Editable HS3 format notes](03-reconstruction/FORMAT-NOTES.md)
- [Offline round-trip validation](04-validation/ROUNDTRIP.md)
- [Windows compiler validation and QuadConfig prerequisites](04-validation/WINDOWS-COMPILER.md)
- [QuadConfig function-template metadata](03-reconstruction/QUADCONFIG-TEMPLATES.md)
- [QuadClient as a semantic reconstruction source](03-reconstruction/SEMANTICS.md)
- [QuadConfig addon diagnostics](04-validation/ADDON-DIAGNOSTICS.md)
- [Auditing an HST export against a program download](04-validation/AUDIT.md)
- [Tool reference: exit codes, output files, backup types, compatibility, troubleshooting](docs/reference.md)
- Corrective maintenance of tools 01, 02 and 04: [v0.2.0](docs/maintenance-v0.2.0.md), [v0.3.0](docs/maintenance-v0.3.0.md)
- Corrective maintenance of tool 03 (generator): [v0.2.0](docs/maintenance-tool03-v0.2.0.md)

These notes record verified observations and unresolved hypotheses separately. They do not constitute a complete recompiler or a production-ready backup.

## Getting started

The first tool is available in [01-extraction](01-extraction/).

1. [Download the repository ZIP](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/archive/refs/heads/main.zip) and extract it into a writable directory.
2. Open the `01-extraction` folder.
3. Read the [extractor instructions](01-extraction/README.md).
4. On Windows, run `HS-Transfer-ReadOnly.bat`. Python 3.8+ is required; no third-party packages are needed.

After extraction, decode the PRG.DAT with [02-decoding](02-decoding/) (`PRG-Decode.bat` on Windows). Rebuild an editable Expert project with [03-reconstruction](03-reconstruction/), let Expert check and export it, then audit the HST export against the PRG.DAT with [04-validation](04-validation/) before any transfer.

Each step has its own README, implementation and tests when available. Step 03 needs a licensed Gira Expert 4.4 installation (it runs under Wine on Linux; see its README) and is experimental: always validate the result with step 04. `python tests/run_all.py` runs every offline test. GitHub Actions runs it on Linux and Windows for Python 3.8 to 3.14, with synthetic fixtures only and no device access (see [compatibility](docs/reference.md#compatibility)).

## Safety and privacy

Use only with permission, on a trusted local network. Read the extractor's warnings before connecting to hardware. Even a read request may cause a legacy device to restart on internal errors. Direct LAN execution on hardware remains unverified.

A compiled PRG.DAT is not necessarily a complete editable project backup. Do not upload real project exports, device logs, credentials or other installation-specific information to this repository or public issues. Recovery output is ignored by Git; this is not a substitute for reviewing every commit.

## License

[MIT](LICENSE) applies to the original tools and documentation in this repository. Independent research; not affiliated with or endorsed by Gira. No production project upload or modification is supported.
