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
| 01 | [PRG.DAT extraction](01-extraction/) | Available — experimental v0.1.0; LAN hardware test pending |
| 02 | [Project data decoding](02-decoding/) | Available — experimental v0.2.0 decoder (PRG.DAT → JSON); v0.1.0 verified on one 4.4 installation, v0.2.0 on synthetic fixtures |
| 03 | [Editable project reconstruction](03-reconstruction/) | Offline prototypes compiled; public implementation pending |
| 04 | [Offline Expert validation](04-validation/) | Available — experimental v0.2.0 HST audit (HST vs PRG.DAT or HST); v0.1.0 verified on one 4.4 installation, v0.2.0 on synthetic fixtures |

## Research notebook

- [Chronological research log](docs/research-log.md)
- [Compiled format notes](02-decoding/FORMAT-NOTES.md)
- [Editable HS3 format notes](03-reconstruction/FORMAT-NOTES.md)
- [Offline round-trip validation](04-validation/ROUNDTRIP.md)
- [Windows compiler validation and QuadConfig prerequisites](04-validation/WINDOWS-COMPILER.md)
- [QuadConfig function-template metadata](03-reconstruction/QUADCONFIG-TEMPLATES.md)
- [QuadConfig addon diagnostics](04-validation/ADDON-DIAGNOSTICS.md)
- [Auditing an HST export against a program download](04-validation/AUDIT.md)
- [Corrective maintenance of tools 01, 02 and 04 (v0.2.0)](docs/maintenance-v0.2.0.md)

These notes record verified observations and unresolved hypotheses separately. They do not constitute a complete recompiler or a production-ready backup.

## Getting started

The first tool is available in [01-extraction](01-extraction/).

1. [Download the repository ZIP](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/archive/refs/heads/main.zip) and extract it into a writable directory.
2. Open the `01-extraction` folder.
3. Read the [extractor instructions](01-extraction/README.md).
4. On Windows, run `HS-Transfer-ReadOnly.bat`. Python 3.8+ is required; no third-party packages are needed.

After extraction, decode the PRG.DAT with [02-decoding](02-decoding/) (`PRG-Decode.bat` on Windows). Before transferring a reconstructed project, audit its HST export with [04-validation](04-validation/).

Each step has its own README, implementation and tests when available. Step 03 currently contains documentation and research only. `python tests/run_all.py` runs every offline test; GitHub Actions runs it on Linux and Windows for Python 3.8 to 3.14 (synthetic fixtures only, no device access).

## Safety and privacy

Use only with permission, on a trusted local network. Read the extractor's warnings before connecting to hardware. Even a read request may cause a legacy device to restart on internal errors. Direct LAN execution on hardware remains unverified.

A compiled PRG.DAT is not necessarily a complete editable project backup. Do not upload real project exports, device logs, credentials or other installation-specific information to this repository or public issues. Recovery output is ignored by Git; this is not a substitute for reviewing every commit.

## License

[MIT](LICENSE) applies to the original tools and documentation in this repository. Independent research; not affiliated with or endorsed by Gira. No production project upload or modification is supported.
