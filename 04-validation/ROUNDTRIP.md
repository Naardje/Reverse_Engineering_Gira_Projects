# Offline round-trip validation

The intended loop is PRG.DAT -> decoded records -> HS3 -> Expert transfer to file -> HST -> STAMM.DAT -> semantic diff.

The three observed transfer HST files are ZIP archives with info.dat and hs.dat; hs.dat is itself a ZIP containing stamm.dat and other members. Parse in memory with size limits. Never extract untrusted paths directly, and never execute contents. Some other HST files are function-template archives; reject unexpected structures rather than assuming every HST is a whole-project export.

## Semantic comparison

- Compare external communication objects by group address and datatype, retaining field-by-field differences and duplicate detection.
- Compare aliases by (owner group address, target group address), preserving direction and multiplicity. Never use raw runtime numbering as a cross-project identity.
- Compare module definitions and formulas as inert text, with explicitly documented normalization. Keep exact raw diffs as well. Compare instance graph after applying a verified bijective ID map, including constants, input/output pins, and reference fields. Counts alone are not equality.
- Verify internal system objects by role and type, not guessed ordinal position. Report extras and missing objects.
- Compare metadata separately from functional records; report unknown record families.
- Inspect client registry references, access semantics and other runtime functions. Do not publish actual fixture data.

V3 was successfully compiled offline; V1/V2/V3 were directly re-inspected for this notebook. It is not a production-ready backup. The compiler warning for disabled communication object gateway, missing reference fields, unresolved client communication layer and generated logic remain blockers.

## Acceptance levels

1. Source integrity and static checks.
2. Opens in Expert without unresolved errors.
3. Exports successfully to file.
4. Semantic comparison passes for declared scope, with explicit exclusions.
5. Independent review of all dependencies and rollback plan before any separately authorized hardware action.

Only levels 1–3 and a subset of level 4 have been demonstrated. A production deployment is outside this research repository's scope.
