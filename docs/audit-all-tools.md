# Cross-tool audit of steps 01–06 — 2026-12-06

[Back to project overview](../README.md) · Follow-up: [audit of 2026-12-08](audit-all-tools-2026-12-08.md)

Scope: every tool of steps 01 to 06, the shared tests and launchers, and every README and research note.

Earlier audits looked at one tool each ([tools 01, 02, 04](maintenance-v0.3.0.md), [tool 03](maintenance-tool03-v0.2.0.md), [how generic tool 03 is](audit-tool03-generic.md)). This one looks across the tools.

## Method

| Check | How | Result |
| --- | --- | --- |
| Offline tests | `tests/run_all.py` on Python 3.13 and on Python 3.8.20, the oldest supported version | 18 of 18 suites passed on both |
| CI | GitHub Actions run [47633660502](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/actions/runs/47633660502), commit `c74f25e` | 14 of 14 jobs passed (Linux and Windows, Python 3.8–3.14) |
| Syntax of the oldest Python | every file parsed with the Python 3.8 grammar | no newer syntax |
| Runtime warnings | every self-test under `python -X dev -W default` (open files, deprecated calls) | none |
| Options in the documentation | every command-line option named in a Markdown file against the tools' argument parsers | all exist |
| Links | every relative link and anchor in the Markdown files | no dead link or anchor |
| Archive extraction and paths | every `extractall`, `extract`, path-prefix test and `resolve()` in the code | one bypass found, see A1 |
| Overwriting and partial output | every output path of every tool | no tool overwrites. One tool could leave output behind after an error, see A2 |
| Dependencies between folders | every import or load from another step's folder | undocumented, see A6 |
| Privacy | the diff searched for addresses, device names, passwords, serial numbers and project names | nothing installation-specific |

## Safety properties per tool

| Step | Network | Writes to a device | Overwrites files | Credentials |
| --- | --- | --- | --- | --- |
| 01 | Private LAN address only, read requests on an allowlist | No | No: a new `HS-Recovery-<time>/` per run | Asked for, never stored or printed |
| 02 | None | No | No | Decoded from the input; `--redact` removes them from the output |
| 03 | Only `expert_env.py setup` downloads Expert 4.4 and wine-mono, both checked against SHA-256 | No | No | Rebuilt into the project from the input |
| 04 | None | No | No | Not copied into the report |
| 05 | Private LAN address only | **Yes**: one upload, after a backup and a typed `UPLOAD` | No: a new `HS-Upload-<time>/` per run | Asked for, never stored or printed |
| 06 | None | No | No. Writes to Expert's quad folder only with `--quad-import`, and never replaces a file there | Kept as in the input |

## Findings

| # | Step | Finding | Severity | State |
| --- | --- | --- | --- | --- |
| A1 | 06 | The member check of `--quad-import` compared paths as text prefixes. A member `../0-20/x` of the package `0-2.hst` passed, because `…/data/0-20/x` starts with `…/data/0-2`. It could write into a sibling folder of Expert's quad folder. | Medium | Fixed: the folder must be a parent of the resolved path. Regression test with exactly that member. |
| A2 | 06 | An existing report file was found only after the project had been written. The tool then exited 1 although the documentation says that nothing is written on an error. | Low | Fixed: checked before anything is written. |
| A3 | 06 | With a `--quad` folder that is not Expert's quad folder, `--quad-import` unpacked a package and then failed to copy it, leaving a half-installed package. | Low | Fixed: the target folder is checked first. |
| A4 | 03 | Whether a design is *installed* or *supplied* was decided by a text prefix. A design in a sibling folder whose name merely starts like the Expert folder counted as installed. Only the report was affected. | Low | Fixed with the same parent test as A1. |
| A5 | 03 | `expert_env.py` waited for its 120-second limit when Expert 4.13 reported "Fehler beim Öffnen des Projekts aufgetreten." | Low | Fixed (step 06 work): it stops at once and names Expert's error log. |
| A6 | all | Several tools load code from another step's folder (03 from 02, 04 and 06; 04 from 02; 05 from 01; 06 from 03). This was documented only per tool, partly not at all. | Documentation | [Tool reference](reference.md#dependencies-between-steps) and the overview now say to keep the folder layout. |
| A7 | docs | Outdated or inconsistent statements: <ul><li>"no public generator yet" in the HS3 format notes;</li><li>"three test projects" in the step 03 status;</li><li>step 04 called "Offline Expert validation" in its README and "Offline HST audit" in the overview;</li><li>"4.4 only" in the compatibility table, although steps 03, 04 and 06 handle 4.13;</li><li>CI evidence older than steps 05 and 06;</li><li>no guide to which step fits which situation.</li></ul> | Documentation | Revised; see the list below. |

## Open, by design or not yet testable

