# Second corrective maintenance pass (v0.3.0)

[Back to project overview](../README.md) · [First pass (v0.2.0)](maintenance-v0.2.0.md)

An independent re-audit reviewed commit `68248052ac16a59e1305a669d633f03bb01fe901` (tools v0.2.0). This pass follows it. The architecture and every existing regression test of v0.2.0 are kept.

Each code finding was first reproduced against the v0.2.0 code with a synthetic input, then fixed and covered by a new regression test. All fixtures are synthetic. No installation data was used. No HomeServer was contacted. The validated installation was not touched.

## Code findings

| # | Finding | Reproduced on v0.2.0 | Fix | Tool |
| --- | --- | --- | --- | --- |
| 1 | 6001 instance-key differences in the JSON only; `--strict` exited 0 | yes: key change, `findings` empty, exit 0 | `unjudged_findings`; `--strict` exits 3 for them, `--ignore-unjudged` | 04 |
| 2 | DTD/entity check depends on the encoding | yes: a UTF-16 document with a DTD was parsed and its entity expanded | expat reports DOCTYPE/entity declarations after decoding | 02, 01 |
| 3 | Size limit checked only after `read_bytes()` | yes (code) | `read_input()`: size before reading, read capped at limit + 1 | 02, 04 |
| 4 | Function place = room caption only | yes: two "Kitchen" rooms on different floors were one place | complete floor/room path | 04 |
| 5 | Duplicate members in the outer HST ZIP | yes: the later of two `hs.dat` members was used silently | refused; exact duplicates in `hs.dat` too | 04 |
| 6 | Malformed non-comment `stamm.dat` lines dropped | yes: 2 lines vanished without a problem | `stamm_line_not_a_record` problem → finding | 04 |
| 7a | Extractor accepts 96 MiB, decoder 64 MiB | yes | decoder limit 96 MiB, checked by a test | 02 |
| 7b | Non-atomic output | yes: JSON and records written, then the run failed on an unsafe name | temporary file + link; staged folders; names checked first | 01, 02, 04 |
| 7c | Group addresses not range-checked | yes: `99/99/999` accepted | KNX ranges 0–31/0–7/0–255 reported | 02 |
| 7d | Windows reserved names only partly refused | yes: `NUL.PNG`, `COM1.X`, `a<b`, `A.`, `CONIN$` accepted | full Windows rules for every component | 02 |
| 8 | Python 3.9 CI job fails on Ubuntu 26.04 | already fixed in `22d0990` | 3.9 runs on Ubuntu 22.04; run 47472709120 green | CI |

### 1. Unjudged instance keys and strict mode

The audit compares 6001 field 3 (the instance key of imported modules) but does not judge it, because its effect is unknown (see [AUDIT.md](../04-validation/AUDIT.md)). In v0.2.0 the key differences were in `logic.instance_key_differences` only. They were not in `findings`, and `--strict` exited 0. The README promised "status 2 when anything differs", which did not hold.

The report now has `unjudged_findings` next to `findings`. It contains the key-difference count and, when the circuits differ, each field-3 entry of `field_differences` (marked "not judged"). Those entries were moved out of `findings`, so `findings` holds judged differences only. Exit codes under `--strict`:

- 2: at least one judged difference;
- 3: only unjudged differences;
- 0: nothing differs.

`--ignore-unjudged` turns 3 into 0. Without `--strict` the status stays 0, as before.

The guarantee is now stated as: every difference the audit can see is in one of the two lists, and `--strict` fails on both unless told otherwise.

**Compatibility.** Scripts that use `--strict` on the validated project (four key differences) now get 3 instead of 0. This is intended. Add `--ignore-unjudged` once the keys are accepted. Report keys were only added.

**Test:** `test_unjudged_instance_keys_and_strict_exit_codes`. `logic_isomorphism_check.py` prints the key count separately; it never affects its verdict or exit status.

### 2. DTD and entity refusal independent of encoding

`parse_xml` searched the raw bytes for `<!DOCTYPE` and `<!ENTITY`. A UTF-16 document stores them as `<\0!\0D\0...`, so the search missed them. ElementTree then parsed the document and expanded an internal entity. Step 01's `parse_init` had the same check.

