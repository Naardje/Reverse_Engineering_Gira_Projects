# Audit of step 03 after the dependency catalogue — 2026-12-06

[Back to project overview](../README.md)

Scope: all code and documentation of [step 03](../03-reconstruction/), at the merge of the [dependency catalogue](../03-reconstruction/catalogue/) (`e3adcbf`). This covers the catalogue scripts, its integration in `prg_to_hs3.py`, `dependencies.py` and `reconstruct.py`, and the older modules where they touch files, archives or other programs.

## Method

- **Static checks:** every module compiled with Python 3.8 and run under `-X dev` without warnings; pyflakes.
- **Documentation:** every `--option` named in the step 03 documents compared with the options the scripts accept, links and anchors checked, the coverage table compared with `catalogue_lookup.py --summary`.
- **Real data, kept private:** `--needs` and `dependencies.py` run on three HSTs: the vendor sample compiled by Expert 4.4, the same project converted and compiled by 4.13, and the native 4.13 sample. Fingerprints were recomputed against a real Expert 4.4 installation.
- **Reproduction:** each finding was reproduced before it was fixed. Each fix has a synthetic regression test.

## Findings

| # | Severity | Finding | Fix | Test |
| --- | --- | --- | --- | --- |
| F1 | high | `Expert-Catalogue.bat` redirected with `>/dev/null`. In cmd this fails, so the launcher reported "Python 3 is required" even with Python installed and never started the inventory. Windows-only launcher tests did not cover it | Same pattern as the other launchers: `>nul`, Python 3.8 check, `-I -B`, input resolved with `%~f1` | `tests/run_all.py` checks every `.bat` for Unix redirects, on any OS |
| F2 | medium | An installer ZIP without a version number in its name crashed the merge (`AttributeError` in the version sort), after the inventory JSON had been written | `import_catalogue` refuses such an archive with a clear message; `expert_catalogue.py` inventories it but does not merge it, and says so | `test_dependencies.py` |
| F3 | medium | `versions.py` did not know firmware 207. An Expert 4.13 HST was recommended Expert 4.12, which cannot open 4.13 projects, and the catalogue had no expected version. Without a firmware match the oldest newer version was picked | Firmware 207 added to the 4.13 profile (still not verified); without a match the newest known version is recommended, since Expert opens projects of older versions | `prg_to_hs3.py --self-test`; real 4.13 HSTs now give 4.13 |
| F4 | low | `catalogue.json` was rewritten in place: an interrupted run could leave half a file | Written to a temporary file and replaced in one step (`import_catalogue.write_atomic`), by both scripts | `test_dependencies.py` |
| F5 | low | Archive extraction: the 7-Zip output is walked with `rglob` and there is no size limit per ZIP | Not changed: the input is an installer the user downloads from Gira; ZIP members that would land outside the target folder, or are links, are already refused | — |
| F6 | low | For a missing QuadClient plug-in the catalogue said "yes, the plug-in project files are copied", while `dependencies.py` states that QuadConfig cannot configure or compile its instances | The catalogue text now says both | `test_dependencies.py` |
| F7 | nit | Unused variable in `quad_semantics.py` | Removed | — |
| F8 | nit | In `catalogue.json` a version's `status` is a string, or a list when inventories disagree | Not changed: `schema.json` allows both and the readers handle both | — |

Theoretical, not a finding: module files are read as UTF-8 or cp1252 by the catalogue and as Latin-1 by the generator. On the real 4.4 installation all 317 fingerprints are the same either way.

## Verified without findings

- The documented options exist (`--auto` belongs to step 02).
- The README of step 03 describes the catalogue classes and the dependency step. The coverage table matches `--summary`.
- Real `--needs` results:
  - the 4.4 vendor sample: nothing to supply;
  - the 4.13 HSTs: firmware 207, recommended 4.13, logic consistent with the catalogued 4.13.0;
  - an uncatalogued third-party design: `unknown`, never `custom_or_modified`.
- The catalogue does not change what is generated: byte-identical output with no catalogue, the shipped one, or one with an extra version (existing test).
- Privacy: `catalogue.json` holds metadata only; inventories with installer paths are git-ignored.

## Open

- F5 and F8 as above.
- The Expert 4.13 profile stays unverified: the record mappings were measured on 4.4 ([retention study](expert-4.13-runtime-retention.md)).