- **Steps 03 and 06 depend on each other.** Step 03 writes `.hs4` templates through step 06's format module, and step 06 reads `.hs3` files through step 03's. The repository is used as a whole, so this works. Moving both formats into one shared module would remove the cycle. That change was not made in this audit.
- **Not tested where it matters most.** Step 05 has run against a simulated HomeServer only. Step 01's public LAN client has not run against a device. The QuadClient part of step 06's output has been compiled under Wine only, not yet on Windows. (Update: QuadConfig 4.13 runs under Wine since step 03 fixes two gaps of wine-mono; see the research log.)
- **Exit status of step 06.** Step 06 exits 2 for every 4.4 project, because the 4.4 system objects that 4.13 dropped are always reported for review. This is intended: the report then lists what to check.
- **Launchers.** Only steps 01, 02 and 05 have Windows launchers. Steps 03, 04 and 06 need paths to several files and are used from the command line.
- **Retentive memory.** Step 01's interactive client offers no retentive-memory download. Step 05 downloads one as a record; whether it can be restored is unknown.

## Documentation revised

- **Overview ([README](../README.md)):**
  - a guide to which step fits which situation;
  - one getting-started section for all steps, with requirements and the folder dependencies;
  - an offline/read/write summary under safety;
  - a link to this audit.
- **[Tool reference](reference.md):**
  - dependencies between steps;
  - compatibility of steps 03 and 06 and of firmware 4.13;
  - current CI evidence;
  - troubleshooting for step 06 and Expert 4.13.
- **Step 03:**
  - the status line in the [README](../03-reconstruction/README.md);
  - the [format notes](../03-reconstruction/FORMAT-NOTES.md): no longer "generator pending", and a section on `.hs4`;
  - the [benchmark](../03-reconstruction/BENCHMARK.md) wording.
- **Step 04:**
  - the title of the [README](../04-validation/README.md);
  - the [round-trip notes](../04-validation/ROUNDTRIP.md) on the 4.13 HST layout.
- **Step 06:** the requirements in its [README](../06-conversion/README.md).
- **[Generic audit of tool 03](audit-tool03-generic.md):** a pointer to step 06.

The research log and the maintenance records are dated history. They were checked for dead links only, not rewritten.

## Follow-up: independent review of commit 9c45dbe

An independent review asked for format knowledge, user-friendly reconstruction and native evidence before more corrective maintenance. What was done, by priority:

| # | Request | Done | Open |
| --- | --- | --- | --- |
| P1 | Complete the menu-visualisation and image gaps, or record them explicitly | Recorded explicitly: the generator now lists the families it does not rebuild (8014, 8017, 8020, 8021, 8037) under `unsupported_functions` and as a problem line ([benchmark](../03-reconstruction/BENCHMARK.md)). | Rebuilding them: 8021's layout is not decoded. |
| P2 | Interactive dependency discovery and resolution in step 03 | [dependencies.py](../03-reconstruction/dependencies.py): <ul><li>logic modules (native, external, custom, generated), visualisation design, QuadClient templates, plug-ins, symbols and designs, compared by definition and version;</li><li>a dependency folder that is rescanned without decoding again;</li><li>a prompt with rescan, continue, experimental rebuild and cancel (exit 5);</li><li>a JSON manifest, and `--deps-policy` for CI.</li></ul>Tried on the vendor sample (everything available) and on a public demo project (design missing, then supplied and resolved by a rescan). | Whether Expert 4.4 compiles a template that is only in the project's `qc_hst` folder is not measured. |
| P3 | Migration comparison in step 04 | [migration.py](../04-validation/migration.py), `hst_audit.py --migration`: compares by source object ID. On the vendor sample against its 4.13 conversion: 244 strict differences become 1 judged finding (the QuadClient part that was set aside). The logic is isomorphic. Update: with the QuadClient part compiled, no judged difference remains. | — |
| P4 | Compare step 06 with Gira's archive-and-import route; QuadClient on Windows | Not done: the archive and import dialogs are not automated, and QuadConfig 4.13 needs Windows. Stated in the [tool reference](reference.md#step-06-compared-with-giras-own-route). | Both. |
| P5 | What 4.13 runtime records keep | [Retention study](expert-4.13-runtime-retention.md): source IDs and names in 4000, 6001, 1040, 8024, 4100, 4121, 4010, 1072 and 8115. All matched exactly on the native 4.13 sample and on a converted project. The numbering rule (runtime ID = rank of the source ID) was confirmed in 4.4 and 4.13. | Step 03 uses the object fields only; the other families are next. No PRG.DAT of a 4.13 device was examined. |
| P6 | L2 only after a passed structural audit; accepted findings do not override needs_review | `benchmark.py`: L2 requires the stage `structurally_audited` to be `passed`. | — |
| Docs | Stale claims | <ul><li>cameras and diagrams (benchmark);</li><li>names "not compiled" (true for 4.4 only);</li><li>firmware row;</li><li>test levels offline / native / physical ([reference](reference.md#test-levels));</li><li>the dependency workflow ([step 03](../03-reconstruction/README.md#dependencies-what-the-input-needs-dependenciespy)).</li></ul> | — |

Step 05 stays experimental; use Gira's own software for production transfers. Nothing in this follow-up connected to a HomeServer. The validated reference projects and offline tests were kept; 19 of 19 suites pass on Python 3.13 and 3.8.
