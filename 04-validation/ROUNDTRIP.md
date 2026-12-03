# Offline round-trip validation

The intended loop is PRG.DAT -> decoded records -> HS3 -> Expert transfer to file -> HST -> STAMM.DAT -> semantic diff.

The observed whole-project transfer HST files are ZIP archives with info.dat and hs.dat; hs.dat is itself a ZIP containing stamm.dat and other members. Parse in memory with size limits. Never extract untrusted paths directly, and never execute contents. Some other HST files are function-template archives; reject unexpected structures rather than assuming every HST is a whole-project export.

## Semantic comparison

- Compare external communication objects by group address and datatype, retaining field-by-field differences and duplicate detection.
- Compare aliases by (owner group address, target group address), preserving direction and multiplicity. Never use raw runtime numbering as a cross-project identity.
- Compare module definitions and formulas as inert text, with explicitly documented normalization. Keep exact raw diffs as well. Compare instance graph after applying a verified bijective ID map, including constants, input/output pins, and reference fields. Counts alone are not equality.
- Verify internal system objects by role and type, not guessed ordinal position. Report extras and missing objects.
- Compare metadata separately from functional records; report unknown record families.
- Inspect client registry references, access semantics and other runtime functions. Do not publish actual fixture data.

V1 through V6 were exported offline. V4 verified gateway enablement; V5 restored the 17 retentive keys and removed ten duplicated native system roles. V5/V6 match the 682 ordinary object records and 167 alias records in the reference by sorted-record comparison. The 32 ordinary logic instances match normalized input/output bindings and constant commands, but four door-communication auxiliary indices remain unresolved. The 15 generated objects, six generated logic instances and client communication layer are not restored in the exported HST. No positive native QC compiler control has been obtained from the local installation. See [Windows compiler validation](WINDOWS-COMPILER.md) and the [research log](../docs/research-log.md).

## Acceptance levels

1. Source integrity and static checks.
2. Opens in Expert without unresolved errors.
3. Exports successfully to file.
4. Semantic comparison passes for declared scope, with explicit exclusions.
5. Independent review of all dependencies and rollback plan before any separately authorized hardware action.

Only levels 1–3 and a subset of level 4 have been demonstrated. A production deployment is outside this research repository's scope.