**Fix.** Before any tree is built, both tools run expat with handlers that refuse a DOCTYPE, entity declarations, unparsed entities and external references. Expat reports these after decoding, so the check holds for every encoding it accepts. The byte search is kept as a fast first check. The decoder's element limit is counted in the same pass.

**Tests:**

- `test_xml_dtd_refused_in_any_encoding` (decoder): UTF-16, UTF-16 LE/BE with BOM, UTF-8 with BOM, ISO-8859-1; a valid UTF-16 project is still read;
- `test_dtd_refused_in_any_encoding` (extractor).

### 3. Input size before reading

Both CLIs read the whole input with `read_bytes()` and checked the size afterwards. A wrong path to a huge file was therefore loaded completely before the refusal.

**Fix.** `prg_decode.read_input(path, limit)` refuses by `fstat` size before reading, then reads at most limit + 1 bytes. That also bounds pipes and files that grow while being read. It is used by `prg_decode.py`, `hst_audit.py` and `logic_isomorphism_check.py`.

**Tests:**

- `test_input_size_is_checked_before_and_while_reading`;
- `test_cli_input_size_limit` (audit).

### 4. Function place with the complete floor/room hierarchy

v0.2.0 identified a navigation place by the room caption. Moving a function from "Kitchen" on one floor to "Kitchen" on another floor did not change its identity.

**Fix.** A place is now `('room', (floor caption, ..., room caption))`, built from the `parent` chain of rooms and floors. Cycles and missing parents are marked (`<cycle>`, `<missing parent>`), and the depth is bounded at 32. Function-group places stay `('group', title)`.

**Test:** `test_function_place_includes_floor`. It also checks that the unchanged project still matches and that cycles and gaps are marked.

### 5. Duplicate members in the HST archive

The outer ZIP was indexed with `{name: info}`, so the last of two members with the same name won without notice. A reader that takes the first one would see a different project.

**Fix.** Duplicate names in the outer ZIP are refused with an error. Exact duplicate names inside `hs.dat` are refused as well. Duplicates that only appear after path normalisation remain a reported problem, as before.

**Test:** `test_duplicate_archive_members_refused`.

### 6. Non-record lines in `stamm.dat`

`read_hst` kept only lines that start with a digit. Every other line disappeared before any diagnostic ran: a record with a leading space, a damaged line, unexpected text.

**Fix.** Blank lines and `#` comments (also indented) are skipped as before. Any other non-record line becomes a `stamm_line_not_a_record` problem with its line number, and through the audit's diagnostics a finding. The line content is not copied, because it may be private. Such lines are still not compared as records.

**Test:** `test_stamm_lines_that_are_not_records_are_reported`.

### 7. Remaining review items

- **7a. Size limits.** The extractor accepts a `prg.dat` of up to 96 MiB (`MAX_PROGRAM`), but the decoder refused anything over 64 MiB. The decoder limit is now 96 MiB. Decompression and the cumulative limits are unchanged. A test reads the extractor's constant and compares the two: `test_input_limit_matches_extractor`.
- **7b. Atomic output.** All three tools wrote outputs in place, so a failure part-way left partial files. With `--extract`, the JSON and records were already written before an unsafe name stopped the run.
  - `write_new` now writes a hidden temporary file, fsyncs it, and hard-links it to the final name. The link fails if the name exists, so nothing is ever overwritten. Without hard-link support it falls back to an exclusive placeholder that is then replaced.
  - Extraction and `--auto` fill a hidden staging folder and rename it at the end.
  - The decoder checks every embedded name before it writes anything.
  - The extractor writes `prg.dat`, `version.dat`, `prot.dat` and `manifest.json` the same way.

  Tests: `test_no_partial_output_on_failure`, `test_write_new_is_atomic_and_never_overwrites`, `test_save_files_atomic_and_no_overwrite` (extractor).
- **7c. Group addresses.** The regex accepted any `d/d/d` up to 99/99/999. The decoder now checks the KNX three-level ranges: main 0–31, middle 0–7, sub 0–255.
  - An out-of-range object or alias address is kept as written and reported as `unexpected_group_address`.
  - An alias that does not even match the pattern is still `malformed_alias`.

  Test: `test_group_address_ranges`.
