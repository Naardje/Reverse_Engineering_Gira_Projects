# What an Expert 4.13 runtime keeps of the source project — 2026-12-06

[Back to project overview](../README.md)

A program download made by Expert 4.4 holds no names and no source IDs: Expert compiles them away. Expert 4.13 keeps much of both. This note records what was **observed**, on which data, and what the tools do with it. It deliberately prefers observed fields to semantic guesses.

## Data

- **Projects:**
  - the vendor sample of Expert 4.13 (native, 313 objects, 157 logic blocks);
  - the vendor sample of Expert 4.4 converted with [step 06](../06-conversion/) (302 objects, 117 logic blocks).
- **Method:** both exported by Expert 4.13 (build 4.13.0.250731) under Wine, and each runtime record compared with the `.hs4` source it was compiled from. For each family: the extra fields that 4.13 writes, whether their number is the ID of a source record of the expected type, and whether the name is found in that source record.
- **Scope:** HST files only. A PRG.DAT downloaded from a device with firmware 4.13 was not available. The HST holds the same runtime records that a transfer sends ([round-trip notes](../04-validation/ROUNDTRIP.md)), but that has not been confirmed for 4.13 on a device.

## Observed

Most families gain the same four fields: `source ID|""|"name"|""`.

| Runtime | Content | Fields 4.4 → 4.13 | Source ID (field) | Source type | Matches (native / converted) | Name |
| --- | --- | --- | --- | --- | --- | --- |
| 4000 | communication object | 22 → 26 | 22 | 11001 | 313/313, 302/302 | field 15, without its folder; tags in fields 14 and 16 |
| 6001 | logic block | 5 → 6 | 5 | 20101 | 157/157, 117/117 (module matches 117/117) | not kept |
| 1040 | camera | 14 → 22 | 14 | 15000 | 3/3, 4/4 | field 16 |
| 8024 | camera archive | 10 → 17 | 10 | 16100 | 1/1, 2/2 | field 12 |
| 4100 | data archive | 6 → 13 | 6 | 16200 | 12/12, 3/3 | field 8 |
| 4121 | message archive | 4 → 11 | 4 | 16300 | 2/2, 1/1 | field 6 |
| 4010 | list | 3 → 10 | 3 | 19002 (name in 19001 of the same ID) | 5/5, 22/22 | field 5 |
| 1072 | calendar (source 14020) | 3 → 10 | 3 | 14020 | 1/1, 1/1 | field 5 |
| 8115 | command list | 4 → 12 | 4 | 14030 | 1/1, 1/1 | field 6 |
| 4101 | data archive entry | 7 → 8 | — | — | — | field 7 (entry name) |

**Numbering rule.** In both versions Expert numbers the runtime objects 1, 2, 3, … in the order of their source IDs:
- **4.4:** 186 of 186 objects that the QuadClient register `TRANS_KO` maps agree with the rank of their source ID in the `.hs3`;
- **4.13:** 302 of 302 (converted) and 313 of 313 (native) agree with field 22.

So an object that one version adds or drops shifts every runtime ID after it.

Families with extra fields that are not source IDs: 4005 (one more status slot), 8005 (users), 8007, 8012, 8022, 8036, 8037, 8038, 8116. Their meaning was not studied here.

## What the tools use

- **Step 03** uses the object fields: the name (as `Recovered …\<name>`) and the source ID (kept as the new object's ID), as before this study.
- **Step 04 `--migration`** compares across versions by source ID: field 22 where present, otherwise the rank rule with the source project, otherwise `TRANS_KO` ([migration.py](../04-validation/migration.py)). It sets the 4.13 extra field of 6001 aside as version-specific.

**Not used yet.** Step 03 does not yet take the source IDs and names of logic blocks, cameras, archives, lists, calendars and command lists from a 4.13 runtime. Where a QuadClient register names them (`TRANS_ARCH`, `TRANS_MSG`, `TRANS_CAMARCH`, `TRANS_SEQUENZ`), it keeps those IDs, as for 4.4. Using the 4.13 fields would give back observed names instead of generated ones. That is the next step for 4.13 input.

## Not established

- Whether a device with firmware 4.13 transfers the same fields in its PRG.DAT.
- What 4.13 writes for families that neither sample holds.
- Whether the name fields are cut at a fixed length (the longest object name seen had 47 characters).
