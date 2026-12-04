# Step 04 — Offline Expert validation

[Back to project overview](../README.md)

Goal: check whether a reconstructed project matches the available source data before anything is transferred, and document omissions and uncertainties. Offline validation only. Nothing is uploaded to a HomeServer.

## HST audit v0.1.0

**Experimental.** Compares an HST exported by Gira Expert with a reference, which is either:
- the program download of the original device (`PRG.DAT`, see [step 01](../01-extraction/)), or
- another HST, for example the previous version of your reconstruction.

It implements the method in [AUDIT.md](AUDIT.md).

Requires Python 3.8 or newer (standard library only) and `prg_decode.py` from [step 02](../02-decoding/). Keep the repository layout, or put both files in one folder.

```sh
python3 hst_audit.py --self-test
python3 hst_audit.py export.hst prg.dat -o audit.json
python3 hst_audit.py new.hst previous.hst --strict
```

The console lists every difference category, for example:

```text
logic: isomorphic
2 difference(s):
  - record type 8999: 3/0 lines; 3 only in reference, 0 only in export
  - QuadClient register tags: 120 -> 124
```

`audit.json` holds the details. `--strict` exits with status 2 when anything differs; use it in scripts. The report file must not exist yet.

### What is compared

| Part | How |
| --- | --- |
| Runtime records | Per type, as multisets. Expert's comments and trailing spaces are ignored; a `#` inside quotes is kept. The export timestamp (1005) is marked as generated. |
| Objects (4000) | By ID, field by field, and by group address. |
| Aliases (4002) | As (owner group address, alias group address). |
| Logic (6001–6005) | As a circuit, independent of Expert's renumbering. The result is `isomorphic`, `different` (with the instances and, where possible, the bindings that differ) or `undetermined`. 6001 field 3 is reported, not judged (see AUDIT.md). |
| QuadClient | Functions, connections (resolved to group addresses), parameters, registers and navigation (menu, rooms, device groups, header). |
| Archive members | By content hash after path normalisation. Expected HST-only files are listed separately. |
| QuadClient users | Per user name: added, removed, or changed user group, flags or password. The file is also compared byte for byte. Passwords are compared but not written to the report. HomeServer users (8005/8006/8013) are compared as records. |

### Verification

- 14 offline tests on synthetic fixtures run under `--self-test`. They cover:
  - an identical export that differs only in Expert's comments;
  - renumbered, changed and symmetric logic, plus a regression test for the defect described in AUDIT.md;
  - object, alias, record, navigation, user and archive differences;
  - path normalisation;
  - HST against HST;
  - damaged archives;
  - the CLI.
- Tens of thousands of randomly corrupted inputs produced only clean error messages, never a crash.
- Against a real 4.4 installation (kept private), the audit reproduced every known difference of two exports against the program download:
  - deliberately omitted record types;
  - a user flag;
  - the intended QuadClient fixes;
  - four 6001 keys.

  It also found one logic binding change in the second export that the earlier tooling had missed.

### Safety and limitations

Inputs are untrusted data. The audit:
- reads ZIP archives in memory, refuses encrypted members, and bounds member counts and sizes;
- never writes or extracts archive members;
- refuses XML with a DTD or entities.

**The report describes your own installation** (names, group addresses, structure, and HomeServer user records including passwords where they differ). Keep it local. Git ignores `audit*.json` and `HST-Audit-*` folders.

Structural equality is not proof of runtime equivalence. See AUDIT.md for the confirmation on the device, and for what the device's own checksums do and do not cover.

## Research

- [Round-trip validation](ROUNDTRIP.md)
- [Windows compiler](WINDOWS-COMPILER.md)
- [QuadConfig addon diagnostics](ADDON-DIAGNOSTICS.md)
- [Auditing an HST export against a program download](AUDIT.md)
- [logic_isomorphism_check.py](logic_isomorphism_check.py): the logic comparison as a stand-alone check on two record files
