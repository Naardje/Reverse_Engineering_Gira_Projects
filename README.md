# Reverse Engineering Gira Projects

**Your installer is gone and you have no project file of your Gira HomeServer or FacilityServer?** These tools read the program that runs on the device (PRG.DAT), decode it and rebuild an editable project for Gira's HS/FS Expert, so you can maintain your installation again.

Independent, open-source research and recovery tools for authorized owners and maintainers of Gira HomeServer installations whose original engineering projects are missing.
I went crazy because my installer fled to the Bahamas and didn't provide the original HS3 file.

> **Independent project.** Not made by, affiliated with or endorsed by Gira. It contains no Gira software, firmware or project data: you use your own Expert (a free download from Gira) and your own device. Gira, HomeServer, FacilityServer and HS/FS Expert are names of Gira Giersiepen GmbH & Co. KG. Use the tools only on an installation you own or may maintain.
>
> **How this was made.** The file formats and the HomeServer's transfer protocol were studied only as far as needed for these independently written tools to work with Gira's software and devices (interoperability, as allowed by article 6 of the EU Software Directive 2009/24/EC). The repository holds no Gira code, files, firmware or keys, and no decompiled or copied vendor code: only original code, descriptions of formats, the default values of a new Expert 4.13 project (`06-conversion/blank413.json`), and synthetic test data. The window's look comes from the open-source theme sv-ttk (MIT licence), included in `gui/third_party`. Everything that comes from Gira (Expert, its logic modules, templates, designs and the key used to sign exported files) is read at run time from the user's own Expert installation, on the user's own computer, and is never stored in the repository.

![The guided recovery: steps on the left, the next step and what the project needs on the right (synthetic demo data)](docs/img/guided-recovery.png)

**In short:** download the latest release (or the ZIP below), install Python, double-click `Gira-Recovery.bat`, click **New recovery…** and follow the window.

## Quick start with the recovery window

