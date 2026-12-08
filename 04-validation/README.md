# Step 04 — Offline HST audit

[Back to project overview](../README.md)

Without the command line: tab **4 · Compare** under *Advanced tools* of the optional [recovery window](../gui/README.md) runs this step. The guided recovery audits the HST you saved in Expert with it too, through step 03.

Goal: check whether a reconstructed project matches the available source data before anything is transferred, and document omissions and uncertainties. Offline validation only. Nothing is uploaded to a HomeServer; transferring a checked HST is [step 05](../05-transfer/).

## HST audit v0.3.0

**Experimental.** Compares an HST exported by Gira Expert with a reference, which is either:
- the program download of the original device (`PRG.DAT`, see [step 01](../01-extraction/)), or
- another HST, for example the previous version of your reconstruction.

It implements the method in [AUDIT.md](AUDIT.md).

Both HST layouts are read:
- the nested layout of Expert 4.4: `info.dat` plus `hs.dat`;
- the flat layout of Expert 4.13: `project/…` members, each with a `.hash` file holding its SHA-256, and the password records in separate files.

A hash that does not match its file, or a hash without a file, is a finding. Only Expert 4.4 inputs have been compared against a device.

Requires Python 3.8 or newer (standard library only) and `prg_decode.py` from [step 02](../02-decoding/). Keep the repository layout, or put both files in one folder.

```sh
python3 hst_audit.py --self-test
python3 hst_audit.py export.hst prg.dat -o audit.json
python3 hst_audit.py new.hst previous.hst --strict
python3 hst_audit.py new.hst prg.dat --strict --ignore-unjudged
python3 hst_audit.py --migration export413.hst export44.hst --reference-source PROJECT.hs3   # across versions
```

The console lists every difference category, for example:

```text
logic: isomorphic
2 difference(s):
  - record type 8999: 3/0 lines; 3 only in reference, 0 only in export
  - QuadClient register tags: 120 -> 124
1 unjudged difference(s) (reported, effect unknown):
  - logic: 4 instance key difference(s) (6001 field 3) under the matching; reported, not judged; see logic.instance_key_differences
```

`audit.json` holds the details. Every list of examples is limited to 200 entries; the matching `*_count` field and the findings always give the real total. The report file must not exist yet; it is written atomically.

### Judged and unjudged differences

- **Judged** differences (report key `findings`) are differences whose meaning is known well enough to call them a change.
- **Unjudged** differences (report key `unjudged_findings`) are reported, but their effect on the device is not known, so the audit does not decide whether they matter. At present this is 6001 field 3, the instance key of imported logic modules. It does not follow Expert's renumbering, and in the audited installation four keys differed without any observed effect (see [AUDIT.md](AUDIT.md)). Review each one yourself.

Nothing that differs is silently ignored: every difference the audit can see is in one of the two lists. Matching structures are still not proof of runtime equivalence; see the limitations below.

### Across Expert versions: `--migration` ([migration.py](migration.py))

The default mode is strict. It compares runtime IDs and expects both sides to come from the same Expert version. Between versions the runtime IDs move: Expert numbers runtime objects in the order of their records in the source project file (not by source ID), so every object that one version adds or drops shifts the numbers after it. A converted project ([step 06](../06-conversion/)) then shows hundreds of differences in strict mode, although nothing changed.

`--migration` compares by the **source object ID** instead. It takes that ID per side from:
1. runtime field 4000.22, which Expert 4.13 writes;
2. the source project (`--reference-source P.hs3`, `--export-source P.hs4`): runtime ID = position of the object in the project file, internal objects (`11001`) and bus objects (`11002`) counted together;
3. the QuadClient register `TRANS_KO`;
4. between two known IDs, the order rule when the other side's source IDs fit the gap exactly (marked *inferred*).

An object without a source ID is listed and never matched by its runtime ID. QuadConfig's own objects (IDs from 1000000000) are counted per side, not matched one by one: each QuadConfig version generates and numbers them itself. In the logic and the QuadClient connections they count as one kind of object. The rules are observed on the vendor samples of Expert 4.4 and 4.13 ([retention study](../docs/expert-4.13-runtime-retention.md)), not documented by Gira.