- **7d. Windows file names.** Only the first path component was checked, and only for exact `CON/PRN/AUX/NUL/COMn/LPTn`. Every component is now checked for:
  - reserved device names, with or without an extension and in any case (including `COM¹²³`, `LPT¹²³`, `CONIN$`, `CONOUT$`);
  - the characters `<>:"|?*` and control characters;
  - a trailing dot or space;
  - more than 255 characters.

  Names such as `CONSOLE.TXT`, `NULL` and `COM10` remain allowed. Test: `test_windows_reserved_names_refused_for_extraction`.

### 8. CI

The re-audit saw the failed Python 3.9 job of the first v0.2.0 run. Python 3.9 has no build for Ubuntu 26.04, which `ubuntu-latest` now is; no tool test failed. This was fixed in commit `22d0990` by running 3.8 and 3.9 on `ubuntu-22.04`. Run 47472709120 then passed all 14 jobs. No further change was needed.

## Documentation

- **Strict mode and unjudged differences:** documented in the [step 04 README](../04-validation/README.md#judged-and-unjudged-differences), with an exit-status table and the correction of the earlier guarantee, and in [AUDIT.md](../04-validation/AUDIT.md).
- **Stand-alone logic check:** its exact scope is in the [step 04 README](../04-validation/README.md#scope-of-the-stand-alone-logic-check) and in the script's docstring. It covers 6001/6003/6004/6005 only; module definitions, objects, QuadClient and everything else are not checked.
- **Superseded research findings** are labelled where they appear:
  - ROUNDTRIP.md: the V1–V6 state and the acceptance levels;
  - WINDOWS-COMPILER.md: navigation, and the Addon Import modal;
  - ADDON-DIAGNOSTICS.md: the pending trace;
  - QUADCONFIG-TEMPLATES.md and the reconstruction FORMAT-NOTES: the cause of the modal;
  - the research-log header: "no reconstructed project deployed";
  - the decoding FORMAT-NOTES: directory groups 1 and 3.
- **Root README and step 03:** both now state the private reconstruction and its confirmation on the device. They keep the distinction that no public reconstruction implementation exists.
- **Decoding FORMAT-NOTES:** the remaining stale statements were corrected (any number of directory groups, 6001 field 3, group-address ranges, records withheld by redaction).
- **New [tool reference](reference.md):** exit codes of every tool, output files, backup types, compatibility with CI evidence, and troubleshooting.
- **Step 01, 02 and 04 READMEs:** test counts, exit codes, atomic output and limits updated.

## Accepted limitations

These were reviewed and deliberately left as they are:

- **Atomic writes.** On a file system without hard links there is a short window in which the final name exists as an empty placeholder. A killed run can leave a hidden `.partial` file or folder; it never replaces or truncates an existing file.
- **Windows paths.** The total path length (260 characters without long-path support) is not checked, because it depends on the target folder. Windows then refuses the write with an error; nothing is overwritten.
- **Group addresses.** Only three-level group addresses are accepted. Two-level or free-format addresses, if a firmware ever writes them, would be reported as problems rather than interpreted.
- **Non-record `stamm.dat` lines** are reported, not compared, because their meaning is unknown.
- **Navigation places use captions.** Renaming a room or floor changes the place of every function in it. Such a rename is reported as changed functions, alongside the navigation difference.
- **Unjudged differences.** For now this category holds only the 6001 instance key. When the circuits differ, keys are listed only for instances with the same number on both sides.
- **The decoder still exits 0 on data problems.** Its problems are diagnostics, not a comparison. Use the audit with `--strict` to fail a pipeline.
- **The Windows `.bat` launchers** were not run in CI, because they wait for input. *Superseded:* see [Launcher fix](#launcher-fix-after-v030).
- **Real-data verification.** v0.3.0, like v0.2.0, has been tested on synthetic fixtures only.

## Test results

New tests: 2 in the extractor (11 in total), 7 in the decoder (32), 5 in the audit (29). All v0.2.0 tests are unchanged and pass.

Local run (Linux container, Python 3.11, 3.12 and 3.13, same result):

```text
$ python tests/run_all.py
PASS 01 extraction --self-test      Ran 11 tests
PASS 02 decoding --self-test        Ran 32 tests
PASS 04 validation --self-test      Ran 29 tests
PASS logic_isomorphism_check (same circuit)
PASS logic_isomorphism_check (changed flag)
5/5 passed
```

GitHub Actions run [47473835584](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/actions/runs/47473835584) on commit `8dcc79c` passed all 14 jobs:

| Runner | Python | Result |
| --- | --- | --- |
| `ubuntu-22.04` | 3.8, 3.9 | passed |
| `ubuntu-latest` (Ubuntu 26.04) | 3.10, 3.11, 3.12, 3.13, 3.14 | passed |
| `windows-latest` | 3.8, 3.9, 3.10, 3.11, 3.12, 3.13, 3.14 | passed |

For example, the Windows / Python 3.8.10 job log shows 11, 32 and 29 tests passing and 5/5 suites.

## Launcher fix after v0.3.0

Running `PRG-Decode.bat` on a Windows runner, against a real 4.4 PRG.DAT in a private repository, showed a defect in both launchers:

- When a launcher is started by a relative path (`call "02-decoding\PRG-Decode.bat" ...` from a terminal or script), cmd evaluates `%~dp0` again after `cd /d "%~dp0"`.
- The launcher then looked for its script under a doubled folder and stopped with "Self-test failed".
- A relative input path given to `PRG-Decode.bat` broke the same way.
- Drag and drop, and double-clicking, pass absolute paths and were not affected.

Fix: each launcher stores its folder, and `PRG-Decode.bat` stores the input as a full path, before changing directory.

Regression test: `tests/check_launchers.py` runs on the Windows CI jobs. It starts both launchers by a relative path with no input:

- `PRG-Decode.bat` gets a synthetic file that is not a PRG.DAT, given by a relative path in a folder with a space. Expected: the self-test passes, the decoder reports the error, exit 1, nothing written.
- `HS-Transfer-ReadOnly.bat` gets end-of-input at its first question. Expected: the self-test passes, the launcher stops, exit 1, no folder created.

The launchers use their own Python (`py -3`, else `python`), so this step tests the newest Python on the runner, not the matrix version.

CI run [47475654378](https://github.com/Naardje/Reverse_Engineering_Gira_Projects/actions/runs/47475654378) (commit `776952d`) passed all 14 jobs, and the launcher check passed on all 7 Windows jobs.

The private Windows run with the fixed launchers then passed. Setup:

- GitHub Actions `windows-latest`, in the private repository, so the installation data stays private;
- the tools pinned to commit `776952d`, and Python 3.12 for the audit step;
- the launchers started with `call` from cmd, with no input, and a working folder with spaces (`C:\bat test\input folder`);
- no secrets, no uploaded artifacts and no device contact; the log shows only exit codes, counts and finding lines.

Results:

- `PRG-Decode.bat` decoded the real PRG.DAT with 0 problems and all embedded files extracted.
- `--redact` left no record of a sensitive type unredacted.
- `HS-Transfer-ReadOnly.bat` passed its self-test and stopped before any network code.
- `hst_audit.py --strict` reproduced exactly the accepted findings for the transferred HST.

| Step | Expected | Result |
| --- | --- | --- |
| `PRG-Decode.bat` without an argument | exit 1 | exit 1 |
| `PRG-Decode.bat prg.dat` | self-test OK, one output folder, exit 0 | 32 tests OK; 0 problems; every embedded file extracted with a matching MD5; no `.partial` left; exit 0 |
| `prg_decode.py --redact` | warning; no sensitive record left | warning printed; 0 unredacted lines of the sensitive types, including 8220; 0 QuadClient users with a name or password |
| `HS-Transfer-ReadOnly.bat` without input | self-test OK, stop, exit 1 | 11 tests OK; stopped at the first question; no recovery folder; exit 1 |
| `hst_audit.py --strict` | exit 2; findings equal the accepted list | exit 2; 14 of 14 findings equal; 0 unjudged |

Before the fix, the same private run failed at the decode step (exit 1, "Self-test failed", no output). That is how the defect was found.

