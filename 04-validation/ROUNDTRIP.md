# Offline round-trip validation

The intended loop is PRG.DAT -> decoded records -> HS3 -> Expert transfer to file -> HST -> STAMM.DAT -> semantic diff.

The observed whole-project transfer HST files of Expert 4.4 are ZIP archives with info.dat and hs.dat; hs.dat is itself a ZIP containing stamm.dat and other members. Expert 4.13 writes one flat ZIP instead (`project/…` members with `.hash` files); `hst_audit.py` reads both. Parse in memory with size limits. Never extract untrusted paths directly, and never execute contents. Some other HST files are function-template archives; reject unexpected structures rather than assuming every HST is a whole-project export.

## Semantic comparison

- Compare external communication objects by group address and datatype, retaining field-by-field differences and duplicate detection.
- Compare aliases by (owner group address, target group address), preserving direction and multiplicity. Never use raw runtime numbering as a cross-project identity.
- Compare module definitions and formulas as inert text, with explicitly documented normalization. Keep exact raw diffs as well. Compare instance graph after applying a verified bijective ID map, including constants, input/output pins, and reference fields. Counts alone are not equality.
- Verify internal system objects by role and type, not guessed ordinal position. Report extras and missing objects.
- Compare metadata separately from functional records; report unknown record families.
- Inspect client registry references, access semantics and other runtime functions. Do not publish actual fixture data.

> **Historical (2026-12-03), partly superseded.** The paragraph below records the V1–V6 state. Later work changed several conclusions:
> - the QuadClient layer, including navigation, was compiled from the reconstructed project on 2026-12-04 ([research log](../docs/research-log.md#first-reconstructed-quadclient-hst-export-and-parameter-format--2026-12-04));
> - the "four auxiliary indices" are the 6001 instance keys (field 3) of imported modules, which the audit reports but does not judge ([AUDIT.md](AUDIT.md));
> - the audited export was transferred to the original device and confirmed there ([AUDIT.md](AUDIT.md#confirmation-on-the-device)).

V1 through V6 were exported offline. V4 verified gateway enablement; V5 restored the 17 retentive keys and removed ten duplicated native system roles. V5/V6 match the 682 ordinary object records and 167 alias records in the reference by sorted-record comparison. The 32 ordinary logic instances match normalized input/output bindings and constant commands, but four door-communication auxiliary indices remain unresolved. The 15 generated objects, six generated logic instances and client communication layer are not restored in the exported HST. No positive native QC compiler control has been obtained from the local installation. See [Windows compiler validation](WINDOWS-COMPILER.md) and the [research log](../docs/research-log.md).

## Acceptance levels

1. Source integrity and static checks.
2. Opens in Expert without unresolved errors.
3. Exports successfully to file.
4. Semantic comparison passes for declared scope, with explicit exclusions.
5. Independent review of all dependencies and rollback plan before any separately authorized hardware action.

*Historical statement (2026-12-03, superseded):* only levels 1–3 and a subset of level 4 had been demonstrated.

*Current state (2026-12-04), for one private 4.4 installation:*
- levels 1–4 were demonstrated for the declared scope, with explicit exclusions, using the [HST audit](AUDIT.md);
- the owner then transferred the export to the original device after a retentive-memory backup;
- the device's debug page and first functional tests confirmed it ([AUDIT.md](AUDIT.md#confirmation-on-the-device)).

The tooling used for that reconstruction is not published (see [step 03](../03-reconstruction/)). A production deployment of anyone else's project remains outside this repository's scope.
