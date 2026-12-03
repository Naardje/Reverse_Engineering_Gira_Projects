# Engineering research log — 2026-12-03

This is a sanitized technical notebook, not a verbatim chat transcript. The objective is recovery of an editable engineering project for authorized owners when the original project is unavailable. All experiments below concern offline files. No reconstructed project has been deployed to hardware. No vendor binaries, original project files, credentials, installation addresses, device identities or private repository references are included here.

## Milestones

1. A compiled PRG.DAT from an authorized installation was preserved as an immutable reference. The decoder identified a file index and configuration record block; an offline projection preserved object types, group addresses, aliases, logic definitions/instances and QuadClient relations. Preserve the raw records, not only the interpreted JSON.
2. Native Expert 4.4 empty and sample projects were compared with an offline transfer-to-file export. A communication-object-only HS3 probe opened in Expert, but lacked graphical logic. A missing visualization design produced a warning; providing the expected design folder resolved that particular warning. A separate list-index transfer error occurred earlier; its precise cause was not established.
3. A full logic probe was generated from a native template. Source IDs were allocated separately from runtime IDs. Graph sheets were grouped by direct block dependencies, not recovered original sheet names or coordinates. Expert displayed most blocks. Six instances of two generated color-related module types were unavailable in that environment. No inert replacement modules should be deployed as functional equivalents.
4. Expert successfully exported an HST. The recovered ordinary logic was compared against original runtime records after ID normalization. The first export demonstrated that an editable graph can be recompiled into the same record families. The generated color modules were not part of that compiled subset.
5. The essentials revision retained the ordinary logic and corrected candidate object flags. A second HST showed that source columns 15 and 18 correspond to runtime columns 10 and 13 respectively. Two other candidate source columns did not restore the expected runtime fields.
6. A cross-reference against independently recovered KNX device associations found potential command/feedback anomalies in the original installation. They were deliberately retained rather than silently corrected. Physical bus evidence does not establish HomeServer alias semantics.
7. Static inspection of the locally available Expert binary identified source record 11004 mapping to runtime record 4002, and 11003 mapping to 4001. The source constructor suggested the layout documented in the reconstruction notes. All original 4002 aliases were inserted in a separate V3 probe. Expert compiled the V3 probe successfully. Direct inspection of all three HST files confirmed that V3 adds exactly the expected number of 4002 rows and that the ordinary logic rows are unchanged from V2. The earlier private normalized comparison also reported all original alias pairs matching.
8. V3 displayed a warning that communication objects were configured for gateway access but the communication object gateway was inactive. The original runtime had a 4100 record absent from V3. Its precise editable source mapping and related flags remain unresolved.

## Anonymized regression results

Counts are aggregate observations from one research fixture, not universal format requirements. Rechecked directly from the three local HST archives on 2026-12-03.

| Runtime record | First export | V2 | V3 |
|---|---:|---:|---:|
| 4000 (all objects) | 707 | 707 | 707 |
| 4002 (aliases) | 0 | 0 | 167 |
| 5001 (definitions) | 85 | 85 | 85 |
| 5002 | 270 | 270 | 270 |
| 5003 | 55 | 55 | 55 |
| 5004 | 272 | 272 | 272 |
| 5012 (formulas) | 468 | 468 | 468 |
| 6001 (instances) | 32 | 32 | 32 |
| 6003 | 59 | 59 | 59 |
| 6004 | 19 | 19 | 19 |
| 6005 | 48 | 48 | 48 |
| 4100 (gateway-related) | 0 | 0 | 0 |

All three contain 614 external and 93 internal object records. The reference projection contains 83 internal records; the 10 extra template system objects are not presumed harmless. V1/V2 STAMM.DAT size: 144487 bytes each. V3: 147641 bytes.

V1 to V2: 614 object rows changed (632 field values), project metadata and compilation comment changed. V2 to V3: 167 alias rows added, project metadata and compilation comment changed, plus a section comment and a blank line. All other numeric records remain identical as multisets. These facts do not prove physical equivalence or complete recovery.

## Next work

- Resolve gateway source mapping and runtime fields 19, 20 and 21; preserve object references through ID remapping.
- Reconstruct the authorized client communication registry and its original access semantics; the client UI itself is optional but its communication layer may be required.
- Inventory other runtime functions (network commands, timers, remanent state, settings, generated logic) before claiming completeness.
- Preserve unknown records and fail closed for unsupported versions.
- Build a generic decoder, editable project generator and semantic comparison suite using synthetic fixtures. A recovered project should open and export offline before a human reviews a separate migration/rollback plan.

No public recompiler implementation is claimed by this log. See [decoding](../02-decoding/FORMAT-NOTES.md), [reconstruction](../03-reconstruction/FORMAT-NOTES.md) and [validation](../04-validation/ROUNDTRIP.md).