By source ID it compares:
- object fields and group addresses;
- aliases;
- the logic as a circuit, with object references replaced by source IDs;
- the user's command lists;
- the QuadClient (by source tags, as in strict mode), and its functionality across template versions: every connection of the reference (function, slot, object, with internal objects named by source ID) must be in the export, and parameter values are compared with yes/no equal to 1/0;
- the system objects (source ID below 1000);
- the network settings (`8007`: address, netmask, gateway, DNS, HTTP port) and the device portal (`4047`) by content. DHCP in the export where the reference has a fixed address is a finding.

These are reported as **version-specific**, so they are unjudged rather than findings:
- a field that every compared object changes the same way, such as the 4.13 name and source-ID fields;
- an extra trailing field that one version writes, such as 6001 field 5 in 4.13;
- record types present on one side only;
- system objects that one version adds or drops;
- Expert's own web-server files (8001);
- command lists that QuadConfig generates;
- logic module definitions that differ, because each version compiles its own built-in modules;
- QuadClient parameters that only one side's template version has (none of that side's functions of the template sets them), such as the PIN and button parameters new in 4.13.

```sh
python3 hst_audit.py --migration export413.hst export44.hst --reference-source PROJECT.hs3 -o migration.json
python3 hst_audit.py --migration export413.hst export44.hst --reference-source PROJECT.hs3 --export-quad QUAD -o migration.json
```

`--export-quad` gives the `quad` folder of the export's Expert. With it, a reference value that the export compiles empty because the function's own settings hide that parameter in the newer template is reported as *unused*, not as a finding. A connection only in the export is version-specific when two things hold: its slot is one the reference's template version does not use, and QuadConfig links it to one of its own objects.

Measured on the Expert 4.4 vendor sample against its step-06 conversion exported by Expert 4.13:

| Mode | Judged differences | Logic |
| --- | --- | --- |
| strict | 244 | different |
| `--migration`, without the source project | 2. 36 objects without a source ID are listed; 70 IDs were inferred. | different for 11 blocks linked to those objects |
| `--migration --reference-source` | 1: QuadClient present on one side only (its part was set aside in that 4.13 export) | **isomorphic** (117 blocks, 78 links) |
| same, 4.13 export with the QuadClient compiled, against Expert 4.4's export | none: 292 objects equal, 56 QuadClient functions with 199 of 199 connections | **isomorphic** |

On a project rebuilt from a real program download (682 objects, 79 QuadClient functions), with `--export-quad`, no judged difference remained and the logic is isomorphic (38 blocks). Before step 06's fix, the network settings were a finding: DHCP and no device portal.

The strict mode is unchanged and stays the check for the same Expert version. Exit status as above: with `--strict`, 2 for findings and 3 for unjudged differences, which include objects without a source ID.

### Exit status

| Status | Meaning |
| --- | --- |
| 0 | Audit done. Without `--strict`, always 0, whatever was found. With `--strict`: no judged difference, and no unjudged one (or `--ignore-unjudged` was given). |
| 1 | Error: unreadable or oversized input, invalid or ambiguous archive (for example duplicate member names), an existing report file, or a failed self-test. |
| 2 | `--strict` and at least one judged difference. Also used by argparse for wrong usage. |
| 3 | `--strict`, no judged difference, but at least one unjudged difference. `--ignore-unjudged` turns this into 0. |

Before v0.3.0, `--strict` exited 0 when only instance keys differed, although they were in the report. The documented guarantee "exits 2 when anything differs" did not hold for them.

### What is compared

| Part | How |
| --- | --- |
| Runtime records | Per type, as multisets. Expert's comments and trailing spaces are ignored; a `#` inside quotes is kept. The export timestamp (1005) is marked as generated. Logic formulas (5012) are also compared in their order within each module. Lines of credential and network records (see the decoder's redaction list) are counted, not copied into the report. |
| Objects (4000) | By ID, field by field, and by group address. Duplicate object IDs are reported; the comparison by ID uses the first occurrence, as the decoder does. |
| Aliases (4002) | As (owner group address, alias group address). |
| Logic (6001–6005) | As a circuit, independent of Expert's renumbering, with every field of every record. The result is `isomorphic`, `different` (with the instances, the bindings and one entry per differing field) or `undetermined` (also when an instance ID is declared twice). 6001 field 3 is an unjudged difference (see above). |
| QuadClient | Functions matched by name, template, connections (resolved to group addresses), parameters and navigation place, independent of function numbering. A place is the complete floor/room path (two rooms with one caption on different floors are different places) or a function-group title. Also compared: connections and parameters per function name, registers, and navigation (menu, rooms, device groups, header) by elements and by order. |
| Archive members | By content hash after path normalisation. Expected HST-only files are listed separately. |
| QuadClient users | Per user name: added, removed, or changed user group, flags or password. The file is also compared byte for byte. Passwords are compared but not written to the report. HomeServer users (8005/8006/8013) are compared as records; their lines are not written to the report. |
| Decoder diagnostics | Every problem the decoder reports for either source (duplicate IDs, dangling references, malformed registers, unparsed lines, group addresses out of range, an unreadable QuadClient project) is a finding, per kind with its count. So are `stamm.dat` lines that are neither records nor `#` comments (reported by line number only). |

