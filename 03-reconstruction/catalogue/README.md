# Dependency catalogue (step 03)

[Back to step 03](../README.md)

A version-aware catalogue of the standard Gira Expert dependencies:
- logic modules;
- visualisation designs;
- QuadClient packages (device templates, plug-ins, symbols).

Tool 03 uses it before it generates anything. The first thing a user sees is a **checklist of the source files to supply**, worked out from the decoded program download of [step 02](../../02-decoding/) (or an HST). Each item has:
- a class and the reason for it;
- the Expert versions that ship that exact definition;
- where to get the file and where to put it;
- whether reconstruction can continue without it.

Three sources are compared:
- **the catalogue** says what each Expert version ships;
- **the local installation** (`--expert`, `--templates`) and the folders you supply (`--hsl-dir`, `--design-dir`) say what is available;
- **the input** says what is used.

The catalogue complements [logic_library.py](../logic_library.py) and `prg_to_hs3.py --needs`; it does not replace them. It never changes what the generator writes: the same input gives the same project, byte for byte, with or without a catalogue, or after a new version is imported (tested).

## Files

| File | Role |
| --- | --- |
| [catalogue.json](catalogue.json) | The catalogue: metadata only (about 94 KB, 32 KB compressed) |
| [schema.json](schema.json) | Its JSON Schema (`gira-expert-catalogue-db` v1) |
| [catalogue_lookup.py](catalogue_lookup.py) | Fingerprints, classification, version evidence, checklist. `--summary` shows the coverage, `--self-test` runs the unit tests |
| [inventory_expert.py](inventory_expert.py) | Fingerprint inventory of one Expert version, from an installer (`.exe`, or a `.zip` holding one; needs 7-Zip), an extracted installer or an installation |
| [import_catalogue.py](import_catalogue.py) | Merges inventories and the uploaded inventory formats into `catalogue.json` |
| [test_dependencies.py](test_dependencies.py) | Regression tests of the integration in `prg_to_hs3.py` and `reconstruct.py` |

## Use

```
python3 prg_to_hs3.py DECODED/ --needs --expert "<Expert program folder>"          # checklist first, then the details
python3 prg_to_hs3.py DECODED/ --needs --interactive --expert "<Expert program folder>" [--decisions dec.json]
python3 reconstruct.py DECODED/ --interactive ... --work WORK                       # same step, then the workflow
python3 catalogue/catalogue_lookup.py --summary                                     # what the catalogue covers
```

`--catalogue FILE` uses another catalogue; `--catalogue none` uses none. Without `--interactive` nothing changes for scripts: `--needs` keeps its exit codes (0 nothing to supply, 2 something can be supplied, 1 error), and the existing JSON keys (`design`, `logic_modules`, `asks`) keep their meaning. New keys are only added:
- per item: `class`, `reason`, `catalogue`, `available`, `can_continue`, `where`, `instances`;
- `generated_logic_modules`, `quadclient_templates`, `quadclient_plugins`;
- `expert_version`, `catalogue`, `checklist`.

### The interactive step

The checklist is shown first; then you choose until you decide:

1. **supply a folder**: a folder of `<ID>_<name>.hsl` files, a design folder (with `client.hsc`) or a QuadClient template folder (`quad/templates/data`). It is recognised by what it contains, and the checklist is rescanned;
2. **rescan**, after copying files into folders already given;
3. **continue with the documented limitations**: every open item is written to the report (`dependencies.limitations`);
4. **experimental reconstruction**: as 3, and where the installation holds another version of a module, the input's own definition is written to the project's `hs_logic`. Whether Expert prefers a project module to an installed one with the same ID is unverified, so the report marks it `experimental`;
5. **cancel**: nothing is generated. `prg_to_hs3.py` exits 2, `reconstruct.py` exits 5.

Rules:
- The input is read and decoded once; a rescan only reads the supplied folders and the installation again.
- A supplied file that defines a module differently from the input is used only after you accept it, and a rejected one is ignored.
- A module that the installation holds in another version is never replaced silently: it stays an open item until you supply the matching file, accept the difference (3) or choose 4.
- The decisions are saved (`--decisions FILE`; `reconstruct.py`: `WORK/dependencies.json`) and recorded in the report.

## Classes

| Class | Meaning | Nothing to supply when |
| --- | --- | --- |
| `standard_exact` | The input holds the standard definition of the expected Expert version, and the same definition is installed or supplied | always |
| `standard_other_version` | The input holds the standard definition of another catalogued version than the expected one, or the installation or supplied file holds another version | the available definition equals the input's |
| `standard_missing_locally` | A standard definition, not installed and not supplied | — |
| `known_external` | A known third-party module (`known_external`, by runtime fingerprint) | it is available |
| `custom_or_modified` | A catalogued module ID with a definition that no catalogued version ships, every version being comparable | it is available |
| `generated` | Used only by logic that QuadConfig generates on every compile | always |
| `unknown` | Not in the catalogue. The catalogue is not complete, so this is **not** proof of a custom module | it is available |
| `manual_review` | The evidence cannot decide: no installation checked, some versions known by raw fingerprint only, a supplied file that differs from the input, an incompatible QuadClient template, a design whose `client.hsc` matches no catalogued version | the item is available and compatible (the reason stays in the report) |

