# Cross-tool audit of steps 01–06 — 2026-12-08

[Back to project overview](../README.md)

Scope: every tool of steps 01 to 06, the recovery window (`gui/`), the shared tests and launchers, and every README and research note. The [first cross-tool audit](audit-all-tools.md) (2026-12-06, commit `c74f25e`) is the baseline. Since then 39 commits changed 59 files:
- step 06 grew from the converter to v0.2.0, with the update check and the comparison with Gira's route;
- the recovery window and its workspace were added;
- the dependency catalogue, the installer unpacker and the vendor-sample template were added to step 03;
- step 04 gained the migration mode.

## Method

| Check | How | Result |
| --- | --- | --- |
| Offline tests | `tests/run_all.py` on Python 3.13 (with `-X dev -W default`) and on Python 3.8.20, the oldest supported version | 31 of 31 suites passed on both; no runtime warnings |
| CI | GitHub Actions run [48136482052](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/actions/runs/48136482052), commit `6f37cf7` | 14 of 14 jobs passed (Linux and Windows, Python 3.8–3.14) |
| Syntax of the oldest Python | all 42 Python files parsed with the Python 3.8 grammar | no newer syntax |
| Static check | `pyflakes` on every Python file | one unused import, one unused variable (B5) |
| Options in the documentation | every command-line option named in a Markdown file against the tools' argument parsers, and the other way round | every documented option exists; eight options were documented nowhere (B3) |
| Links | every relative link and anchor in the Markdown files | no dead link or anchor |
| Archive extraction, deletion and paths | every `extractall`, `extract`, `rmtree`, unlink and output path in the code | members are checked before every extraction; deletions stay inside folders the tool made in the same run. One name from an installer listing was used unchecked as a folder name (B4) |
| Writes to a device | the upload paths of step 05 and of the recovery window | backup first, then a typed `UPLOAD` in both; private LAN addresses only, `127.x` only with the window's opt-in tunnel setting |
| Privacy | every tracked file and the whole git history searched for addresses, device names, serial numbers, project IDs, names and model names; every IP address in the code listed | only synthetic and documentation values; the screenshot shows a synthetic demonstration folder |
| Vendor content | tracked file types and names against the `.gitignore` rules | no project, HST, PRG.DAT, installer, logic library or Expert inventory tracked; `catalogue.json` holds metadata only |

## Safety properties per tool

Unchanged from the [first audit](audit-all-tools.md#safety-properties-per-tool), plus:

| Part | Network | Writes to a device | Overwrites files | Credentials |
| --- | --- | --- | --- | --- |
| Recovery window | Only through steps 01 and 05, with their checks | Only step 05's upload, with the same backup and typed `UPLOAD` | No: one recovery folder per run, in `Data` | Typed into masked fields, not stored |
| Installer unpacker (step 03) | None | No | Unpacks only into `Data/Expert/<version>`; never runs the installer | — |

## Findings

| # | Part | Finding | Severity | State |
| --- | --- | --- | --- | --- |
| B1 | docs | The [tool reference](reference.md#step-06-compared-with-giras-own-route) still said that step 06 had not been compared with Gira's archive-and-import route. The comparison was made on 2026-12-08: Expert 4.13's check gave 5 errors on Gira's route against 0 for step 06 on a real project. | Documentation | Revised, with a link to the details in step 06. |
| B2 | docs | The test levels (offline, native, physical) had no place for Gira's virtual HomeServer, on which one converted project now runs. The compatibility table said nothing about it either. | Documentation | A level *Virtual* was added to the [reference](reference.md#test-levels), and the firmware row was updated. |
| B3 | 03 | Eight options were documented nowhere: `reconstruct.py --stop-after`, `expert_env.py setup --yes`, `experiments.py run --only/--version`, `learn_mapping.py --types`, `mapping_profiles.py --version`, `prg_to_hst.py --version`. | Documentation | Named in the [step 03 README](../03-reconstruction/README.md). |
| B4 | 03 | `expert_unpack.py` names its output folder after the Expert folder in the installer's file list. That name was not checked, so a crafted installer whose folder is named `HS+FS Experte ..` would have unpacked one level up, outside `Data/Expert`. Gira's installers do not do this. | Low | Fixed: the name must be `HS+FS Experte` and a version number, or the installer is refused. Regression test added, which runs without 7-Zip. |
| B5 | 04, 06 | Unused import (`hst_audit.py`) and unused variable in a self-test (`project_update.py`). | Cosmetic | Removed. |
| B6 | docs | The CI evidence in the reference ended before step 06 v0.2.0 and the recovery window. | Documentation | Run 48136482052 added. |

## Open, by design or not yet testable

- **Steps 03 and 06 still depend on each other** (each reads the other's format module). Unchanged since the first audit. It works because the repository is used as a whole.
- **Not tested where it matters most.**
  - Step 05 has run against a simulated HomeServer only.
  - Step 01's public LAN client has not run against a device.
  - Step 06's QuadClient part has been compiled under Wine only, not on Windows.
  - The converted project ran on Gira's virtual HomeServer 4.13, not on hardware. KNX and the QuadClient app have not been tested on it.
- **Gira's route under Wine needs a local workaround** for Wine's file move during *Projekt importieren*. By design it is not in the repository: it changes a copy of Gira's program.
- **Proposals, not made in this audit:**
  - **Recovery window.** Its last step is *Test on the HomeServer*. A step *Test on Gira's virtual HomeServer* before it would catch load errors without touching the device. The help page "HS as a virtual machine" describes how to set one up with VirtualBox or VMware.
  - **Debug-page comparison as a tool.** The master-data section of the debug page lists every record type with its count. Comparing it between a device and the virtual HomeServer, or between two firmware versions, was done by hand in this audit period. Step 04 could do it from two saved debug pages.
  - **Research log size.** At about 100 KB, the research log is the largest document. Splitting it by year or by step would make it easier to read.

## Documentation revised

- [Tool reference](reference.md):
  - Gira's route compared;
  - the *Virtual* test level and the firmware row;
  - CI evidence.
- [Step 03 README](../03-reconstruction/README.md): the eight options of B3.
- [Overview](../README.md): link to this audit.

No tool connected to a HomeServer in this audit. The validated reference projects and offline regression tests were kept.
