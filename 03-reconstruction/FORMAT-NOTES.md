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


## Additional compiler-confirmed observations (V4–V6)

- Source 10044 with zero-based field 5 enabled produces runtime 8180 (communication-object gateway). Runtime 4100 is archive-related, not the gateway.
- External object runtime fields 20 and 21 match the reference after gateway activation; their independent meaning is not fully established.
- Source external-object column 19 is the retentive-key enable gate; column 20 supplies the numeric key emitted in runtime field 19. V5 restored the 17 reference keys without treating them as object IDs. Preserve the actual numeric value; this does not restore stored remanent values.
- Preserve native system-object roles instead of adding duplicate IDs for the same roles. The V5 round-trip removed ten duplicates of template system objects and matched the ordinary runtime object table.
- Native QuadConfig companions include project.xml, experte/links.lst and transfer/co.lst, among additional registries and template packages. Source and runtime identifiers must be mapped coherently. The actual matching project directory and native QuadConfig open/save/export must be checked. Supplying the native template packages alone did not make QC appear in the V6 HST.
- The Expert transfer checkbox was actually enabled in the tested UI. The missing .NET 3.5 prerequisite prevented QuadConfig opening; whether this explains the missing export remains a hypothesis pending a positive control.

See [Windows compiler validation](../04-validation/WINDOWS-COMPILER.md). The public generator is still pending.

The subsequent Windows CI pilot reached the installed Expert GUI and QuadConfig Addon Import dialog. All six referenced template identifiers and slot names were found in the official installed library, but copying the packages into the disposable project did not resolve the modal. See [QuadConfig templates](QUADCONFIG-TEMPLATES.md). The root cause and complete QC generation remain unverified.
