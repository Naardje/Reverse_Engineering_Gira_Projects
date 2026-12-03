# Offline decoding notes

Scope: observed Gira HomeServer compiled project format in a 4.4-era research fixture. This is format research, not a specification for all firmware versions.

## Container

In the observed PRG.DAT, three little-endian unsigned 32-bit integers at byte offset 17 identify the start of the indexed-data directory, the start of the record block, and the end of the file. Both trailing blocks were gzip-compressed Python pickle data. The directory was a list of four dictionaries; the first three contained indexed file extents. The record block was a one-element list containing a list of record strings.

Do not deserialize arbitrary pickle objects. Use a strict primitive-only opcode allowlist, forbid class construction and persistent lookups, bound file sizes, decompression size, operation count and offsets, and reject trailing bytes. Never evaluate embedded logic formulas. Verify file extents do not exceed the directory offset. Retain the original bytes and SHA-256 locally. This description is based on one source format, and other layouts must be detected rather than guessed.

## Runtime records

Field indexes in this project are zero-based, including the record code at index 0.

| Code | Observed interpretation |
|---|---|
| 4000 | Communication object; 22 fields. ID at 1, class at 2 (1 external, 2 internal in the observed fixture), type at 3, group address at 4, numeric parameters at 5–8. |
| 4002 | Alias: owner runtime ID, quoted target group address. |
| 5001 | Logic module metadata |
| 5002 | Input definitions |
| 5003 | Memory definitions |
| 5004 | Output definitions |
| 5012 | Logic formulas; treat as inert text |
| 6001 | Logic instance; module ID and additional fields |
| 6003 | Input bindings and constants |
| 6004 | Output bindings |
| 6005 | Constant output commands |

For 4000 the field meanings beyond those observed by controlled comparisons remain provisional. Controlled V5 recompilation identified field 19 as a retentive-memory key, not an ordinary object reference. Fields 20 and 21 matched the reference after gateway activation in V4; their independent semantics remain provisional. Keep strings, quoting and numeric precision intact. Preserve every unknown record in a raw record stream. Do not equate KNX addresses, runtime IDs, source IDs and client tags.

The client project XML, translation and rights registries are separate from the object table. Compare their identifiers locally without publishing user lists, addresses, access metadata or actual project content. Their editable reconstruction remains pending.

## Decoder output contract (proposed)

A versioned local JSON projection should include source hash, record count, ordered raw records, objects with runtime ID/class/type/address and raw fields, aliases, logic definitions, instances, bindings, client mapping, and an explicit unresolved-record list. Unknown field values are data, not executable instructions. Synthetic fixtures should cover malformed offsets, gzip limits, disallowed pickle opcodes, duplicate IDs and invalid references.


## Cross-validation with historical debug lists

A read-only historical Debug-Liste from the authorized installation corroborated aggregate runtime record counts independently of the binary decoder. Relevant sections include System, EIB, Stammdaten, Logik-Liste, HSL 2.0, KO-Gateway, Client-Gateway and archive status. Compare counts, versions and module checksums locally. Do not treat counters or runtime status as complete configuration, and do not publish raw diagnostic files.

Additional observed record families include 4048 (time synchronization), 8210 (timezone), 8118 (geographic coordinates), 8180 (communication-object gateway), and 8130/8131/8132 (network request definitions and segments). Runtime 4100 is archive-related. Preserve raw fields and distinguish independently verified meanings from tentative ones; network request triggers and access semantics remain incomplete.
