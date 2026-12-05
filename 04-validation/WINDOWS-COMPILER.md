# Windows compiler validation (experimental)

## Purpose

Run the genuine Gira Expert compiler against authorized offline source projects in a disposable Windows environment. The compiler is a reference implementation, not a replacement for semantic comparisons. No hardware connections, network transfers or production uploads are part of this test.

## Why this matters

A project can open and export an HST even while a separate QuadConfig component fails to start. In the observed Expert 4.4 installation, the QuadClient transfer option and All hsupload directories were enabled, yet both native and reconstructed HST exports omitted QuadClient files. QuadConfig itself reported missing .NET Framework 3.5. Do not conclude that a companion directory, reconstructed XML or project switch is wrong solely on this negative result.

Consult the official [Expert 4.4 distribution and help](https://partner.gira.de/service/download/index.html?aid=100), including Project > Interface, Project settings, Transfer and File. Version-specific dependencies matter. A Windows administrator can enable the Windows optional feature using supported Windows tooling on applicable versions; on Windows Server 2022 the tested feature is NET-Framework-Core. A normal user cannot install a system feature simply by invoking DISM.

## Control sequence

1. Confirm .NET 3.5 is installed; record the feature state and version.
2. Obtain the exact official installer, verify its signature and record its hash. Do not redistribute proprietary installers or sample assets.
3. Install on an isolated runner. Confirm the installed Expert and QuadConfig executable locations, version and UI availability. A silent installer exit code is not proof of working QuadConfig.
4. Use the unmodified official sample project with its matching companion directory as a positive control. Its distributed archive already contains generated QuadClient assets, so their presence alone does not demonstrate fresh compilation.
5. On a disposable copy, test QuadConfig opening and saving. Compare generated output with the original sample; use a separate copy with precompiled QC output removed to test regeneration. Never modify the only native sample.
6. In Expert select full transfer and **Save in file** only. Confirm that QuadClient transfer is enabled and all required hsupload directories are selected. Validate the resulting nested HST archive and STAMM.DAT.
7. Only after a positive native control, repeat the procedure on a synthetic/reconstructed offline candidate. Compare ordinary objects, aliases, logic graph, generated modules, client IDs, authorized access mapping and other declared scope.

Keep UI inspection and export timeouts bounded. Log stage transitions, errors and diagnostic summaries; avoid dumping private configuration, credentials or raw live logs. Restrict outbound access for the vendor executables; never select a real server target. Use no live hardware credentials or private project inputs in public CI.

## Evidence at 2026-12-03

| Gate | State |
| --- | --- |
| Windows Server 2022 .NET 3.5 SP1 feature | Verified installed |
| Official archived Expert installer signature | Valid |
| Official Muster archive contains generated QC XML | Verified |
| Installer process | Exit code 0 observed |
| Installed executable discovery and Expert GUI | Verified in disposable Windows CI |
| QuadConfig open/save | Addon Import modal resolved (2026-12-04, see [diagnostics](ADDON-DIAGNOSTICS.md#outcome--2026-12-04)) |
| Fresh native QC regeneration and HST export | Not demonstrated |
| Reconstructed project QC round-trip | HST with QuadClient members exported (2026-12-04); objects, aliases, slot connections and parameters match the compiled original. *Superseded:* "navigation not yet reconstructed" — navigation, plug-ins and client designs were later regenerated identically ([research log](../docs/research-log.md#project-settings-design-and-users--2026-12-04-continued)) |

*Historical (2026-12-03); the modal described below was resolved on 2026-12-04 ([diagnostics](ADDON-DIAGNOSTICS.md#outcome--2026-12-04)).* The first CI attempt stalled after the installer exit message in a combined step. Separating executable discovery, firewall setup and UI inspection allowed the installed Expert GUI to be reached and an offline project to be opened. The QuadConfig subprocess starts, but its Addon Import modal blocks the transfer dialog. The required standard function-template IDs and slot names were found in Public Documents; copying verified packages into a disposable project did not clear the modal. See [template notes](../03-reconstruction/QUADCONFIG-TEMPLATES.md) and [addon diagnostics](ADDON-DIAGNOSTICS.md). A native positive QC regeneration control and a complete reconstructed QC export remain unverified. This is a research protocol, not a released automated compiler or proof of recovered functionality.

## Acceptance

A fresh HST with expected generated QuadClient data is required for a positive native control. Compare exact and normalized records and report omissions. A successful export without the expected data is a negative test, not a full recovery. See [round-trip validation](ROUNDTRIP.md) and the [research log](../docs/research-log.md).
