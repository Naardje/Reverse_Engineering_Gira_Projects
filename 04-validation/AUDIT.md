# Auditing an Expert HST export against a program download

[Back to step 04](README.md)

This page describes how a reconstructed project's HST export was audited against the decoded program download of the original device (PRG.DAT) before a first transfer. The method is generic. No installation data is published here.

The audit found one real defect that the earlier record comparisons had missed: the QuadClient login users. That is the main reason to audit the whole archive and not only the record types that were changed.

## What to compare

An HST is a ZIP with a nested `hs.dat` ZIP. Compare every part of it, not only `stamm.dat`:

1. `stamm.dat`, every record type, as multisets of lines.
2. The logic records (6001–6005), as a circuit (see below).
3. Every archive member that also exists in the program download, by content hash.
4. The QuadClient files: `client_project.xml` (devices, connections, navigation) and `opt/quad/system/*.txt` (registers and **users**).

[hst_audit.py](hst_audit.py) implements all four comparisons.

## Pitfalls in the line comparison

- **Comments.** Expert writes section comment lines (`# ...`) into `stamm.dat`, and it appends comments to many logic-definition lines (`5002|9001|1|0      # Eingang`). The decoded program download has no comments. Its lines keep the padding spaces in front of where the comment was.
- **Trailing spaces.** A naive "strip the comment and compare" check can fail in either direction. Compare a reference line `L` with an export line `X` as equal when `X == L.rstrip()`, or when `X` starts with `L` and the remainder is whitespace followed by `#`. Do not strip `#` from records whose payload can legitimately contain it (Python code in 5012, text records).
- **Generated timestamp.** Record 1005 is the export timestamp. It always differs.

## Logic: compare the circuit, not the numbering

Expert renumbers logic block instances (6001) on every compilation, so the 6003/6004/6005 lines differ textually even when nothing changed. Treat the logic as a graph:

| Record | Meaning |
| --- | --- |
| `6001|instance|module|key|0` | block instance |
| `6003|instance|input|x|1|value` | constant input |
| `6003|instance|input|x|2|object` | input from a communication object |
| `6003|instance|input|x|3|src_instance|src_output` | input from another block's output |
| `6004|instance|output|object` | output to a communication object |
| `6005|instance|output|a|b|object|flag` | output to an object, with a send flag |

[hst_audit.py](hst_audit.py) (and the stand-alone [logic_isomorphism_check.py](logic_isomorphism_check.py), which checks only these records; see [its scope](README.md#scope-of-the-stand-alone-logic-check)) matches instances by colour refinement (module, constants, object links, inter-block links) and then verifies an exact bijection of **all** instances and records. In the audited first export, all blocks, inter-block links, constants, objects and flags matched under a renumbering.

**Correction.** Version 0.1 of `logic_isomorphism_check.py` had a defect. When a block had no counterpart (for example because one object binding changed) and had no links to other blocks, it was left out of the mapping, and the check still printed `EXACT ISOMORPHISM: True`. In a later export, one object binding of one block had changed. Version 0.1 reported this as isomorphic; the current version reports it as different and names the changed binding. Lesson: a check that only verifies the instances it could map can miss changes; require a complete mapping.

Since v0.2.0 the comparison covers every field of every logic record, including those whose meaning is not modelled (for example 6001 field 4 and any fields after the source output of a 6003 link). When the circuits differ, each differing field is listed on its own. An instance ID declared twice makes the result `undetermined`, because its bindings cannot be attributed to one block. The order of the formulas (5012) within each module is compared as well, since a module evaluates them in their written order.

One field did not follow the renumbering. For imported (HSL) modules, the third field of 6001 holds a key that differed between the original and the export (a contiguous range instead of a gapped range). It is not the order of the module definitions (5001). It is probably an editor-assigned key (for example for retentive storage). Its effect was not tested. The audit therefore reports these keys as **unjudged** differences (`unjudged_findings`). Under `--strict` they give exit status 3 unless `--ignore-unjudged` is set; see [exit status](README.md#exit-status).

## Archive members

- **Path normalisation.** The program download stores design icons and backgrounds as `D1024V/<file>`, client files as `OPT/...` and voice messages as `V0`…`V9` and `VPIN`. The HST uses `dat/ico/D1024V/<file>`, `dat/bg/D1024V/<file>`, `dat/cl/opt/...` and `dat/isdn/v<n>.isdn`. Normalise the paths (drop `dat/` and `ico/`, `bg/` or `cl/`; map `isdn/v<n>.isdn` to `V<n>`) and compare case-insensitively. With that mapping, the voice files of the audited export matched the program download byte for byte (directory group 3, see the [format notes](../02-decoding/FORMAT-NOTES.md)).
- **Extra HST-only members.** `stamm.dat`, `version.dat`, `data.bef` and `putemerg.dat` exist only in the HST. They are expected.
- **QuadClient users.** `opt/quad/system/user_stamm.txt` holds the QuadClient login users (see [format notes](../03-reconstruction/FORMAT-NOTES.md#visualisation-design-and-homeserver-users)). A reconstruction built on a neutral QuadConfig project compiled a placeholder user here, although every HomeServer user record (8005/8006/8013) matched. Only the byte comparison of this member revealed it.

## Retentive memory backup

HS Transfer's "Save retentive memory" downloads a small `.dat` file. As observed:

- a 12-byte header (including a little-endian length of the remaining data);
- 33 further bytes;
- a gzip stream (stored file name `ph`).

The decompressed payload contains embedded files with their paths, among them `PLUGINS/USERDEF/USERDEF<n>.DAT` (plug-in user configuration) and `SETTINGS/USERGROUP_<n>.XML` (QuadClient user-group settings). It also contains retentive values. Take this backup before a transfer: per the vendor documentation, it can only be restored while the same project is running.

## HS Transfer notes

The stand-alone HS Transfer program (shipped with Expert under `tools\hstransfer`) transfers an HST that Expert saved with "Save in file", without Expert being installed.

- Its documentation describes no command-line options. Scripted use therefore needs UI automation or a reimplementation of the protocol. [Step 05](../05-transfer/) is such a reimplementation for the upload; it is experimental and not yet tested against a device.
- It connects to the device's configured HTTP port. The login user must have administrator rights, and the user name and password are case-sensitive.
- Use the mode "images + data + voice messages" for a first transfer, or after design or QuadConfig changes. "Delete retentive memory" also deletes user-entered QuadClient settings.

## Confirmation on the device

After the audit, the export was transferred to the original HomeServer (firmware 4.4) with HS Transfer by its owner. The device's debug page, taken before and after the transfer, gives an independent check:

- **Stammdaten counts:** identical for every record type, except the deliberately omitted ones.
- **Logik-Liste:** the device computes one checksum per logic module definition, with an instance count. All of them were identical before and after the transfer. This confirms that module definitions and instance counts are unchanged. It does **not** confirm the bindings: after a later transfer that changed one object binding (see the correction above), all checksums were still identical. Use the structural comparison for the bindings.
- **No new errors:** Stamm-Error and Exceptions were empty after the restart. The configured time zone and internet-access mode were shown as set.
- **Retentive memory:** loaded, not cleared.
- **First functional tests:** passed.

Before the transfer, the per-module checksums could not be reproduced from file or record hashes. Comparing the device's checksums before and after a transfer is a useful check of the module definitions, but not of how blocks are wired to objects.

These results are structural comparisons plus a functional check by the owner. They are not a formal proof of runtime equivalence.
