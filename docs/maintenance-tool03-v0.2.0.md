# Corrective maintenance pass of step 03 (tool 03 v0.2.0)

[Back to project overview](../README.md) · [Step 03](../03-reconstruction/README.md) · [Tools 01–04 pass v0.3.0](maintenance-v0.3.0.md)

An independent audit reviewed commit `efb9af8d59afd5562b85b5b3434b00cc4c1840cb` (generator v0.1.0). This pass follows it. The reference for the review was the method of the first, manual reconstruction (V1–V6, see [ROUNDTRIP.md](../04-validation/ROUNDTRIP.md) and the [research log](research-log.md)). That method was:
- refuse unproven equivalence;
- remove duplicated native system roles instead of presuming them harmless;
- keep the generated and client layers apart from the verified subset;
- compare every export with the original.

The validated record mappings and the native Expert round trip are kept unchanged:
- the generated projects of the four reference inputs are byte-identical before and after this pass (see [Regression on real inputs](#regression-on-real-inputs));
- only the reports changed.

Each code finding was first reproduced against `efb9af8` with a synthetic input, then fixed and covered by a regression test. All tests are offline and use synthetic fixtures only. No installation data is in this repository. No HomeServer was contacted. The production installation was not touched.

## Findings

| # | Finding | Reproduced on efb9af8 | Fix | Test |
| --- | --- | --- | --- | --- |
| 1 | Integrity checks and decoder diagnostics of the input (tools 02 and 04) not carried into the reconstruction | yes: a PRG.DAT with a damaged header MD5 was generated without a remark | `load_source()`: report `source` (SHA-256, size, `integrity_ok`, `integrity_problems`, `diagnostics`); a failed integrity check stops the generator unless `--allow-damaged-input` | `prg_to_hs3 --self-test`: source digest, diagnostics, damaged input |
| 2 | System objects matched by position and datatype only | yes: a runtime object with the same datatype but other limits was taken as the template system object | `recon_checks.system_object_mismatch`: internal object, datatype, value fields 4–8, status-slot role (10002 / 4005); the first mismatch and its reason are reported | system object with other value fields; runtime status object without a template slot |
| 3 | Generated source IDs not checked for collisions or unresolved targets | yes: a QuadClient tag equal to a system object ID gave two records with one ID | preferred IDs checked against system IDs and each other; IDs linked by the QuadClient never allocated to another object; `recon_checks.validate_ids` checks every own ID and reference of the written body, and nothing is written on a problem | preferred ID equal to a system ID; linked ID never allocated; ID check |
| 4 | Placeholder ID could duplicate an existing object | yes | `placeholder_lines` refuses a duplicate | placeholder colliding with an object refused |
| 5 | Placeholders counted as recovered objects; no policy | yes (code: `reconstructed.objects` included them) | `--placeholders create\|omit`; report `placeholders` (policy, tags, created) apart from `reconstructed.objects` | unknown policy refused; counts on real inputs |
| 6 | Logic-module definitions not compared with the installation | yes | `logic_library.check` (built-in / installed / generated / differs / missing); a rebuilt module is reported as a `candidate` | rebuilt logic module marked as candidate |
| 7 | QuadClient elements without a user group silently visible to all groups | yes: no report entry | `quad_project` report `access_defaults`, a generator problem; object rights (USER_KO masks) inventoried and comparable after compilation: `recon_checks.py rights ORIGINAL EXPORT` | `recon_checks --self-test`: widened rights found |
| 8 | Unverified firmware and record layout used without a remark | yes | `check_version`: firmware (VERSION.DAT) and field counts against the verified Expert 4.4 profile. An unverified version stops the generator unless `--allow-unverified-version`. Mappings seen only once (internet access mode) are listed in `assumptions` | unverified firmware; other record layout |
| 9 | No reconstruction stages | yes | report `stages`: generated, expert_checked, compiled, audited, functionally_verified. A stage passes only after the earlier ones; a failure resets the later ones. `recon_checks.py stage` records them. functionally_verified is never set by a tool | stage order and reset |
| 10 | An export counted as complete on a stable file size | yes: no structural check existed | `recon_checks.verify_hst` (outer ZIP, info.dat with HS1/HS2 = MD5 of hs.dat, nested ZIP with stamm.dat and version.dat). `expert_env.export_hst` renames a failing file to `*.incomplete` and stops | truncated HST, hash mismatch, missing stamm.dat |
| 11 | No inventory of companion files and assets | yes | report `assets`: template files kept, files written, input files Expert writes again on export, input files not in the project | missing original asset inventoried |
| 12 | Tool 03 not in CI | yes | `prg_to_hs3.py`, `recon_checks.py` and `expert_env.py` self-tests in `tests/run_all.py` | 10/10 suites, Python 3.8 and 3.13 |
| 13 | Expert left running after a failed export | yes: stubbed UI, "transfer did not start" | `try/finally` around every Expert session; `main` stops Expert after `new`, `export` and `check`, also after an error | `expert_env --self-test` |
| 14 | `learn_mapping.py` output presented as a profile | yes: no status, docstring "nothing in it is specific to one project" | every rule and the file carry `status: hypothesis` and their evidence; docstring corrected; the generator does not read profiles | review |
| 15 | Documentation mixed the private result with generic claims | review | README split into "private result", "measured on reference inputs" and "not claimed" | review |

### 1. Input integrity and diagnostics

Before this pass, `load_input` returned only records and files. A PRG.DAT whose header MD5 did not match, or whose embedded files failed their MD5, was reconstructed as if it were sound. Decoder diagnostics (duplicate IDs, dangling references, malformed bindings) did not reach the report either.

Now:
- `load_source()` returns the source summary next to the records:
  - from `prg_decode.decode` for a PRG.DAT;
  - from `projection.json` for a decoded folder;
  - from `hst_audit.load_source` for an HST.
- A folder without `projection.json` is reported as "integrity cannot be confirmed".
- `load_input` keeps its interface for the other tools.

On the vendor sample project the report now shows 25 `malformed_binding` diagnostics. They were there before, but unreported.

### 2. System objects

The template's native system objects (`System\…`, IDs below 1000) are used for the first runtime objects instead of duplicates. This is the V5 rule "remove duplicated native system roles". A position and datatype match alone could take a user object for a system object.

The match now also requires:
- equal value fields 4–8;
- a consistent role: a runtime object in a status slot (4005) must be a template object with a slot (10002).

The reverse direction is not required. Not every source slot is compiled: the ISDN-lock slot is in 10002 but absent from 4005 in every reference input.

Measured:
- the user's installation and its exports match all 46 system objects;
- the vendor sample project and its round trip match 36, as before. The report now names the first mismatch: object 41, a datatype difference.

### 3–5. IDs, references and placeholders

The generator writes one ID space: objects, lists, logic, archives, users and IP requests. `validate_ids` checks:
- duplicate own IDs over 15 record types;
- 28 reference fields (27 fixed fields plus the copied object of a command), for example list entry → list, logic connection → block or box, command → entry and object, and IP segment → request.

The table is derived from the generator's own output formats. On the four reference inputs the check found no problem. Its first version had one wrong field (22701 field 1 instead of field 2): the regression run on the real inputs refused the generation, and the field was corrected.

Placeholders are internal objects for QuadClient links to objects that the compiled program never contained. Such links did not work in the original either. They are now:
- a policy: `create` (default; QuadConfig refuses unconnected slots) or `omit`;
- listed in `placeholders`;
- no longer counted in `reconstructed.objects`. The user's installation shows 682 recovered objects plus 3 placeholders; v0.1.0 reported 685.

### 6. Logic modules

Done in the preparation of this pass (commit `6d1240e`, after `efb9af8`). The definition of every module the runtime uses is compared with the local installation's modules; see [step 03](../03-reconstruction/README.md#logic-modules-and-expert-versions-logic_librarypy).

A module missing from the installation is rebuilt as `hs_logic/<id>_Recovered_<id>.hsl`. It is now reported with `status: candidate`. The control experiment was inconclusive: Expert also refused the project when the original HSL file was in place. So no rebuilt module has been confirmed by a controlled recompilation yet.

### 7. QuadClient rights

User rights are independent of function connectivity. A device can be fully connected and still be visible to the wrong users.

Two checks:
- **Before compilation.** Elements whose compiled project names no user group get QuadConfig's default of all groups. They are listed in `quadclient.access_defaults`.
- **After compilation.** `recon_checks.py rights ORIGINAL EXPORT` compares the USER_KO read/write masks per QuadClient object and reports changed and widened rights.

On the user's installation the export keeps all 237 rights, 6 of them restricted, and widens none.

### 8. Versions

The record mappings were measured on Expert 4.4 (firmware 145) only. `check_version` uses `versions.detect`:
- **Firmware named in VERSION.DAT that is not verified:** the generator stops, unless `--allow-unverified-version`.
- **No firmware named:** the field counts decide.
- **Record type not in the reference projects:** listed as an assumption. It is not proof of another version.
- **Verified firmware with a field-count difference:** reported, not refused.

The regression run showed that the reference layout was incomplete. Record 8117 has 6 or 7 fields in the vendor sample project compiled by Expert 4.4, and `LAYOUT_44` now allows both.

### 9–10. Stages and HST structure

`report.stages` records how far a reconstruction has come. Only `generated` is set by the generator. The others are recorded with evidence, for example:

```
python3 recon_checks.py stage report.json expert_checked passed --evidence "expert_env check: 0 errors"
python3 recon_checks.py verify-hst NAME.hst
python3 recon_checks.py stage report.json compiled passed --evidence "verify-hst: structure ok"
```

Before this pass, an export counted as complete when the file size stopped changing. Now `expert_env.export_hst` also requires `verify_hst` to pass:
- if the size keeps changing for 10 minutes, or the structure fails, the file is renamed to `*.incomplete` and the command fails;
- every Expert export at hand passes: four reference exports and one PRG.DAT → HST package;
- a truncated copy fails.

### 11. Assets

The report separates:
- template files kept;
- files written by the generator;
- input files that Expert writes again on every export: the QuadClient runtime, Expert's own runtime visualisations `OPT/HS?V-*`, and the compiled files at the root;
- input files the project lacks: original assets that were not reconstructed.

On the four reference inputs the last list is empty. Whether Expert really writes the export files again is confirmed by the audit stage, not by the generator.

### 12–13. Compile environment

Expert now stops on every path, also after an error or an interruption. What was reviewed and not changed:
- **Minimal environment.** Wine runs with a minimal environment (seven variables, a separate prefix). This is checked by the self-test.
- **Host file system.** Wine maps the host file system as drive `Z:` by default, so Expert can read files outside the prefix. The export path uses that mapping. Run the environment as a user, or in a container, without access to unrelated private data. This is stated in the README.

### 14. Learned mappings

`learn_mapping.py` fits rules to one exact pair of a project and its export. Each rule is a hypothesis:
- a field that is constant in the pair, or two fields that happen to be equal, gives a rule that may not hold elsewhere;
- the output now says so per rule (`status`, `evidence`).

The generator's mappings come from controlled recompilations, not from these profiles.

## Regression on real inputs

Four inputs were used, all local and none published:
- the user's decoded PRG.DAT;
- an Expert export of its reconstruction;
- the vendor sample project;
- its round trip.

Each was generated with `efb9af8` and with this pass, with the same template, blank project and Expert installation.

| Input | HS3 body | Project folder | Report |
| --- | --- | --- | --- |
| user's PRG.DAT (decoded) | identical | identical | objects 682 + 3 placeholders (was 685); 46/46 system objects; rights 237/6 restricted; 2 assumptions |
| export of its reconstruction | identical | identical | as above |
| vendor sample project (HST) | identical | identical | 36/46 system objects, reason named; 25 decoder diagnostics; 1 record type outside the reference layout |
| its round trip | identical | identical | 36/46, 22 decoder diagnostics |

The reproduction script ran on both trees:
- on `efb9af8`: 12 of 12 cases defective;
- on this pass: 12 of 12 correct.

## Test results

New self-tests:

| Suite | Tests |
| --- | --- |
| `prg_to_hs3.py` | 17 |
| `recon_checks.py` | 22 |
| `expert_env.py` (offline, UI stubbed) | 4 |

The existing suites are unchanged and pass.

```text
$ python tests/run_all.py
PASS 01 extraction --self-test
PASS 02 decoding --self-test
PASS 03 reconstruction (HST container) --self-test
PASS 03 reconstruction (logic modules) --self-test
PASS 03 reconstruction (generator) --self-test
PASS 03 reconstruction (checks and stages) --self-test
PASS 03 reconstruction (compile environment, offline) --self-test
PASS 04 validation --self-test
PASS logic_isomorphism_check (same circuit)
PASS logic_isomorphism_check (changed flag)
10/10 passed
```

The suites ran locally with Python 3.8.20 and 3.13.

## Not done in this pass

- No rebuilt HSL module has been confirmed by a controlled recompilation (finding 6).
- Command types 5, 6 and 9 of logic command lists are not mapped: Expert's transfer dialog did not open in the oracle runs.
- The `functionally_verified` stage needs the owner's test on the installation. No tool sets it.