### Verification

- 32 offline tests on synthetic fixtures run under `--self-test`. They cover:
  - an identical export that differs only in Expert's comments;
  - renumbered, changed and symmetric logic, plus a regression test for the defect described in AUDIT.md;
  - regression tests for the v0.2.0 corrections: duplicate object and instance IDs, decoder diagnostics, formula order, unmodelled logic fields, same-named QuadClient functions that swap connections or places, navigation order, counts beyond the example limit, and withheld credential records;
  - regression tests for the v0.3.0 corrections: unjudged instance keys and the strict exit codes, places on different floors, duplicate archive members, non-record `stamm.dat` lines, and the input size limit;
  - object, alias, record, navigation, user and archive differences;
  - path normalisation;
  - HST against HST;
  - the flat HST layout of Expert 4.13, including a wrong hash;
  - damaged archives;
  - the CLI.
- Tens of thousands of randomly corrupted inputs produced only clean error messages, never a crash.
- Against a real 4.4 installation (kept private), version 0.1.0 of the audit reproduced every known difference of two exports against the program download:
  - deliberately omitted record types;
  - a user flag;
  - the intended QuadClient fixes;
  - four 6001 keys.

  It also found one logic binding change in the second export that the earlier tooling had missed.
- Versions 0.2.0 and 0.3.0 have been tested on synthetic fixtures only. Its new checks (formula order, decoder diagnostics, function identity, navigation order, all logic fields) can report differences that 0.1.0 did not. On a real project, review each new finding before you conclude anything from it. See the maintenance records for [v0.2.0](../docs/maintenance-v0.2.0.md) and [v0.3.0](../docs/maintenance-v0.3.0.md).

### Safety and limitations

Inputs are untrusted data. The audit:
- refuses an input over 256 MiB by its size before reading it;
- reads ZIP archives in memory, refuses encrypted members and duplicate member names, and bounds member counts and sizes;
- never writes or extracts archive members;
- refuses XML with a DTD or entities.

**The report describes your own installation** (names, group addresses, structure, logic). Since v0.2.0 it no longer copies lines of user, credential and network records, but it is still not safe to publish. Keep it local. Git ignores `audit*.json` and `HST-Audit-*` folders.

Structural equality is not proof of runtime equivalence. See AUDIT.md for the confirmation on the device, and for what the device's own checksums do and do not cover.

## Research

- [Round-trip validation](ROUNDTRIP.md)
- [Windows compiler](WINDOWS-COMPILER.md)
- [QuadConfig addon diagnostics](ADDON-DIAGNOSTICS.md)
- [Auditing an HST export against a program download](AUDIT.md)
- [logic_isomorphism_check.py](logic_isomorphism_check.py): the logic comparison as a stand-alone check on two record files (see its scope below)

### Scope of the stand-alone logic check

`logic_isomorphism_check.py reference_records.txt export_stamm.txt` runs only the logic part of the audit, on two text files of records (for example `prg_decode.py --records` output and an extracted `stamm.dat`).

| Checked | Not checked (use `hst_audit.py`) |
| --- | --- |
| Records 6001, 6003, 6004 and 6005, every field, as a circuit independent of instance numbering | Module definitions 5001–5012, including formula order |
| | Whether the referenced objects exist or match (4000/4002) |
| | QuadClient, archive members, users, all other records |
| 6001 field 3 (instance key): printed, not judged | Duplicate checks outside 6001 |

Exit status: 0 isomorphic; 2 different or undetermined; 1 error (unreadable or oversized file). Instance-key differences never change the exit status. A result of 0 therefore means "same circuit of logic instances", not "same project".