A module counts as equal only when its runtime fingerprint, and therefore its ID, is equal. Equal ID or file name alone is never enough.

The **expected version** is the one `versions.py` recommends: firmware first, then the record layout. The catalogue only adds supplementary evidence (`expert_version.catalogue_evidence`), counted per catalogued version over the input's logic definitions:
- *supports*: the version ships the exact definition;
- *contradicts*: it ships the module with another definition;
- *absent*: it does not ship the module, which may be a custom module;
- *not comparable*: only raw fingerprints are known.

**QuadClient templates** are checked against the slots and parameters the project's devices use. A local template that lacks one is reported as incompatible (another version of the template). **Plug-ins** are identified by their class ID.

## Fingerprints

All are SHA-256, of which the first 32 hex digits (128 bits) are kept.

| Fingerprint | Over | Use |
| --- | --- | --- |
| `raw` | logic definition rows (5001–5012) as written in `logik.dat` or an HSL file, comments kept, joined by `\n`, UTF-8 (text read as Latin-1) | Links our inventories with the uploaded ones: it reproduces their `definition_sha256` for all 199 modules of Expert 4.4 |
| `runtime` | the same rows as Expert compiles them (`logic_library.norm`: comments removed, fields stripped and cut to the runtime field count, the module ID inserted into HSL rows), `\|` within a row, `\n` between rows | The one compared: an HSL file, a `logik.dat` block and the definition compiled into a PRG.DAT give the same value |
| `descriptor` | `client.hsc` of a design | Reproduces the uploaded `descriptor_sha256` (all 20 designs of 4.4) |
| `tree` | every file of a design folder: sorted lines `<relative path, lower case>\0<sha256>\n` | Our own. The uploaded `tree_sha256` could not be reproduced (its formula is not documented); it is kept as `tree_x`, an opaque marker linked to `tree` where an inventory of the same version saw both |
| `content` | the members of a QuadClient package, as `tree` | Equal for a `.hst`/`.hsp` file and its unpacked `quad/<kind>s/data/<id>` folder (all 79 packages of 4.4) |
| `package` | the package file itself | Changes with every version, also when the content does not; matches only that file |

A logic definition known only by its raw fingerprint gets the runtime fingerprint of an inventoried definition with the same ID and raw fingerprint. The runtime form is a function of the raw rows, so this is exact. Otherwise the definition stays raw-only, and modules with such variants are sent to manual review, never called custom.

## Coverage: observed, not assumed

`python3 catalogue_lookup.py --summary`:

| Version | Logic modules (with runtime fingerprint) | Designs | QuadClient packages | Source |
| --- | --- | --- | --- | --- |
| 4.0.0 | 194 (194) | 20 | 78 | uploaded inventory; runtime fingerprints propagated |
| 4.3.0 | 199 (199) | 20 | 79 | uploaded inventory; runtime fingerprints propagated |
| 4.4.0 | 199 (199) | 20 | 79 | our inventory of the installer, and the uploaded inventory (both agree) |
| 4.5.0 | 199 (199) | 20 | 80 | uploaded inventory; runtime fingerprints propagated |
| 4.9.0 | 201 (186) | 48 | 45 | uploaded inventory; 15 definitions raw-only |
| 4.13.0 | 246 (181) | 12 | 46 | uploaded inventory; 65 definitions raw-only |

Assumptions and limits:
- **Version keys** come from archive and folder names, not from verified build numbers.
- **No version is verified complete.** Every inventory says `inventory_found_not_completeness_verified`, and `complete` is false for all. An item missing from the catalogue is classified `unknown`, never `custom_or_modified`.
- **QuadClient packages** of the versions other than 4.4 are known by file hash only, so for those versions a local package matches only if its `src` file is the same one. Running `inventory_expert.py` on those installers adds content fingerprints.
- **HSL files in the documents folder's language subfolders** (`logic/de`, `logic/en`) are inventoried as separate variants (`lang`). Their definitions differ between the languages. `logic_library.build` reads only `logic/*.hsl`.
- **Expert 4.13 HSL files** are parsed with the 4.4 HSL rules; that they compile the same way is unverified.

To fill the raw-only gaps, run the inventory on the installers you have, then import:

```
python3 catalogue/inventory_expert.py Gira_Experte_Setup_v4.13.0.zip --out inventory-4.13.0.json
python3 catalogue/import_catalogue.py inventory-4.13.0.json --base catalogue/catalogue.json --out catalogue/catalogue.json
```

Importing is idempotent and order-independent. A new version gets its own bit; the bits of the existing variants are renumbered consistently.

## What is published

Only metadata:
- identifiers, names and categories;
- version strings and file counts;
- fingerprints and version associations;
- archive SHA-256 values as version evidence.

No module rows, formulas, installers, designs, images, templates or project data. The inventories keep installer paths and stay local: `.gitignore` excludes `inventory-*.json` and the uploaded `*expert-catalogue*.json` files. The tests use synthetic modules only.
