# Offline decoding notes

Scope: observed Gira HomeServer compiled project format in a 4.4-era research fixture. This is format research, not a specification for all firmware versions.

## Container

In the observed PRG.DAT, three little-endian unsigned 32-bit integers at byte offset 17 identify the start of the indexed-data directory, the start of the record block, and the end of the file. Both trailing blocks were gzip-compressed Python pickle data. The directory was a list of four dictionaries of indexed file extents. The record block was a one-element list containing a list of record strings.

Further verified details (one fixture, all checks passed on it):

- Bytes 0–15 are the MD5 digest of everything from byte 16 to the end of the file. Byte 16 is a single value of unknown meaning; the three offsets follow at 17, so the data area starts at byte 29.
- Each directory entry maps an embedded path to `(offset, length, tag)`. The tag is the 16 raw MD5 bytes of the extent (as a latin-1 string), an underscore and the decimal length. Identical files share one extent, so several names can point at the same bytes.
- Directory group 0 held web/visualisation assets, group 1 the design background (a single entry), group 2 the `OPT/` tree (including the QuadClient files), and group 3 the voice messages `V0`…`V9` and `VPIN`. These match the HST members `dat/bg/` and `dat/isdn/*.isdn` byte for byte. (*Superseded:* an earlier version of this note called the group 3 purpose unknown.) The decoder accepts and verifies any number of groups with this entry layout.
- The blocks were written with pickle protocol 2 using only primitive opcodes (strings, integers, lists, tuples, dictionaries, memo).

Do not deserialize arbitrary pickle objects. Use a strict primitive-only opcode allowlist, forbid class construction and persistent lookups, bound file sizes, decompression size, operation count and offsets, and reject trailing bytes. Never evaluate embedded logic formulas. Verify file extents do not exceed the directory offset. Retain the original bytes and SHA-256 locally. This description is based on one source format, and other layouts must be detected rather than guessed.

## Runtime records

Field indexes in this project are zero-based, including the record code at index 0.

| Code | Observed interpretation |
|---|---|
| 4000 | Communication object; 22 fields. ID at 1, class at 2 (1 external, 2 internal in the observed fixture), type at 3, group address at 4 (three-level KNX address; the decoder reports values outside main 0–31, middle 0–7, sub 0–255), numeric parameters at 5–8. |
| 4002 | Alias: owner runtime ID, quoted target group address. |
| 5001 | Logic module metadata |
| 5002 | Input definitions |
| 5003 | Memory definitions |
| 5004 | Output definitions |
| 5012 | Logic formulas; treat as inert text |
| 6001 | Logic instance: instance ID at 1, module ID at 2, key at 3 (for imported modules an editor-assigned key that does not follow the renumbering; see [AUDIT.md](../04-validation/AUDIT.md)), further fields uninterpreted |
| 6003 | Input binding: instance, input, unknown, kind (1 constant, 2 object, 3 output of another instance), value; kind 3 adds the source output as a seventh field |
| 6004 | Output to an object: instance, output, object ID |
| 6005 | Output to an object with a send flag: instance, output, two uninterpreted fields, object ID, flag |

For 4000 the field meanings beyond those observed by controlled comparisons remain provisional. Controlled V5 recompilation identified field 19 as a retentive-memory key, not an ordinary object reference. Fields 20 and 21 matched the reference after gateway activation in V4; their independent semantics remain provisional. Keep strings, quoting and numeric precision intact. Preserve every unknown record in a raw record stream. Do not equate KNX addresses, runtime IDs, source IDs and client tags.

The client project XML, translation and rights registries are separate from the object table. Compare their identifiers locally without publishing user lists, addresses, access metadata or actual project content. Their editable reconstruction remains pending.

## Decoder output contract

Implemented by [`prg_decode.py`](prg_decode.py) as schema `gira-prg-projection` version 1. A versioned local JSON projection should include source hash, record count, ordered raw records, objects with runtime ID/class/type/address and raw fields, aliases, logic definitions, instances, bindings, client mapping, and an explicit unresolved-record list. Unknown field values are data, not executable instructions. Synthetic fixtures should cover malformed offsets, gzip limits, disallowed pickle opcodes, duplicate IDs and invalid references.


## Cross-validation with historical debug lists

A read-only historical Debug-Liste from the authorized installation corroborated aggregate runtime record counts independently of the binary decoder. Relevant sections include System, EIB, Stammdaten, Logik-Liste, HSL 2.0, KO-Gateway, Client-Gateway and archive status. Compare counts, versions and module checksums locally. Do not treat counters or runtime status as complete configuration, and do not publish raw diagnostic files.

Records that hold credentials or addresses (users 8005/8006/8013, network 8007, device portal 4047, time servers 4048, IP endpoints 8130–8132, TK-IP gateway 8220) are withheld by `prg_decode.py --redact`. See the [decoder README](README.md#redaction) for what redaction does not cover.

Additional observed record families include 4048 (time synchronization), 8210 (timezone), 8118 (geographic coordinates), 8180 (communication-object gateway), and 8130/8131/8132 (network request definitions and segments). Runtime 4100 is archive-related. Preserve raw fields and distinguish independently verified meanings from tentative ones; network request triggers and access semantics remain incomplete.
