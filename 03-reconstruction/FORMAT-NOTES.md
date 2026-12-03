# Editable project reconstruction notes

Scope: Expert 4.4 offline probes only. The compiler must confirm every candidate change. Preserve a native clean template created by the user's licensed Expert installation; do not redistribute vendor project assets or executable code.

## Source container

Observed HS3 files have CRLF line endings, a text header, a body beginning after the line containing `<@START>` and ending immediately before `<@END>`. The body includes its final CRLF. A native template and generated probes confirmed this observed integrity checksum:

```python
import hashlib
# body is exact source bytes, including final CRLF
checksum = hashlib.md5(b"DC\\n" + body).hexdigest()
```

Here the prefix consists of the ASCII letters D and C, a literal backslash, and lowercase n; it is NOT a newline. This is a file-integrity convention, not a cryptographic security guarantee. Update both checksum occurrences in the header; preserve the template's encoding and CRLF. Do not assume compatibility with other format versions.

## Record families

| Source record | Observed / candidate role |
|---|---|
| 11001 | Internal communication object |
| 11002 | External communication object; observed 23 columns in 4.4 probes |
| 11004 | Alias binding; 4.4 compilation confirmed |
| 11003 | Maps to runtime 4001 in static inspection; not independently round-tripped |
| 20100 | Logic worksheet |
| 20101 | Logic block instance |
| 20105 | Graph connection |
| 20107 / 20108 | Input box and object binding |
| 20109 / 20110 | Output box and binding |
| 20111 | Constant input |
| 20200 | Additional output command |

For 11002, zero-based field 1 is source ID, field 2 is the name/path, field 3 is the source datatype code, 4–7 contain value/range/step parameters, and 14 contains group address. The runtime datatype enumeration differs. Source column 15 -> runtime column 10, and source column 18 -> runtime column 13 were confirmed by controlled recompilation. Do not infer the remaining mapping by positional similarity.

The V3 alias record layout was derived from static analysis and accepted by the compiler:

```text
11004|0|OWNER_SOURCE_ID|TARGET_SOURCE_ID
```

Expected compiled form:

```text
4002|OWNER_RUNTIME_ID|"TARGET_GROUP_ADDRESS"
```

All names above are placeholders. Both source IDs must resolve to existing compatible objects. Retain original direction and multiplicity. Do not silently normalize mismatched command/feedback addresses into supposedly correct ones.

Graph reconstruction used explicit runtime-to-source maps and worksheet grouping by block links. The observed graph record families were sufficient to compile the ordinary logic subset. Exact original coordinates, names and grouping cannot be inferred. Pins require explicit numbering conversion; verify every connection and constant against recompiled runtime records. Automatically generated modules and unresolved references must be reported, not replaced by no-op logic.

## Generator design (proposed)

1. Parse native template and build a collision-free ID allocator.
2. Map original runtime IDs to source IDs; preserve native system roles and report extras.
3. Generate objects and aliases; check referential integrity.
4. Build worksheet graph, input/output bindings and constants; record every skipped item.
5. Preserve unknown template records; make all edits auditable in a manifest.
6. Recompute file integrity checksum; export to a new offline-only project.
7. Require an Expert HST and semantic comparison before marking a candidate verified.

The original source project may also have companion folders and files (e.g. hs_dat, quadconfig, visualization designs and project metadata). A standalone HS3 is not guaranteed sufficient for complete recovery. No complete public generator exists yet.
