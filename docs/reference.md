# Tool reference

[Back to project overview](../README.md)

Exit codes, output files, backup types, compatibility and troubleshooting for:

- [`hs_transfer_readonly.py`](../01-extraction/) (step 01);
- [`prg_decode.py`](../02-decoding/) (step 02);
- [`hst_audit.py` and `logic_isomorphism_check.py`](../04-validation/) (step 04);
- [`hs_transfer_upload.py`](../05-transfer/) (step 05, experimental);
- [`hs3_to_hs4.py`](../06-conversion/) (step 06, experimental).

The optional [recovery window](../gui/README.md) runs these same tools; it adds no exit codes of its own. Its guided recovery keeps their outputs together in one recovery folder (see [output files](#output-files)).

Step 03 has its own exit codes and report; see its [README](../03-reconstruction/README.md). In short:
- `prg_to_hs3.py --needs`: 0 nothing to supply, 2 something can be supplied, 1 error;
- `reconstruct.py`: 0 passed, 1 failed, 2 needs review, 3 research case, 4 the Expert steps are next, 5 cancelled in the dependency step.

## Dependencies between steps

Keep the repository's folder layout: some tools load code from another step's folder.

| Step | Uses | What for |
| --- | --- | --- |
| 02 | — (one self-test compares its input limit with 01 when 01 is present) | — |
| 03 | 02 `prg_decode.py`, 04 `hst_audit.py`, 06 `hs4_source.py`; its own `catalogue/` folder | Decoding PRG.DAT, reading HSTs of both layouts, reading and writing `.hs4` templates; the dependency catalogue (optional: without `catalogue.json` the checklist has no catalogue classes) |
| 04 | 02 `prg_decode.py` (or a copy next to it) | Decoding the PRG.DAT reference |
| 05 | 01 `hs_transfer_readonly.py` | Login, signatures and the read requests of the backup |
| 06 | 03 `hs3_source.py` | Reading `.hs3` projects |
| recovery window (`gui/`) | 01, 02, 03, 04, 05, 06 | The guided recovery runs 01 (optional) to 04 in order; *Advanced tools* runs every step on its own |

## Exit codes

| Tool | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| `hs_transfer_readonly.py` | verified download saved; or `--self-test` passed | stopped: invalid input, refused or unverifiable response, connection error, cancellation, failed self-test | — | — |
| `prg_decode.py` | decoded (data problems are listed in the projection, not in the status); or self-test passed | error; nothing written | wrong usage | — |
| `hst_audit.py` | done. Without `--strict` always 0. With `--strict`: nothing differs, or only unjudged differences with `--ignore-unjudged` | error | `--strict` and a judged difference; also wrong usage | `--strict`, only unjudged differences (for example 6001 instance keys) |
| `logic_isomorphism_check.py` | same circuit of logic instances (instance keys are not judged) | error | different or undetermined | — |
| `hs_transfer_upload.py` | upload accepted (`WRITE OK`); `--check`: the file passed; or `--self-test` passed | stopped: invalid or refused HST, cancellation, refused login, connection error, report without `WRITE OK`, failed self-test | — | — |
| `hs3_to_hs4.py` | converted, nothing to review; or `--self-test` passed | error, nothing written (unsigned or modified input, existing output, unsigned blank project), failed self-test | converted, with problems or items to review in the report | — |
| `reconstruct.py` (step 03) | every stage run passed; or `--self-test` passed | a stage failed, or an error | needs review | research case (version without profile). Also: 4 the manual Expert steps are next, 5 cancelled at the dependency step |
| `dependencies.py` (step 03) | inventory done (open items are in the manifest); or `--self-test` passed | error (for example the manifest file exists) | wrong usage | 5: cancelled, or `--deps-policy stop` with open items |
| `tests/run_all.py` | every suite passed | at least one suite failed | — | — |

`hst_audit.py --migration` uses the same codes as the strict mode; objects without a source ID count as unjudged (3 with `--strict`).

Judged and unjudged differences are explained in the [step 04 README](../04-validation/README.md#judged-and-unjudged-differences).

## Output files

None of the tools overwrites a file. Each output appears only when complete:

- a file is first written to a hidden `.<name>.<random>.partial` file and then given its name;
- folders are filled under a hidden name and renamed at the end.

If a run is killed at the wrong moment, such a hidden `.partial` file or folder can remain; delete it. Git ignores the default output names listed here. That is not a reason to skip reviewing what you commit.

| Tool | Output | Content |
| --- | --- | --- |
| 01 | `HS-Recovery-<time>/prg/prg.dat`, `version.dat`, optional `prot.dat` | The device's compiled program download, as sent and signature-checked |
| 01 | `HS-Recovery-<time>/manifest.json` | Status (`complete`), byte counts, SHA-256 of every file; no credentials |
| 02 | `-o FILE` (`projection.json` with `--auto`) | JSON projection, schema `gira-prg-projection` v1 |
| 02 | `--records FILE` (`records.txt`) | Runtime records, one per line, in file order |
| 02 | `--extract DIR` (`files/`) | Every embedded file under its stored path |
| 02 | `--auto` | All three in a new `PRG-Decode-<time>/` folder next to the input |
| 02 | `--auto-in DIR` | The same folder, made in `DIR` (what tab 2 of the recovery window does) |
| 03 | `WORK/template/<hash>/` | Gira's sample project, unpacked from the Expert installation as the template (when `--base` is not given) |
| 04 | `-o FILE` | JSON audit report, schema `gira-hst-audit` v1 |
| 05 | `HS-Upload-<time>/prg/`, `rem/` | Backup of the program and the retentive memory, downloaded before the upload |
| 05 | `HS-Upload-<time>/prot.dat`, `manifest.json` | The device's signed report; the HST check, hashes, steps done and result; no credentials |
| 06 | `--out`: `NAME.hs4`, `NAME/`, `NAME-conversion.json` | The Expert 4.13 project, a copy of the project folder, and the report of every change |
| expert_unpack.py / window **From installer…** | `Data\Expert\<version>/` (in the tools' folder) | The Expert installer unpacked with 7-Zip (never run): `experte.exe`, `dat/`, `hsv/`, designs, QuadClient files, and `$DOCUMENTS/Gira/HS+FS Experte <version>/logic/*.hsl`. Usable as Expert folder for steps 03 and the window; Gira's files, stay local |
| window | `Data\` in the tools' folder | Everything the window makes by default: `Recoveries\`, `Downloads\`, `Decoded\`, `Projects\`, `Backups\`, `Expert\`, `window-settings.json`. Gitignored |
| window | recovery folder: `workspace.json`, `1-download/` … `6-reports/` | The guided recovery: the steps done with fingerprints of their inputs, a copy of the download, the decoded program, supplied files, one step 03 work folder per run, the HST files saved in Expert, copies of the reports |

Every output except `manifest.json` describes your installation. By default the decoder output includes user names, passwords and PINs. Keep it local. `--redact` reduces what the decoder output contains but [does not make it safe to publish](../02-decoding/README.md#redaction).

## Backup types

These files are often confused. Only the editable project is a real project backup.

| What | Made by | Contains | Can restore |
| --- | --- | --- | --- |
| Editable project (`.hs3`/`.hs4` plus companion folders: designs, `quadconfig`, ...) | Gira Expert, Save | The engineering source | Everything; the only full backup |
| HST "Save in file" export | Gira Expert, HomeServer > Transfer project > Save in file | Compiled project for transfer (`hs.dat` with `stamm.dat`, client files, images, voice messages) | Transfer with HS Transfer or step 05 (experimental), without Expert. Not editable in Expert. |
| PRG.DAT program download | Step 01, or the device's own download | The compiled program running on the device | Nothing directly. It is the reference for decoding (step 02), reconstruction (step 03) and the audit (step 04). |
| Retentive-memory backup (`.dat`) | HS Transfer, "Save retentive memory" | Retentive values, plug-in user configuration, QuadClient user-group settings ([format notes](../04-validation/AUDIT.md#retentive-memory-backup)) | Only while the same project runs on the device. Take it before every transfer. |
| Decoder output (`projection.json`, `records.txt`, `files/`) | Step 02 | A readable view of PRG.DAT | Nothing. It is a derived view, not a backup. |
| Debug page (Debug-Liste) | The device's web interface | Runtime counters, record counts, logic checksums | Nothing. Useful as an independent before/after check. |

The extractor's code also has a retentive-memory download mode (`rem`), but its interactive client only offers PRG.DAT. Step 05 uses that mode for its backup before an upload; whether such a download can be restored has not been examined, and no tool here restores it. Use HS Transfer for the retentive-memory backup you may need to restore.

## Compatibility

| Item | Status | Evidence |
| --- | --- | --- |
| Step 05 upload | Transfer version 145 (firmware 4.4) only; Expert 4.4 HSTs. Not tested against a real HomeServer | Offline tests against a simulated HomeServer |
| Step 06 conversion | Expert 4.4 → 4.13 (build 4.13.0.250731); measured on the vendor sample; `.hs3` of other 4.x versions converted with the same rules (offline: the 2.8 format of the sample), not checked in Expert 4.13; QuadClient part compiled under Wine, not yet on Windows; not compared with Gira's own archive-and-import route (see below) | Expert 4.13 check and export under Wine, QuadClient included; step 04 `--migration` finds no judged difference: logic isomorphic, objects equal, every QuadClient connection kept |
| Step 04 migration mode | Expert 4.4 ↔ 4.13 by source object ID | The vendor samples of both versions ([retention study](expert-4.13-runtime-retention.md)) |
| Python | 3.8–3.14 | GitHub Actions, see below |
| Linux | Ubuntu 22.04 (Python 3.8, 3.9) and the current `ubuntu-latest`, reported by the runner as Ubuntu 26.04 (Python 3.10–3.14) | GitHub Actions |
| Windows | `windows-latest`, Python 3.8–3.14 | GitHub Actions. The `.bat` launchers run without input, started by a relative path ([`tests/check_launchers.py`](../tests/check_launchers.py)). |
| macOS | Not tested | — |
| Step 03 dependency catalogue | Expert 4.0, 4.1, 4.2, 4.3, 4.4, 4.5, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12 and 4.13 inventoried (no 4.6). Every logic definition comparable at run time; every QuadClient package with content fingerprint and version number. No inventory verified complete | Inventory script output reproduced on 4.4 (199 modules, 20 designs, 79 packages); new versions are added with `catalogue/Expert-Catalogue.bat`. See [catalogue](../03-reconstruction/catalogue/README.md#coverage-observed-not-assumed) |
| Step 03 generator | Expert 4.4 (verified, also with the template unpacked from its installation); Expert 4.13 inputs read, `.hs4` from a 4.13 template compiled by Expert 4.13 under Wine; the 4.13 sample unpacked from its installation not yet checked in Expert 4.13 | One installation, the vendor sample, public demonstration projects ([benchmark](../03-reconstruction/BENCHMARK.md)) |
| HomeServer firmware / Expert | 4.4: one installation confirmed on its device. 4.13 (firmware 207): HSTs read by steps 03 and 04, projects compiled by Expert 4.13 under Wine, one converted project loaded and run by Gira's virtual HomeServer 4.13, no PRG.DAT of a 4.13 device examined, nothing confirmed on a device. Steps 01 and 05 speak transfer version 145 (firmware 4.4) only | Private verification of decoder and audit v0.1.0; the device confirmed the reconstruction. Private Windows run of the launchers, redaction and audit after v0.3.0 ([details](maintenance-v0.3.0.md#launcher-fix-after-v030)) |
| Other firmware | Unverified. Layouts that differ in known ways are reported; unknown layouts are refused. | — |

### Test levels

Claims in this repository rest on one of three levels. Each README says which.

| Level | What runs | What it shows | Where it applies |
| --- | --- | --- | --- |
| Offline | Self-tests on synthetic data, no vendor software (`tests/run_all.py`, CI) | The tools do what they are written to do | Every step |
| Native | Gira's own Expert (4.4 or 4.13) under Wine checks, compiles or exports the result; step 04 audits it | Expert accepts the project and compiles it to the expected runtime | Steps 03 and 06, QuadClient parts of 4.13 included (QuadConfig under Wine with step 03's wine-mono fixes) |
| Virtual | Gira's virtual HomeServer (`firmware/vm/hs-vm.iso` of the Expert) loads the result, transferred by Gira's Expert; its debug page is read | The firmware accepts and runs the project: no load or master-data errors, logic and timers run. No KNX, no QuadClient app | Step 06: one converted real project on firmware 4.13 ([details](../06-conversion/README.md#tested-on-giras-virtual-homeserver-413)) |
| Physical | A HomeServer runs the result | The installation works | Step 01 (download) and the step 03 reconstruction of one 4.4 installation. Not steps 05 and 06, and nothing for firmware 4.13 |

No tool claims that the functions of an installation work; only a test on the installation shows that.

### Step 06 compared with Gira's own route

Gira's route is to archive the project in the old Expert and import the archive in the new one; Expert 4.12 and later import only archives, from 4.11. The route was followed under Wine (4.4 → 4.11.3 → 4.13, with a local workaround for Wine's file move; not automated in this repository) and compared with step 06 on the vendor sample and on one real project. Expert 4.13's check: 5 errors on Gira's route against 0 for step 06 on the real project, 5 against 1 on the vendor sample. Step 06 v0.2.0 takes over the two rules where Gira's import did better (object endpoints, status slots). Details: [step 06](../06-conversion/README.md#compared-with-giras-own-route). The QuadClient part is still checked under Wine only, not on Windows.

**CI evidence.** Run [47472709120](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/actions/runs/47472709120) (commit `22d0990`, tools v0.2.0) passed all 14 jobs:

- Ubuntu 22.04 with Python 3.8 and 3.9;
- `ubuntu-latest` with Python 3.10–3.14;
- Windows with Python 3.8–3.14.

The first run on the v0.2.0 commit failed in one job only: Python 3.9 could not be installed on Ubuntu 26.04, so 3.9 was moved to Ubuntu 22.04. No test failed. Run [47473835584](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/actions/runs/47473835584) (commit `8dcc79c`, tools v0.3.0) passed the same 14 jobs; details are in the [v0.3.0 maintenance record](maintenance-v0.3.0.md#test-results).

Run [47475654378](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/actions/runs/47475654378) (commit `776952d`, launcher path fix) passed the same 14 jobs, including the new launcher check on all 7 Windows jobs.

Run [47633660502](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/actions/runs/47633660502) (commit `c74f25e`, with steps 05 and 06) passed the same 14 jobs. The cross-tool audit also ran every suite locally on Python 3.8.20 ([audit](audit-all-tools.md)).

Run [48136482052](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/actions/runs/48136482052) (commit `6f37cf7`, step 06 v0.2.0, the recovery window and the dependency catalogue) passed the same 14 jobs. The second cross-tool audit ran all 31 suites locally on Python 3.13 and 3.8.20 ([audit](audit-all-tools-2026-12-08.md)).

## Troubleshooting

| Message or symptom | Cause | What to do |
| --- | --- | --- |
| `... is larger than N bytes` | Input over the limit: 96 MiB for PRG.DAT (the extractor's limit), 256 MiB for an HST | Check that you chose the right file. A real 4.4 PRG.DAT is far smaller. |
| `cumulative limit exceeded: too many ...` | Damaged or crafted input, or an extremely large project | Report the limit name. Raising it is possible through `Limits` in code, at your own risk. |
| `header offsets do not describe this file`, `unsupported directory layout`, `pickle opcode ... is not allowed` | Not a PRG.DAT of a known layout, or a damaged one | Compare the SHA-256 in `manifest.json`. Download again; do not edit the file. |
| `header_md5_mismatch` under `problems` | First 16 bytes are not the MD5 of the rest: another firmware layout, or damage | Every extent was still checked against its own MD5. Treat the result with care. |
| `XML with DTD or entities refused` | The QuadClient project (or the admin-init reply in step 01) declares a DTD | Not expected from a HomeServer. Do not work around it. |
| `refusing unsafe embedded file name` | An embedded name could escape the target folder or is not valid on Windows | Nothing was written. Decode without `--extract`, or report the name pattern (not the file). |
| `[WinError 206] The filename or extension is too long` (Dutch Windows: *De bestandsnaam of -extensie is te lang*) | Before the fix: a deep folder plus the embedded paths of the PRG.DAT went over the 260 characters Windows allows | Update the repository: steps 02 and 03 now use extended-length paths. With an older copy, decode into a short folder such as `C:\Gira`. |
| `File exists` / `already exists` | An output name is taken | Choose a new name. The tools never overwrite. |
| `duplicate member name in the HST archive` / `in hs.dat` | The ZIP has two members with one name; readers disagree about which one counts | Export the HST again from Expert. |
| Audit finding `export: stamm_line_not_a_record (n)` | Lines in `stamm.dat` that are neither records nor `#` comments | Inspect those line numbers locally. |
| Audit `logic: undetermined (duplicate logic instance IDs ...)` | An instance number is declared twice | Fix the project; the circuit cannot be compared. |
| Audit exit status 3 | Only unjudged differences (6001 instance keys) under `--strict` | Review them. Use `--ignore-unjudged` once you have accepted them. |
| `unexpected_group_address` under `problems` | A group address outside main 0–31, middle 0–7, sub 0–255 | Kept as written. Check the object in the original project. |
| Step 01 `Antwoordhandtekening ongeldig` / `HTTP-aanvraag niet aanvaard` | Wrong password or user, a non-admin user, or the wrong port | Use the Expert admin account and the Expert transfer port. Nothing was saved. |
| Step 01/05 `Only RFC 1918 private IPv4 addresses are supported` | The address is not on a home or office network (for example a public address, `169.254.x`, a Tailscale `100.x` address or `127.0.0.1`) | Enter the HomeServer's own LAN address; through a VPN that routes your home network this works as is. For an SSH tunnel ending on this computer, tick *through a tunnel on this computer* in the window and enter `127.0.0.1`. |
| Step 05 `flat layout of a newer Expert` | The HST was saved by a newer Expert (seen with 4.13) | Not supported. Export with Expert 4.4, or transfer with Gira's own tools. |
| Step 05 report without `WRITE OK` (`CHECK ERR`, `Projekt zu gross`, ...) | The device refused the project | Nothing was stored. Read `prot.dat` in the run folder; the backup is next to it. |
| Step 06 `is already an .hs4 project` | The input was saved by Expert 4.12 or newer | Nothing to convert: open it in Expert 4.13 directly. |
| Step 03 `a decoded folder as input needs --reference` | The audit later compares the saved HST with the original PRG.DAT, and a decoded folder does not say where that is | Give `--reference` with the original PRG.DAT. The window finds it next to the decoded folder by its checksum and shows it in tab 3's field *Original PRG.DAT*; otherwise choose it there. |
| Step 03 `no template: give the Expert program folder` | Neither `--expert` nor `--base` was given, or the Expert folder has no `hsv\<language>\*.hspt` sample | Choose the Expert program folder itself (the one with `experte.exe`). |
| Step 06 `does not match its own signature` | The `.hs3` was changed outside Expert | Open and save it in Expert 4.4 first, or use `--allow-modified` if you know the change. |
| Step 06 `QuadClient template(s)/plug-in(s) ... not installed` | Expert 4.13 keeps them in its `quad` folder | Run with `--quad` and `--quad-import`, or use "QuadClient Import" in Expert 4.13. |
| Expert 4.13 `Das verwendete Passwort erfüllt nicht die notwendigen Voraussetzungen` | Stricter password rules in 4.13 | Set a new password for that user in Expert 4.13; it does not transfer until then. |
| Self-test fails | Damaged download of the repository, or an unsupported Python | Download the repository again. Use Python 3.8 or newer. Do not continue. |