The recovery window is the easiest way to use the toolkit. It is optional: every step also runs on its own, with its `.bat` launcher or its Python script ([without the window](#getting-started-without-the-window)).

1. **Download.** Download the ZIP of the [latest release](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/releases/latest) (or the [current development version](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/archive/refs/heads/main.zip)) and extract it into a folder you can write to, for example `Documents\Gira-Recovery`. Keep the folder layout as it is.
2. **Install Python.** Install Python 3.8 or newer from [python.org](https://www.python.org/downloads/). The standard installer includes everything the window needs (tkinter); no other packages are needed (the window's theme is included).
3. **Start.** Double-click `Gira-Recovery.bat` in the extracted folder. On Linux or macOS, run `python3 gui/recovery_gui.py` (on Linux, install `python3-tk` first).
4. **Click "New recovery…"** on the *Guided recovery* page. The window then leads you step by step, and always says what to do next:
   - choose the PRG.DAT you have, or read it from your HomeServer (read only);
   - the window decodes it and checks what the project needs from outside (logic modules, designs, QuadClient parts). Missing files are listed with where to put them;
   - the window rebuilds an editable project. This needs Gira's HS/FS Expert, a free download from Gira (choose the downloaded ZIP with **From installer…**: the window unpacks it with 7-Zip, without installing, and offers to copy Expert's library (logic modules, QuadClient templates, help) to Public Documents, the one place where Expert looks for it); the window names the version (and recommends a later one when the project uses its logic modules);
   - you open the project in Expert, click *Check* (*Prüfen*) and save it to a file (*Übertragen → In Datei speichern*); the window audits that file against the original;
   - only when Expert accepted it and the audit passed does the window call the project ready for transfer, with Gira's own software.

   Everything is kept in the folder `Data` next to the tools (recoveries, downloads, projects, unpacked Expert). The only exception is the library of an unpacked Expert, copied to Public Documents (`C:\Users\Public\Documents`) after you agree, because Expert itself only looks there ([where Expert keeps what](gui/README.md)). Close the window at any time; it continues where you left off. If an input changes, only the steps after it run again.

Every field has an **ⓘ** button that explains it. The tools' own output is behind **Show details**. The page *Advanced tools* has the six steps as separate tabs (1 Extract, 2 Decode, 3 Reconstruct, 4 Compare, 5 Upload (experimental), 6 Convert HS3 → HS4) for those who know what they need; the window opens on the page you used last. Only tabs 1 and 5 contact the HomeServer, and only after you type a confirmation. The experimental upload is not part of the guided recovery. More: [recovery window](gui/README.md).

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
04  Audit the Expert export (HST) against PRG.DAT
    |
    v
05  Upload the HST to the HomeServer (experimental)

06  Convert an Expert 4.x project to Expert 4.13 (HS3 -> HS4), on its own or after 03
```

| Step | Component | Status |
| --- | --- | --- |
| 01 | [PRG.DAT extraction](01-extraction/) | Available — experimental v0.1.0 (with the v0.3.0 maintenance fixes); the private proof of concept read a real 4.4 device, the public LAN client has not yet run against one |
| 02 | [Project data decoding](02-decoding/) | Available — experimental v0.3.0 decoder (PRG.DAT → JSON); v0.1.0 verified on one 4.4 installation, later versions on synthetic fixtures |
| 03 | [Editable project reconstruction](03-reconstruction/) | Available — experimental v0.3.0 generator (decoded PRG.DAT or HST → Expert 4.4 project with QuadConfig, or a signed `.hs4` project with Expert 4.13; the template is Gira's sample project, taken from the Expert installation; object, worksheet and block names from the QuadClient semantic model, or the names a 4.13 runtime keeps; an interactive dependency check first: logic modules, designs, QuadClient templates, plug-ins and symbols, classified with a version-aware catalogue of Expert 4.0–4.13); verified on one 4.4 installation (private result) and the vendor sample project; refuses unverified versions and damaged inputs by default |
| 04 | [Offline HST audit](04-validation/) | Available — experimental v0.3.0 HST audit (HST vs PRG.DAT or HST; reads the 4.4 and the flat 4.13 HST layout; a migration mode compares across Expert versions by source object ID); v0.1.0 verified on one 4.4 installation, later versions on synthetic fixtures |
| 05 | [HST upload](05-transfer/) | Experimental v0.1.0 — puts an Expert 4.4 HST on the HomeServer, as HS Transfer does, after an offline check and a backup; tested only against a simulated HomeServer, not yet on a device |
| 06 | [HS3 → HS4 converter](06-conversion/) | Experimental v0.2.0 — converts an Expert 4.x project (`.hs3`) into an Expert 4.13 project (`.hs4`) offline, with rules measured with Expert 4.13 on the Expert 4.4 vendor sample; other 4.x versions are converted with the same rules but not verified; the QuadClient part compiles under Wine (Expert 4.13 check: 0 conversion errors on the vendor sample; on a real project 0 errors, where Gira's own archive-and-import route leaves 5), not yet tested on Windows; the converted real project loads and runs on Gira's virtual HomeServer 4.13 (no KNX or QuadClient app test yet); an update check compares the project's logic modules (link by link), QuadClient package versions and design with Expert 4.13, using the dependency catalogue |

The [recovery window](gui/README.md) (`Gira-Recovery.bat`) is optional. It has a guided recovery that runs steps 01 to 04 in order in one recovery folder, and all six steps as separate tabs.

### Result so far

One Gira HomeServer 4.4 installation without its original project was recovered end to end (2026-12-04):
- its PRG.DAT was decoded;
- an editable project was reconstructed with private tooling and compiled by Expert;
- the export was audited against the program download;
- its owner transferred it to the original device after a retentive-memory backup.

The device's debug page showed identical record counts (except deliberately omitted types), identical logic-module checksums and no errors, and the first functional tests passed ([details](04-validation/AUDIT.md#confirmation-on-the-device)).

This shows that the method works for that installation. That private result has since been turned into the public, experimental step 03 generator. It has been verified on that installation and on the vendor sample project, and benchmarked blind on public demonstration projects ([benchmark](03-reconstruction/BENCHMARK.md)); always audit its output with step 04.

## Research notebook

- [Chronological research log](docs/research-log.md)
- [Compiled format notes](02-decoding/FORMAT-NOTES.md)
- [Editable HS3 format notes](03-reconstruction/FORMAT-NOTES.md)
- [Offline round-trip validation](04-validation/ROUNDTRIP.md)
- [Windows compiler validation and QuadConfig prerequisites](04-validation/WINDOWS-COMPILER.md)
- [QuadConfig function-template metadata](03-reconstruction/QUADCONFIG-TEMPLATES.md)
- [QuadClient as a semantic reconstruction source](03-reconstruction/SEMANTICS.md)
- [Dependency catalogue: which source files a project needs, per Expert version](03-reconstruction/catalogue/README.md)
- [QuadConfig addon diagnostics](04-validation/ADDON-DIAGNOSTICS.md)
- [Auditing an HST export against a program download](04-validation/AUDIT.md)
- [Generic audit of the step 03 generator](docs/audit-tool03-generic.md)
- [Cross-tool audit of steps 01–06](docs/audit-all-tools.md) and its [follow-up of 2026-12-08](docs/audit-all-tools-2026-12-08.md)
- [UX audit of the window (2026-12-09)](docs/ux-audit-2026-12-09.md)
- [Audit of step 03 after the dependency catalogue](docs/audit-tool03-catalogue.md)
- [What an Expert 4.13 runtime keeps of the source project](docs/expert-4.13-runtime-retention.md)
- [Tool reference: exit codes, output files, backup types, compatibility, troubleshooting](docs/reference.md)
- Corrective maintenance of tools 01, 02 and 04: [v0.2.0](docs/maintenance-v0.2.0.md), [v0.3.0](docs/maintenance-v0.3.0.md)
- Corrective maintenance of tool 03 (generator): [v0.2.0](docs/maintenance-tool03-v0.2.0.md)

These notes record verified observations and unresolved hypotheses separately. They do not constitute a complete recompiler or a production-ready backup.

## Which step do you need?

| You have | You want | Steps |
| --- | --- | --- |
| A running HomeServer, no project | An editable project again | 01 → 02 → 03 → 04, then transfer (HS Transfer or 05) |
| A PRG.DAT or an HST export | To know what it contains | 02 (PRG.DAT), or 04 to compare two exports |
| An Expert 4.x project (`.hs3`) | To work on it with Expert 4.13 | 06 |
| An audited HST | To put it on the device without Expert | 05 (experimental) |
| Exports of the same project from Expert 4.4 and 4.13 | To check that a migration kept everything | 04 with `--migration` |

## Getting started without the window

1. [Download the repository ZIP](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/archive/refs/heads/main.zip) and extract it into a writable directory. Keep the folder layout: some steps use code of other steps (step 03 uses 02, 04 and 06; step 04 uses 02; step 05 uses 01; step 06 uses 03).
2. Install Python 3.8 or newer. No third-party packages are needed.
3. Run `python tests/run_all.py`. It runs every offline test, with synthetic fixtures only and no device access. GitHub Actions runs it on Linux and Windows for Python 3.8 to 3.14 (see [compatibility](docs/reference.md#compatibility)). These are offline tests; which claims rest on Gira's Expert (native) or on a device (physical) is listed under [test levels](docs/reference.md#test-levels).
4. Follow the README of the step you need. On Windows, the launchers `HS-Transfer-ReadOnly.bat` (01), `PRG-Decode.bat` (02) and `HS-Transfer-Upload.bat` (05) run the offline tests first and ask for what they need.

Steps 03 and 06 need Gira Expert, a free download from Gira, on Windows or under Wine on Linux:
- step 03: the version the project needs (4.4 is verified);
- step 06: Expert 4.13, to open the converted project (a blank project is optional).

Expert does the project check and the export; the tools prepare the project before that and audit the result after. The tab *Über Netzwerk* (*Via network*) is never used by these tools.

## Safety and privacy

Use only with permission, on a trusted local network. Read the extractor's warnings before connecting to hardware. Even a read request may cause a legacy device to restart on internal errors. Direct LAN execution of step 01 on hardware remains unverified.

Steps 02 to 04 and 06 work offline. Step 01 only reads from the device. Step 05 writes to the device: an upload replaces the running project and restarts the HomeServer. It has not yet been tested against a real device. Use it only on an installation you own or may maintain, after the step 04 audit, in a maintenance window, with someone on site and a way back (Gira's documented serial restore). Take HS Transfer's retentive-memory backup first.

A compiled PRG.DAT is not necessarily a complete editable project backup. Do not upload real project exports, device logs, credentials or other installation-specific information to this repository or public issues. Recovery output is ignored by Git; this is not a substitute for reviewing every commit.

## License

[MIT](LICENSE) applies to the original tools and documentation in this repository. Independent research; not affiliated with or endorsed by Gira. No vendor software, firmware or project data is included. The tools come without warranty; the upload of step 05 is experimental and used at your own risk.
