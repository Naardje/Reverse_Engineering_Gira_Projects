# Engineering research log — 2026-12-03

This is a sanitized technical notebook, not a verbatim chat transcript. The objective is recovery of an editable engineering project for authorized owners when the original project is unavailable. All experiments below concern offline files. *At the time of writing (2026-12-03), no reconstructed project had been deployed to hardware; superseded on 2026-12-04, see [First transfer to the original device](#first-transfer-to-the-original-device--2026-12-04).* No vendor binaries, original project files, credentials, installation addresses, device identities or private repository references are included here.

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

## V4 combined probe — candidate, not yet validated

A subsequent static compiler inspection corrected the gateway hypothesis: source record 10044 is converted into runtime 8180 when enabled; the source enable field is tentatively identified as zero-based column 5. Runtime 4100 instead originates from source 16200 (archive-related). The prior V3 notebook observation of the missing 4100 record was real, but its association with the gateway was incorrect.

The next offline source probe combines gateway enablement, candidate object-reference reconstruction (source column 20 referencing a source object ID; expected runtime field 19), a client registry reconstruction and web-request source definitions. Runtime fields 20/21 still require a compiler test.

In the public vendor sample, all 183 generated client tag targets matched native communication-object source IDs. The source QuadClient XML uses device attributes with a template identifier, subtype and slot attributes prefixed with tpl_. The private V4 candidate remaps client-linked object IDs and all known source references together, retaining the original alias address pairs and all ordinary logic records after inverse ID normalization. Its companion XML is experimental; it has no real user accounts or restored permissions. Generated color-related objects and unused client tags need separate validation.

Static evidence and a public legacy example establish source web-request families 22700/22701 and runtime families 8130/8131/8132. The candidate uses these source families, preserving request payload data and response matching structure locally, with documentation-only network destinations. Command triggers have not been reconstructed. No production endpoints, credentials or payloads are published.

The combined V4 candidate has passed structural source checks, not Expert compilation. The previous compiled V3 remains the reference. No new behavior has been validated on hardware.

## V4 round-trip result — 2026-12-03

Expert 4.4 compiled the combined probe successfully. Direct inspection of the resulting HST (full transfer mode, TT=ALL) confirmed:

- Source gateway setting 10044 with column 5 enabled produced runtime 8180, matching the reference record. The two external object flags at runtime columns 20 and 21 now match all 614 original external objects.
- Of 11,052 investigated external-object field values (18 per object), 11,036 match the original reference. The 16 outstanding external reference values at column 19 and one additional internal reference were not restored by the proposed source column 20 mapping.
- All 167 alias records and all ordinary logic runtime record families 5001–5012 and 6001/6003/6004/6005 are unchanged as exact record multisets from V3.
- All 15 web request definitions, 135 request segments and 45 response segments match the reference using sorted-record checksums, excluding the deliberately substituted documentation-only destination in the 8130 records. Original triggers remain unresolved.
- No QuadClient registry or client project files were present in the nested HST archive. The companion XML was therefore not demonstrated to compile. Full transfer mode was already selected. Actual local placement, QuadConfig loading/saving, and any required export/activation step remain to be checked.
- The internal object count decreased from 93 to 78, exactly the 15 intentionally removed generated placeholders. QuadClient did not regenerate them in this export. The 10 additional native system objects remain unresolved.

The V4 STAMM.DAT is 166,650 bytes. These observations are offline structural results, not evidence of physical equivalence or production readiness.

## V5 combined probe — source checks, not yet compiled

A supplied native sample QuadConfig directory confirmed that project.xml is accompanied by experte/links.lst (source object references) and transfer/co.lst (runtime-ID to source-ID translation), as well as separate archive, sequence, camera archive, message, scene and plug-in registries. The observed sample has 228 source reference rows and 312 object translation rows. A matching project directory basename is necessary; the exact compiler prerequisites are still being tested.

The separate QuadClient transfer option is documented by the vendor. Static inspection of the Expert UI setter and source serializer/parser suggests the option is stored in the general settings record at zero-based column 11; this value was already enabled in V4. The absence of QuadClient files in V4 therefore cannot be explained solely by that flag.

The 17 remaining field-19 discrepancies are now suspected to be retentive-memory keys rather than references to other communication objects. Static compiler evidence reads source column 19 as a boolean gate and appends the integer from source column 20 directly. V5 restores the original numeric keys without ID remapping and sets the boolean. This hypothesis still needs an HST round-trip.

The ten additional internal objects were duplicates of the last ten of the 46 native system objects, not ten newly discovered roles. The V5 probe merges the duplicate source IDs into the native roles and rewrites known graph references. It retains all 167 aliases and 32 ordinary logic blocks after semantic source normalization. The expected ordinary runtime object count is now 682 (614 external and 68 internal), with 15 generated objects pending QuadClient compilation.

The experimental companion directory includes 234 source link rows covering 222 direct client IDs, 682 candidate translation rows, empty unused transfer lists, and a synthetic offline-only test user. No real credentials, rights or installation data are included in this public log. The source schema and generation of 15 additional client-linked objects remain unvalidated. Network commands are preserved; their original trigger bindings are not established, and no fabricated triggers were added.

No V5 HST has been produced yet. These are structural checks on an offline candidate, not an assurance of runtime behavior.

## V5 round-trip result and companion-directory isolation — 2026-12-03

The V5 HST was inspected directly. Its nested archive contains 287 members and a 166,038-byte STAMM.DAT. All 682 non-generated communication-object records, including original runtime IDs, match the reference's sorted-record checksum. The complete 167-row alias table also matches its reference checksum without ID normalization. The 17 retentive keys (16 external, one internal) are restored exactly. Expert warns about retentive external objects; these settings are present in the original runtime, not new configuration. Retention values themselves and physical restart behavior have not been tested.

The ordinary logic still has 32 instances. Normalizing the compiler's new instance numbering confirms matching input bindings, output bindings and constant commands. Module metadata fields beyond type and instance ID are not yet identical; four door-communication instances have different auxiliary indices. Network request definitions and segments remain unchanged from V4.

No QuadClient members are present. The 15 generated communication objects and six generated logic instances remain absent. The full native sample companion archive contains 39 function-template packages, 17 plug-in-template packages, one menu-template package, generated logic files, project identity and transfer administration, in addition to the QC source and translation registers. Both native sample HSTs previously exported using the same Expert version also lack QuadClient members, despite the full sample structure being available. All these HSTs report the same firmware indicator. This means there is not yet a positive QC compiler control from that local installation.

Static inspection shows the compiler gates QC transfer on a capability property in addition to the project transfer switch. The property reader recognizes a qc=y marker in dat/prop.dat. This is diagnostic evidence, not an instruction to alter a firmware or capability setting. Verify official installed firmware/Expert support and the native sample behavior. A companion-only isolation probe retains the exact validated V5 source bytes and adds native template packages and empty working directories from the user's local reference. Do not copy stale generated logic, original sample identity or cached transfer credentials. No hardware writes or production deployment.


## V6 companion-only experiment and settings audit — 2026-12-03

The V6 probe retained exactly the V5 HS3 bytes and supplied the additional native template packages and working directories. Expert exported a full HST, but the nested archive still contained the same 287 member names, with no QuadClient members. STAMM.DAT remained 166,038 bytes; the V5/V6 functional numeric record multisets were unchanged. The ordinary object table (682 records), alias table (167), retentive keys (17) and ordinary logic (32 instances) remain the verified subset. No conclusion that the reconstructed QuadConfig XML is correct follows from this experiment.

The official 4.4 help documents two distinct controls: Project > Interface > transfer QuadClient data, and the selection of hsupload directories. Both the QuadClient switch and All directories were selected in the actual Expert UI. Full transfer to file was also selected. These settings alone therefore did not solve the observed omission. The generated Expert project documentation is useful for inventorying project options, but it does not enumerate every QuadConfig or export setting. Check the actual UI and companion directory associated with the opened HS3 basename.

A previously captured live debug list provided a separate read-only historical reference. Its aggregate Stammdaten counts agree with the decoded PRG.DAT: 697 objects, 167 aliases, 87 module definitions and 38 logic instances. The original system reported six telegrams per second and a USB KNX interface, corroborating the recovered settings. The debug list also provides individual logic-module checksums, generated-module versions, scan results, memory and archive status, and separate communication-object and client gateway statistics. These are valuable independent evidence, not editable project source. No raw debug list, private endpoint, identity, login data or installation-specific address mapping is published.

The original client gateway was active. Its protocol and object registry must be distinguished from the graphical client interface: a replacement client may still depend on the original gateway mapping and access semantics. The separate communication-object gateway is not automatically a drop-in replacement. The 15 generated communication objects and six generated logic instances still require verification.

## Windows compiler environment — 2026-12-03

The local Expert installation displayed a missing .NET Framework 3.5 message when opening QuadConfig. An ordinary-user attempt to enable the Windows feature failed with DISM error 740 (elevation required), and the registry installation value was absent. The native sample also failed to produce QuadClient files in that environment. This makes missing runtime support a plausible explanation for the negative QC results, not a proven root cause.

A disposable Windows Server 2022 CI pilot established:
- NET-Framework-Core reports Installed, registry Install=1, Version=3.5.30729.4926, SP=1.
- The archived official Expert 4.4 installer was downloaded and its Authenticode status was Valid.
- The unmodified official English Muster archive already contains a client_project.xml (43,162 bytes).
- The installer process returned exit code 0, but the first job did not progress beyond its combined installation/discovery/firewall step during observation. The exact blocking operation is unknown.

A second pilot separates installation, executable discovery, firewall configuration and UI inspection, with bounded timeouts and explicit diagnostics. It has started; successful Expert UI automation and a new HST export are not yet established. No installation-specific project is used in this initial control. See [Windows compiler validation](../04-validation/WINDOWS-COMPILER.md) for the experimental protocol and acceptance gates.

## Windows UI and QuadConfig dependency experiments — 2026-12-03

The revised disposable Windows CI pilot completed installer execution, executable discovery and outbound firewall setup. Expert 4.4 opened an offline reconstructed project; the transfer command started separate QuadConfig and transfer processes. A modal Addon Import window disabled the main Expert form. Repeated observations of this unchanged window were stopped early in the next experiment rather than treated as compiler progress.

The shared standard template library under Public Documents contained all six referenced function-template IDs and all referenced slot names. The project companion packages taken from a separate native sample did not include those exact identifiers. Staging the six verified vendor packages locally into a disposable project did not clear the import modal. No new complete QC HST was generated in these experiments. No physical deployment was attempted.

A file/registry lookup tracing experiment using signed Microsoft Process Monitor has been initiated; results are pending. The exact unresolved dependency and its lookup location are not yet established. See [template metadata](../03-reconstruction/QUADCONFIG-TEMPLATES.md) and [addon diagnostics](../04-validation/ADDON-DIAGNOSTICS.md). Only generic observations are added here; no installation-specific project data or raw trace is published.

## First reconstructed QuadClient HST export and parameter format — 2026-12-04

The disposable Windows CI pilot exported, for the first time, a full HST from a reconstructed offline project that contains QuadClient members. Four obstacles were removed in this order; each was confirmed by observation, not assumed.

1. **Addon Import dialog.** A menu-symbol package in the project companion directory contained an unescaped `&` in its version.xml. QuadConfig could not parse it, so it kept asking for the import again. A copy in which only that character was escaped (`&amp;`) was imported once and the dialog did not reappear. The original package was kept unchanged for reference.
2. **Transfer blocked by QuadConfig validation.** After the import, Expert stayed idle in its main window with "Errors found". The QuadConfig transfer log (quadconfig/transfer/transfer.log) reported `kwslotcon` (type 2, error) for devices with an unconnected required slot. Six devices were removed in the disposable copy, with the owner's explicit approval: five reconstruction-only placeholders and one device without slot links. Afterwards Expert opened the transfer dialog.
3. **Export to file.** The local HST export is in HomeServer > Transfer project, third tab ("Save in file"), which has a path field. Save in file only; no server target was selected.
4. **Missing device parameters.** The first export kept the 4000 objects and 4002 aliases byte-identical to the decoded PRG.DAT, but 38 QuadClient slot connections were missing. Three logic timer/instance records (6003/6004) were also missing. Cause: the reconstructed quadconfig/project.xml carried slot links but no device parameters. QuadConfig then used template defaults, and those defaults disable conditional slots (for example a dimming slot under the default mode), so those links were dropped silently. The correct attribute format was established from the QuadConfig assemblies (see [template notes](../03-reconstruction/QUADCONFIG-TEMPLATES.md#device-parameters-in-projectxml)). The parameter values were taken unchanged from the `<set>` elements of client_project.xml in PRG.DAT.

The comparison against the decoded PRG.DAT after the fourth step:

| Scope | Result |
| --- | --- |
| 4000 communication objects | 697 / 697 lines identical |
| 4002 aliases | 167 / 167 identical |
| Non-8xxx record type counts | all equal, except three device-settings records (portal, time server, one unidentified) absent from the reconstruction |
| QuadClient slot connections | 244 / 247 identical; the 3 missing belong to a deliberately removed device |
| QuadClient device parameters | 867 / 867 identical |

Still missing:
- the QuadClient navigation (menu entries, rooms and device groups), which is not yet reconstructed (Expert warns `kwnomenu`);
- the visualisation and file-index records (8xxx) and their files;
- network settings, which were replaced by documentation-range placeholders.

Matching records are a structural result, not proof of runtime equivalence. No hardware was contacted and no real project data is published here.

## Project settings, design and users — 2026-12-04 (continued)

Controlled recompilations on the disposable Windows runner (one change per run, each compared with the decoded original) established the following. Details are in [format notes](../03-reconstruction/FORMAT-NOTES.md#project-settings-records-expert-44-compiler-confirmed-unless-marked) and [QuadConfig notes](../03-reconstruction/QUADCONFIG-TEMPLATES.md#navigation-plug-ins-and-designs-in-projectxml).

- **QuadClient.** Navigation, plug-ins and client designs regenerated identically from the reconstructed project.xml.
- **Settings records.** The source fields for network, time server, IP endpoints, data archive and TK-IP gateway were identified. A manual edit in the Expert UI, followed by a diff of the saved HS3, was the fastest reliable way to locate a field. Marker values work only in fields that the chosen mode does not validate.
- **Internet access.** The internet access type uses the UI list order. ISDN values activate ISDN validation and block the export.
- **Visualisation design.** The design compiles once its folder is present in the project companion directory and its definition records are written from `client.hsc`. The compiled visualisation-design records then matched the reference.
- **Users.** HomeServer users need a design, a starting visu page and an IP release. With these, user names, descriptions, passwords, PINs and IP releases matched the reference.
- **Cross-check against the device's debug page.** The "Stammdaten" record counts on the HomeServer's debug page are a practical independent check. 61 of 67 record types now have identical counts. The per-module logic checksums on that page could not be reproduced from file or record hashes.
- **Field mapping by comparison.** Process Monitor traces of Expert's file lookups (design folder, visu background folder) and screenshots of Expert's modal messages identified missing companion files faster than guessing.

No installation-specific data, credentials or vendor files are published. Results are structural comparisons, not proof of runtime equivalence. No hardware was contacted.

## Time zone, QuadClient users and pre-transfer audit — 2026-12-04 (continued)

- **Settings confirmed.** Router mode 6 compiles to runtime 3 and enables the device-portal record. In the 4.4 network record, the router address, router DNS and device-portal server and name are fields 20–24. The IP interface (10031) compiles to 8119.
- **Time zone.** The time zone is record 10046 (Project > Other > Time zones), with a key from `tz.dat`. It was located through the order of the Other pages, after two attempts in the wrong record (10039), which Expert stored but did not compile. `tz.dat` ships per language under `dat\de` and `dat\en`.
- **Audit.** A full audit of the HST against the decoded program download is described in [audit notes](../04-validation/AUDIT.md). The results:
  - all non-logic records matched line by line, apart from Expert's comments;
  - the logic was the same circuit under a renumbering ([check script](../04-validation/logic_isomorphism_check.py));
  - all but one shared archive member were byte-identical.

  The audit found that the QuadClient login users (`user_stamm.txt`) still came from the neutral QuadConfig base project. They had passed unnoticed because every HomeServer user record matched. After the users were set in quadconfig/project.xml, the member was byte-identical.
- **Remaining known differences.** Two unmapped user permission flags, a key field of imported logic modules, and features that were deliberately left out.
- **Before transfer.** A retentive-memory backup was taken with HS Transfer. Its container format is noted in the audit page.

No installation-specific data, credentials or vendor files are published. Results are structural comparisons, not proof of runtime equivalence.

## First transfer to the original device — 2026-12-04

The audited export was transferred by the owner to the original HomeServer with HS Transfer, after a retentive-memory backup. A comparison of the device's debug page before and after showed:

- identical record counts for all record types, except the deliberately omitted ones;
- identical checksums and instance counts for every logic module;
- empty error and exception lists;
- the configured time zone and internet-access mode applied.

The owner's first functional tests passed. Details are in [audit notes](../04-validation/AUDIT.md#confirmation-on-the-device). No installation-specific data is published.

## Public decoder and audit tools — 2026-12-04 (continued)

- **Decoder (step 02).** [prg_decode.py](../02-decoding/prg_decode.py) turns a PRG.DAT into a versioned JSON projection. It decodes:
  - the container;
  - objects and aliases;
  - logic modules and instances with their bindings;
  - the QuadClient layer: registers, functions with resolved connections, and navigation.

  On the real program download it matched an earlier private decoder field for field.
- **New format facts.**
  - The first 16 bytes of PRG.DAT are the MD5 of the rest of the file.
  - Every embedded extent carries its own MD5 and length.
  - Directory group 1 holds the design background, and group 3 the voice messages (`V0`…`V9`, `VPIN`). These are byte-identical to the HST's `dat/bg/` and `dat/isdn/*.isdn` members, which earlier notes had listed as HST-only.
- **Audit (step 04).** [hst_audit.py](../04-validation/hst_audit.py) automates the audit method. It reproduced all known differences of the first export.
- **Correction.** For the second export, which made deliberate QuadClient fixes, the new audit found one changed logic binding that the earlier check had missed. The earlier `logic_isomorphism_check.py` had a defect that silently dropped unmatched blocks; it is fixed and now uses the same comparison. The device's per-module logic checksums stayed identical across that transfer, so they do not cover bindings. The audit notes are corrected accordingly.

No installation-specific data is published.

## Expert compile environment under Wine — 2026-12-04

- Expert 4.4 and QuadConfig run under Wine on Linux. An HST export from a project created with Gira's sample template contains the QuadClient files. This was never achieved in the earlier hosted Windows runs, where an add-on import dialog blocked QuadConfig.
- Requirements found:
  - a minimal process environment for Wine;
  - manual placement of the unpacked installer folders (program, shared documents, roaming application data);
  - UTF-8 file names;
  - wine-mono for the .NET parts.
- Decompiling QuadConfig shows how Expert calls it. `transfer.exe` runs `config.exe` with a negative version argument, which loads and saves the QuadConfig project without UI. Only a project state above 2 shows the add-on dialog. It then converts `project.xml` into the `hsupload/quad` files.
- [expert_env.py](../03-reconstruction/expert_env.py) automates setup, project creation and export to file.

No installation-specific data is published.

## Corrective maintenance of the tools — 2026-12-05

An independent static code audit of tools 01, 02 and 04 was reviewed finding by finding. Each confirmed finding was reproduced on synthetic data, fixed and covered by a regression test. Details: [maintenance record](maintenance-v0.2.0.md).

- **Decoder 0.2.0.** `--redact` now also withholds record 8220 (TK-IP gateway credentials) and the other network and endpoint records, and the users-file hash in the container listing. It warns that redacted output is still not safe to publish. Cumulative resource limits close two amplification paths: shared pickle references and shared extents.
- **Audit 0.2.0.** The audit now:
  - reports duplicate object and logic instance IDs;
  - reports every decoder diagnostic;
  - compares formula order within modules and every logic field (one finding per field);
  - matches QuadClient functions by their whole content and navigation place;
  - reports navigation order;
  - keeps real counts beyond the example limit.
- **CI.** All offline tests run on Linux and Windows for Python 3.8–3.14.

The new checks have not yet been run against the real installation. No installation-specific data is published.

## Second corrective maintenance pass — 2026-12-05 (continued)

An independent re-audit of the v0.2.0 tools was reviewed finding by finding. Every code finding was reproduced on synthetic data, fixed and covered by a regression test ([maintenance record](maintenance-v0.3.0.md)).

- **Strict mode.** 6001 instance-key differences are now reported as unjudged differences. Under `--strict` they give exit status 3 unless `--ignore-unjudged` is set.
- **XML.** DTDs are refused in every encoding: a UTF-16 document had passed the byte check.
- **Input checks.**
  - Input sizes are checked before reading.
  - The decoder accepts the extractor's 96 MiB.
  - Duplicate HST members are refused.
  - Non-record `stamm.dat` lines are reported.
  - Group addresses are range-checked.
  - Windows-reserved names are refused in every component.
- **Function identity.** QuadClient function places include the floor.
- **Output.** All outputs are written atomically.
- **Documentation.** Superseded research statements are now labelled where they appear. A [tool reference](reference.md) adds exit codes, output files, backup types, compatibility and troubleshooting.

The new checks have not yet been run against the real installation. No installation-specific data is published.

## Second route, container signature and generic translation — 2026-12-05

1. **PRG.DAT → HST → HS3.** The decoded runtime records can be packaged directly as an HST (Expert's transfer-to-file container) and Expert's own HST import then produces an editable project. On the research fixture the rebuilt HST passes the step-04 audit with 0 differences against the PRG.DAT, 791 of 794 container members are byte-identical to Expert's own export of the same project, and the HS3 that Expert imports from it matches the directly generated project except for its name and ID. The vendor sample project and a third test project round-trip with 0 audit differences.
2. **Container layout and signature.** The container layout (member order, stored vs. deflated members, the `info.dat` keys and how IP, port, IDs and the hashes relate to the records) is documented in [FORMAT-NOTES](../03-reconstruction/FORMAT-NOTES.md#hst-container-expert-44-export-written-back-by-prg_to_hstpy). The `CODE` key is an MD5 over a salt followed by the preceding `info.dat` text; the salt is read at run time from the user's own Expert installation and is not published.
3. **QuadConfig symbol package.** The `0-0.hsm` package shipped with Expert 4.4 contains an unescaped `&` in its `version.xml`, which makes the QuadConfig Addon Import dialog appear on Windows. The generator now repairs the copy inside the generated project (XML members only, idempotent, other members byte-identical). The installation itself is not changed.
4. **Expert as an oracle.** Expert compiles deterministically under Wine (an unchanged recompile differs only in the save timestamp), so source → runtime mappings can be measured: duplicate a source record with one field changed, compile, and diff the runtime records per type. Expert's check refuses some combinations (refresh time vs. timeout, gateway flags that need the gateway active, push settings), so failing batches are bisected. A design reference must point to an existing design folder, otherwise loading stops on a warning; the automation now stops with a screenshot instead of hanging.
5. **Single-pair learning is not enough.** Mappings learned statistically from one source/runtime pair contradicted each other between projects on 42 fields of 26 types (for example, one runtime type is fed by two source types together). The per-type mappings in the generator are therefore hand-checked, and a generic, rule-driven translator is being derived instead.
6. **Compiler structure.** Static analysis of the locally installed Expert binary (inspection only; no code is copied into this repository) shows a compile routine that runs roughly 75 section writers in sequence (system variables, scenes, users, archives, visualization pages, logic, network/communication objects, SNMP, …). Each writer constructs a runtime record and appends fields that are read from source records, constants or derived values. Field layouts recovered this way were accepted only when they agreed with the data of the test projects, for example the instance, timer and network record families (hundreds of rows, 0 disagreements). Presence rules (a runtime record that is only written when a source flag is set) were found the same way. Applying the derived field and presence rules to the research fixture reproduced the hand-checked values with only the four known differences plus the voice files, which depend on the selected language.
7. **Still open.** Design, logic and a number of network/settings record families use a second writer mechanism that is not mapped yet. Integer-comparison conditions, the voice-file language rule and a comparison with Expert's debug list are pending.

## Hidden compiler code, command lists and logic modules — 2026-12-05 (continued)

1. **Hidden code in the compiler sections.** Delphi leaves a `try/finally` block with `push <address>; …cleanup…; ret`, a jump that the disassembler does not follow. Most section writers therefore looked much shorter than they are. In a private analysis copy (never in the installed program) these exits were turned into equivalent jumps; the analysis then found 226 record constructions instead of 113, among them all visualization design records and most network records. Field layouts recovered this way and confirmed by the data of three test projects went from 22 to 39 runtime record types.
2. **Command lists.** Actions behind buttons, lists, timers and IP requests ("Befehle") are written by one generic routine: per parent/child source type pair and runtime code, it walks the child rows and branches on the command type (17 types, one editor panel each: send value, scene, sequence, dimming, mail, FTP, alarm, Wake-on-LAN, SNMP, visualization message, IP send, …). Each command block starts at a column that depends on the child source type. The rule derived from the code reproduces all 217 command rows of the vendor sample, and a controlled experiment with Expert confirmed the marker and fields of the command types that produce a record for an object target.
3. **Logic modules.** The logic itself is a node graph and is rebuilt generically (instances and links). Module definitions are copied into the program download for every module used: built-in ones unchanged, HSL modules with the module ID after the record code and without comments, every row with a fixed field count. This allows a check of every module against the installed Expert (same definition, other definition = other version, or not installed) and a rebuild of the HSL file of a custom module that is not installed. Modules used only by logic that QuadConfig generates itself (runtime IDs from 1,000,000,000) are regenerated on every compile and need no rebuild; in the research fixture these were the two modules removed by hand during the first reconstruction.

## Corrective maintenance of the generator (tool 03 v0.2.0) — 2026-12-05 (continued)

An audit of `efb9af8` (generator v0.1.0) found 15 points, compared against the V1–V6 method. Twelve code defects were reproduced first with synthetic fixtures; all twelve were defective on `efb9af8` and are correct now. Findings, fixes and tests: [maintenance record](maintenance-tool03-v0.2.0.md).

Observations made on the way:
- Not every status slot of a project is compiled: the ISDN-lock system object has a slot in source record 10002 but none in runtime 4005, in every reference input. A role check can therefore only require that a runtime status object has a template slot, not the reverse.
- Record 8117 has 6 or 7 fields in the vendor sample project compiled by Expert 4.4 (firmware 145); the reference layout listed 7 only.
- IP request segments (22701) refer to their request in field 2; field 1 is the direction (1 send, 2 receive).
- Every input file that the generated project lacks is one Expert writes again on export: the QuadClient runtime, the runtime visualisations `OPT/HS?V-*` and the compiled files at the root. On the four reference inputs no original asset is missing.
- The generated projects of the four reference inputs are byte-identical before and after the pass; only the reports changed.

## Generic reconstruction: profiles, model, workflow and native experiments — 2026-12-05 (continued)

Tool 03 is being turned from the automation of one recovery into an evidence-driven engine for unknown projects ([03-reconstruction README](../03-reconstruction/README.md#generic-reconstruction-profiles-model-workflow-experiments)): version rules with evidence in `mapping_profiles.py`, a version-independent model in `project_model.py`, one workflow in `reconstruct.py`, and controlled experiments in `experiments.py`.

Experiments: a blank project made by the local Expert 4.4, small synthetic records, one source property changed per variant, compiled offline, runtime compared. Only the synthetic records and the runtime differences are stored (`03-reconstruction/experiments/results/`).

Findings:
- A blank project cannot be exported without a HomeServer IP address ("Ungültige IP-Adresse"); experiment bases use a documentation address (RFC 5737).
- Source datatype codes 0–10 and 13–15 each compile to one runtime code. Seven of them (2, 5, 6, 7, 9, 14, 15 → runtime 3, 11, 12, 13, 15, 9, 5) had not been seen in a real project; their meaning is not known. Code 10 (text) compiles only with the value fields of a text object (maximum 0). Codes 11 and 12 are refused with every value range tried.
- Renaming a system object changes nothing in the runtime; swapping two positions in source 10002 swaps them in runtime 4005. A system role is a position, not a name.
- Logic command kinds (6005 field 4: 1, 2, 4, 5) follow the 20200 operation and entry type as the profile states; a copy command's value is the runtime number of the source object.
- IP receive segments: source type 2 → runtime kind 1, type 0 → kind 2; the port goes to 8130 field 3.
- External object: minimum and maximum of a bit object are not compiled; the remanent flag or key alone changes nothing.
- GUI automation: screen clicks failed intermittently (the file name did not reach the transfer dialog). Export and project check now use window messages (`expert_check.cs`): controls found by class and caption, the result read from the dialog's message list.

## QuadClient as a semantic reconstruction source — 2026-12-05 (continued)

The compiled QuadClient configuration was examined as a description of the engineering project, not only as a source of object labels. [`quad_semantics.py`](../03-reconstruction/quad_semantics.py) joins:
- `client_project.xml`, the QuadClient registers and the plug-in project files;
- the installed template metadata and logic-module names;
- the runtime records.

The result is one relationship graph in which every relationship is `observed`, `derived` or `inferred` (with rule and confidence). Method and results: [SEMANTICS.md](../03-reconstruction/SEMANTICS.md).

1. **Template metadata.** The installed template library gives slot captions in the project language, slot types, parameter choices, subtemplate names and the slots that feed QuadConfig's generated logic. Built-in logic-module names and port names are in `dat/<language>/logstruc.txt`; HSL modules carry them in their `5000` header.
2. **Measured on the vendor sample project** (the only input with both compiled QuadClient files and original object names):
   - all 183 QuadClient-linked objects received a name from observed roles;
   - for every one the proposed room agrees with the original name (12 by synonym);
   - one switching slot filled with an 8-bit object was found.
   One pair of heating objects is bound the other way round from its original names; the model reports the binding and does not decide which side was wrong.
3. **Generator gap found and fixed.** The diagram plug-in links objects with `line@tag`. QuadConfig lists these in `plugins/links.xml`, but the generator only scanned `dpt`, so such links were missing. Plug-in references to archives by source ID cannot be restored yet (archives are renumbered); they are now reported.
4. **Generator v0.3.0.** Object, worksheet and block names come from the model under an explicit policy (`--names observed|inferred|legacy`). The policy changes names only: the self-test generates one input under all three policies and requires identical bindings and a byte-identical QuadConfig project.

Since then: on the private reference installation, Expert checked and compiled projects with observed names (up to 119 characters) and inferred names (up to 167 characters, some non-ASCII) with 0 errors, and the audit against the original was identical to the v0.2.0 names ([SEMANTICS.md](../03-reconstruction/SEMANTICS.md#expert-check-of-semantic-names)).

## L2: QuadClient files in the HST — 2026-12-05

The blind benchmark on the vendor sample project went from 42 to 27 open audit findings (Expert check, export and audit together took about 80 s per run; each Expert step stayed far below the 2-minute limit).

- **Logic commands on archives.** Source 20200 target class 3 names a data archive (`<16200>|0|0`) or a message archive and message (`<16300>|1|<16301>`). Confirmed by the controlled experiment `logic_archive_commands`. Camera commands (class 2) are still reported.
- **Plug-in archive links.** `plugins/links.xml` now lists archive references with the type of the family they name (16201, 16300, 16100). QuadConfig fills the QuadClient archive and message registers from these links; both registers now match the reference.
- **MyTouch and browsers.** A controlled QuadConfig experiment (two variants of the vendor sample, compiled offline) showed the encoding of MyTouch buttons: `multi` = mode, `close` 1/0, `ico_up` = image, commands as in the menu, position 0 when the mode is 0. The browser time-out is in minutes in QuadConfig and in seconds in the client file.
- **Design selection.** A design counts as selected only when its `CLIENT_DESIGN.XML` is present; design 0 always holds the shared XAML files.
- **Design images.** Expert copies design images byte for byte. When the installed version differs from the version in the input, the input's version is used.
- **Audit.** QuadClient registers are compared as sets of lines (QuadConfig writes them in its own order). The compile time stamp in `PUTEMERG.DAT` is ignored.

### Single settings records

- **Status slots.** Source 10002 is now rebuilt from runtime 4005 by a measured table: 42 runtime positions map to 10002 slots in a fixed order, and slot 27 is not compiled. Measured on the blank 4.4 project with every slot filled; confirmed by `experiments.py system_roles` (`swap_order`, `late_slots`, `slot_27`). Before, the generator kept the template's order.
- **Source 14020 → runtime 1072.** Each 14020 record (a name and one number) compiles to one 1072 record, numbered in order. The name is not compiled. Confirmed by `experiments.py calendar_14020`.
- **Design title.** Expert compiles 8012 from the project's own `client.hsc`, not from the installed design; the compiled title is written back into the copy.
- **File order of the status list.** Expert compiles 16400, 16403 and 16401 in file order (4110, 4070, 4111). The rebuilt status entries now follow their header.
- Vendor sample benchmark: 24 open findings. All settings and archive-member differences are solved, except the camera registers (cameras step) and the visualisation images (visualisation steps).

### Command lists

Controlled experiment `experiments.py command_list`: a list with two texts and two commands on one bit object, with one source field changed per variant (12 variants).

- **14030 (list).** The name is not compiled. Field 5 goes to 8115 field 2. Field 6 is a mode: 1 needs an object in field 7, which goes to 8115 field 3. Expert refuses mode 1 without an object ("Kein Kommunikationsobjekt ausgewählt").
- **14031 (text).** The text goes to 8116 field 3. The position (field 6) goes to field 2 of 8116 and of 8117. Field 5 changes nothing.
- **14032 (command).** It is keyed by its 14031 ID and laid out as a logic command (20200): object, operation, value, entry type. Operation 0 sets a value (8117 kind 1). Operation 1 copies an object's value (kind 2; the value is then the runtime object). The entry type changes nothing.
- Lists from 1,000,000,000 are QuadConfig's own; QuadConfig generates them again.
- Vendor sample benchmark: 21 open findings.

### Cameras

Controlled experiment `experiments.py cameras`: a camera, a camera archive on it, and a logic block, with 11 variants.

- **15000 → 1040.** The key, host, path, width, height, quality and interval are copied. Trailing spaces in the path are trimmed. The mode is stored one higher. Source field 8 is not compiled (runtime field 7 stayed 200). User name and password are compiled when field 13 is 1; Expert refuses field 13 = 1 without them. The name is not compiled.
- **16100 → 8024.** Keys, number, parameters and size are copied. The camera becomes its runtime number. The name is not compiled.
- **Logic.** `20200|…|0|2|<16100>` stores an image in the camera archive (runtime 6005 class 5, kind 3).
- **IDs.** Cameras keep the source ID that their key `CAM<ID>` names; camera archives keep the one that `TRANS_CAMARCH` or their key `CAMA<ID>` names.
- Vendor sample benchmark: 17 open findings. Logic, settings, lists and QuadClient registers equal the reference; what remains are the diagrams, the visualisation images, the HomeServer menu visualisation and the `malformed_binding` count read from both files.

### Diagrams

Controlled experiment `experiments.py diagram`: a data archive with two members and one diagram (25201, 99 fields, in the vendor sample's layout with synthetic texts). 78 variants each change one field. The run took about 25 minutes; every compilation took about 21 s.

- **Records.** One diagram compiles to five runtime records with the same number: 8090 (members and flags), 8091 (texts), 8092 (size, time axis, fonts), 8093 (colours) and 8094 (flags).
- **Colours.** Source decimal 0xBBGGRR becomes runtime hex RRGGBB. Fonts are indices (0 = 6x10, 1 = 6x13).
- **Lines.** Line 1 is complete (member, text, colour, flags); Expert refuses a diagram whose first line is empty. Lines 2–6 compile only colour and one flag.
- **Not compiled.** The name, the line labels and several fields change nothing.
- **Transformations.** Field 63 becomes (value + 1) / 10. Field 6 and field 18 are stored one higher. Field 64 chooses between an own colour and the colour of line 1.
- **Vendor check.** The vendor sample's diagram is rebuilt from its runtime field for field, except the name. Runtime fields that no source field was seen to change are checked against their fixed value and reported if they differ.
- Vendor sample benchmark: 8 open findings, all visualisation (QC visu images, HomeServer menu).

### Independent demo projects, IP telegrams, needs list

Two demonstration projects published by the vendor were added to the local corpus. They stay local; only counts are published.

- **Demo project A, first run (40 findings).**
  - Internal objects with a group address were written without it, and Expert refused the project ("Ungültige Gruppen-Adresse", 5 times).
  - System objects carry a group address and gateway flags (runtime 4000 fields 4, 20, 21). The template rows stop at field 13, so the fields are appended.
- **IP telegrams.** Controlled experiment `experiments.py ip_telegram` (40 variants), checked against demo project A:
  - **22500 → 8140.** Address and port are copied. Field 6 is stored one higher. Fields 2, 3, 9 and the name are not compiled. Field 5 = 1 is refused.
  - **22501 → 8141.**
    - Type 2 or 3 → runtime 1 with the text.
    - Type 4 → runtime 2 with `%.<decimals>f` and the object.
    - Type 5 → runtime 3 with `"B"`.
    - Type 1 is not compiled.
    - Field 8 → runtime field 5.
  - **22000 → 8150.** Port, network and mask are copied. Field 7 is stored one higher; 2 is refused. Field 6 = 1 adds a record 8153.
  - **22004 → 8151.** Type 2 → 1 (text), type 4 → 4 (object), fields 8–11 → 5–8.
  - **Numbering.** The runtime number of a telegram is its line position among the header and part lines together. The demo project writes each telegram followed by its parts (1, 3, 5, …). In the experiment the second header came right after the first one, so it got number 2. The first expectation (4) was contradicted and the rule corrected.
  - **Commands.** `20200|…|0|11|0|<22500>|0` → 6005 class 8 kind 5 (telegram number). `20200|…|0|7|<19001>|0` → 6005 class 2 kind 1 (list number).
  - **List entries.** `19002|list|0|11|index|0|0|0|<22500>|0` → 4011 `list|index|0|8|5|n`. A list entry is a command from the class field on.
- **Needs list.** `prg_to_hs3.py --needs` names the design (8012) and the logic modules (6001) that the installation lacks. `--design-dir` and `--hsl-dir` take them from the user. A supplied design goes before an installed one. A supplied module goes before a rebuilt candidate and is compared with the definition in the input.
- **Results on demo project A.** 26 open findings from the HST alone; 16 with the design folder supplied. What remains is visualisation elements, the HomeServer menu, two user fields, the debug page setting, 8120 and the object gateway's extra entries.
- **Demo project B.** The original does not compile in Expert 4.4: the check reports an error in the QuadClient configuration. It is a research case.

### Audit: how generic is tool 03

See [audit-tool03-generic.md](audit-tool03-generic.md).

- **Real installation**, through the complete workflow:
  - 0 Expert errors;
  - all objects equal;
  - logic isomorphic, with 4 instance keys unjudged;
  - QuadClient rights equal;
  - open findings: two user flags that Expert sets itself, and the intended placeholders.
- **Template cleanup.** The IP telegram families were not removed from the template before being rebuilt. This is fixed, and an invariant test now covers every content family.
- **Verdict.** Generic for Expert 4.4 projects within the families seen so far. It is not yet generic for the HomeServer menu visualisation, QuadClient image elements, an unsupplied custom design, other Expert versions, or families no corpus project has shown.


### Demo project C: a public vendor project as an independent test

- **Source.** The vendor's download area publishes a URL endpoint demo project without a login (Expert 4.7, 2018). The other sample projects in that area need a vendor account; they are not used here. Repositories with Expert projects were not found: public repositories hold logic modules only.
- **Preparation.** As published, the original does not pass Expert 4.4's check, because three settings are left blank on purpose. A local copy has only these settings filled: object gateway on, an administrator password, a valid web server port. Nothing else is changed.
- **Gaps found and fixed:**
  - **No design.** A program without 8012 got the template design. The template design records are now removed, and users get start point 0 with no start page.
  - **Internet access.** Runtime value 5 ↔ source value 7.
  - **Object gateway entries.** Runtime 8180 fields 2–16 hold five entries of three texts. They map to source 10044 from field 9: per entry one flag (fields 9, 13, 17, 21, 25) and three texts. Fields 7, 8 and 29 are 1 in both vendor projects with entries. Without entries, the template line is kept.
  - **User field.** Runtime 8005 field 24 ↔ source 13001 field 21. On the real installation, 8005 is now equal too.
- **Results.**
  - Demo project C: 24 → 5 findings. One archive member differs; the other 4 are decoder notices identical on both sides.
  - Demo project A with its design supplied: 16 → 14.
  - Real installation: 3 findings (8013 field 7 and the intended placeholders) plus 4 logic instance keys, unjudged.

### A newer Expert: 4.13 next to 4.4

Question: does the tooling work with HST exports of newer Expert versions? No public installer for 4.7 exists; 4.12 and 4.13 are public. Expert 4.13 (build 4.13.0.250731, firmware 207) was installed in a separate Wine environment with `expert_env.py setup --installer`. The 4.4 environment is unchanged.

- **Setting up 4.13 under Wine.** Five fixes in `expert_env.py` and `expert_check.cs`:
  - The installer holds one `experte.dat` per language, and 7z keeps the last one (Italian). Setup now writes `language=de`.
  - 4.13 does not maximise its window. A project counts as loaded once the title names the project file.
  - A hidden progress form (`FProgress`) no longer counts as a message box.
  - The file export is on the tab "Über USB-Speicher" with the radio button "Als Datei:" (4.4: tab "In Datei speichern"). The tool checks the tab and the radio button before "Starten". The tab "Über Netzwerk" is never used.
  - The dialog's message list is a list view. The success message reads "Daten erfolgreich übertragen".
- **Project format.** 4.13 saves projects as `.hs4`: the same source record codes, without the header and sections of `.hs3`, with a `99999` line first. It opens older projects only through "Projekt importieren" (a ZIP). Under Wine the import of demo project C stopped without a message.
- **QuadClient under Wine.** The 4.13 sample project did not convert:
  - Terminals without `usertype` are refused. QuadConfig reads a missing value as 1 and writes it on saving.
  - Plug-in instance files that QuadConfig creates on saving are missing.
  - QuadConfig's GUI does not work under wine-mono 8.1 (a grid component's licence check needs SHA-1 RSA).

  For the test, the QuadClient configuration of a local copy was set aside. The HomeServer part then compiled: 313 internal objects and 157 logic blocks.
- **HST layout of 4.13.** One flat archive with no `info.dat` and no nested `hs.dat`:
  - `project/stamm.dat`, `putemerg.dat` and the `dat/` tree;
  - a `<file>.hash` member per record file (SHA-256);
  - the password records in their own files (`stammpw.dat`, `putemergpw.dat`).

  `stamm.dat` has the same record format with comments. `hst_audit.read_hst` (used by steps 03 and 04) now reads both layouts, checks the hashes and adds the password records.
- **Tooling on a 4.13 HST.**
  - Reading: 6177 records, all hashes correct.
  - `versions.py` recognises firmware 207 and lists 36 record types whose layout differs from 4.4 (more fields, or new families such as 8010, 8039, 8042, 8401–8410).
  - `--needs` names the design and five logic modules missing from Expert 4.4.
  - With `--allow-unverified-version` the generator writes a 4.4 project and reports 778 problems, mostly runtime fields with no known source field.
  - Expert 4.4 cannot load the supplied 4.13 modules: their header has an extra version field, and they are newer than 4.4.
- **New information in newer runtimes.** 4.13 compiles the object names and list names into the runtime records (for example object field 15). A newer HST holds information that a 4.4 HST lacks.
- **Conclusion.**
  - Reading, version detection and the needs list work for 4.13 HSTs.
  - A complete rebuild needs a profile for the newer version: its field layouts, a writer for the `.hs4` source format, and compiling with that Expert.
  - Rebuilding a newer program as a 4.4 project fails as soon as it uses modules or features newer than 4.4.
- **Side finding.** The 4.4 layout table lacked 1072 (3 fields, measured on the 4.4 references); added.

### Rebuilding a 4.13 project (.hs4) and what Gira documents about moving to newer versions

**What Gira documents.**

- *Readme of the 4.13 setup.* The readme ships with Expert. Its order for a firmware update is:
  1. note the firmware version;
  2. back up the remanent memory;
  3. archive the project in the old Expert;
  4. install the new Expert and import the archive ("Projekt importieren");
  5. install the new firmware;
  6. transfer the full project with the new Expert.

  Gira's only route between versions is therefore archive → import. No converter for source files or HSTs exists.
- *Release notes 4.13.0 (partner.gira.de).* Nothing in them on the project format. Two points matter here:
  - Several features are supported for the last time in 4.13: HSL 2 modules, week timers, the HTML 3.2/Ajax visualisation and the HS Client, ISDN, SNMP, and some KNX interfaces.
  - Logic modules can now be written in HSL 3 with Python 3.

  A program that uses those features cannot be moved past 4.13.
- *QuadConfig manual (shipped, V 4.11).* QuadClient content (plug-ins, templates, symbols) must be imported into each Expert installation with "QuadClient Import". The symbol selection dialog exists from 4.7.
- *Not read.* Expert names its online help at hs-help.net. That host could not be read from this environment.

**From the 4.13 HST to a project that 4.13 accepts.**

- **Design.** 4.13 ships each design's icons as `ico.zip`. Projects hold them unpacked in `ico/` and hold no `ico.zip`. Without the unpacked icons, Expert asks to delete the "missing" symbols. The generator now:
  - unpacks `ico.zip` (`unpack_design_icons`);
  - counts the icons in it as installed (`design_images`).
- **Project folder.** 4.13 keeps a project as `Projekte/<name>/<name>.hs4`, with its data next to it in `<name>/`.
- **Scenes.** 19101/19102 occur only in 4.13 templates. Their actors name objects by number. Kept from the template they named objects that the generator numbers anew ("Aktor enthält ungültiges Kommunikationsobjekt"), so they are now left out and reported. Scenes are not yet rebuilt from the input.
- **Passwords.** A 4.13 HST leaves the user's password empty in `8005` field 4. The password is in `stammpw.dat` as `8010|<user>|"<password>"` (one of one users in the vendor sample). Without it Expert reports that the password does not meet the requirements.
- **Objects (runtime `4000`, 26 fields in 4.13).** Measured on 313 of 313 objects of the vendor sample:
  - field 14 = source field 9;
  - field 15 = the object's name (the last part of the source name, after its folder);
  - field 16 = source field 10;
  - field 22 = the source object number.

  The generator now uses the name and both fields, and keeps the source number. Template system objects are matched by source number, not by position: projects created with different Expert versions hold different system objects (a fresh 4.13 project and the 4.12 sample share 27 of 38 by number).
- **Expert 4.13 check under automation.** The check writes no count in the status bar:
  - the messages are a list view below the page, where error rows carry icon 0 and warnings icon 3;
  - a clean project gives a box "Keine Fehler gefunden.".

  `expert_env.py check` and `expert_check.cs` read both.
- **Result on the vendor sample (4.13 HST → .hs4 → Expert 4.13 → HST).**
  - The generator reports 75 problems (was 877).
  - Expert 4.13 reports 0 errors, plus one warning: a KNX interface is announced as discontinued.
  - The export through "Über USB-Speicher → Als Datei:" passes the structure check.
  - Audit against the original export:
    - 69 of 86 record types have equal counts, and 47 of 81 are line-for-line equal;
    - 267 of 313 objects are identical, and the rest are mostly the system objects that differ between Expert versions;
    - logic, lists and the visualisation differ, because these still use the 4.4 mappings.
- **Still open for a full 4.13 profile.** The field layouts of the other changed record types (lists, logic, visualisation, 8039/8042, 8401–8410) and rebuilding scenes.

## Step 05: the HST upload — 2026-12-06

Goal: put an HST on a HomeServer without Gira's HS Transfer program, so that a recovered project can be transferred with the same open tools that made it.

- **Source of the protocol.** The 4.4 firmware that ships with Expert was analysed offline; nothing of it is in the repository.
  - The upload is an admin request with a handle and a signature, like the read requests of step 01.
  - The body is one frame: a 4-byte length, a ZIP and a 32-character signature over the ZIP. While receiving, the device sends progress marks.
  - The device unpacks the ZIP only after the whole frame has arrived and the signature is correct. It then checks the transfer version (145), stores the project files and answers with a signed ZIP holding `prot.dat` (`WRITE OK`, or an error such as `CHECK ERR`). Then it restarts.
  - Marker files in the ZIP make the device restart, delete the retentive memory, accept firmware or answer with a download. None of them are in an Expert export.
- **The HST is already the frame payload.** An HST's `hs.dat` is exactly the ZIP the device expects. HS Transfer holds none of the marker names, so it sends `hs.dat` unchanged. In `info.dat`, `HS1` and `HS2` are both the MD5 of `hs.dat`, checked on two Expert exports.
- **Tool.** `05-transfer/hs_transfer_upload.py` checks the HST offline (layout, hashes, optional signature, known members only, no markers), downloads a backup through the step 01 read protocol, asks for a typed confirmation, sends `hs.dat` and accepts only a correctly signed report with `WRITE OK`.
- **Tests.** Offline only, against a simulated HomeServer: acceptance, refusals, a forged reply, and one run over real sockets. Both Expert 4.4 HSTs at hand pass the check; a 4.13 HST (flat layout, firmware 207) is refused.
- **Open.** No upload to a real device yet. The protocol of newer firmware (4.13) has not been examined.

## Step 06: Expert 4.4 project → Expert 4.13 project — 2026-12-06

The `.hs4` writer was first part of the step 03 generator: it wrote a 4.13 project when its template was one. Converting an existing 4.4 project is a task of its own, so it is now step 06. The `.hs4` format moved to `06-conversion/hs4_source.py`, and step 03 uses it from there.

Method: convert the Expert 4.4 vendor sample, let Expert 4.13 (under Wine) check it, read its `error.log` and its check list, and change one rule at a time.

- **Container only.** Expert 4.13 reads the records, then stops at the QuadClient part: "Die Funktionsvorlage für die Funktion … wurde nicht gefunden" for every function, then "Fehler beim Öffnen des Projekts aufgetreten." 4.13 looks for templates and plug-ins in its own `quad` folder, not in the project's `qc_hst`/`qc_hsp`. With them added there, as QuadClient Import does, the project opens.
- **Container only, QuadClient part set aside: 30 errors.**
  - 27 × "Ungültige Tags (Endpunkt)": 4.4 names the role of a system object with tags in fields 9–11, while a blank 4.13 project leaves them empty (fields 12–13 `1`). Cleared: 0 left.
  - "Kein gültiger Geräte-Typ ausgewählt": `99997` field 5 is 0 in every 4.4 project seen, and 2 in a blank 4.13 project and in its vendor sample. Set from the blank project: 0 left.
  - 2 × "Das verwendete Passwort erfüllt nicht die notwendigen Voraussetzungen": 4.13 has stricter password rules, and it does not open the transfer dialog until they are met. This is the user's choice; the tool reports it.
- **System objects.** 4.13 has 5–51 where 4.4 had 5–40:
  - 8 objects are gone (ISDN, ISDN lock, DynDNS, NTP);
  - 10 are new;
  - several are renamed;
  - objects 37 and 38 swap their names (serial number, project ID).

  The converter keeps IDs, adds the new objects, clears the tags of the dropped ones and reports every renamed object. Which runtime role 37 and 38 have in each version is not known.
- **Settings.** Six settings records gained fields in 4.13. The blank project's values are appended.
- **Result.** Expert 4.13's check leaves only the passwords, a notice that the KNX interface is discontinued, and the QuadClient error that every project gets under Wine (QuadConfig's licence check needs SHA-1 RSA). With test passwords and the QuadClient part set aside, the export passes the structure check. Against Expert 4.4's export of the same project:
  - all 292 objects are present, plus the new system objects;
  - 117 logic blocks and 78 links in both;
  - 66 of 84 record types have equal counts. The rest are QuadConfig's generated records, design texts of a design not installed in 4.13, `8023` (from `10020`, which 4.13 does not compile) and records new in 4.13.
- **Side fix.** `expert_env.py` now stops at once at "Fehler beim Öffnen des Projekts" instead of waiting for its 120-second limit.
- **Open.** Compiling the QuadClient part (on Windows), other projects, and the runtime role of system objects 37/38.

## Step 03: a version-aware dependency catalogue — 2026-12-06

Goal: before a project is rebuilt, tell the user which source files it needs (designs, logic modules, QuadClient packages), which of them are standard in which Expert version, and which are available locally. Basis: an inventory of the six Expert installers (4.0, 4.3, 4.4, 4.5, 4.9, 4.13), made by the repository owner with `expert_catalogue.py` (now in `03-reconstruction/catalogue/`, with `Expert-Catalogue.bat`). Only metadata is kept.

Observed:
- **Script output reproduced.** Run on Linux on the 4.4 installer, the script gives the owner's Windows output field for field for 199 modules, 20 designs and 79 packages. Two things needed handling:
  - the installers are now taken in Windows order;
  - the design file lists are sorted as Windows sorts paths, case-insensitively. That order enters `tree_sha256`.
- **Raw is not runtime.** `definition_sha256` hashes the rows as written: comments, spacing and extra fields included, and HSL rows lack the module ID. It therefore differs from the definition compiled into a PRG.DAT. The script now also writes `runtime_sha256` over `logic_library.norm` rows, which is equal for the file and the compiled definition.
- **Without the installers.** A definition known only by its raw hash is still recognised through an installed or supplied module file. When the file has that raw hash and defines the module as the input does, the input holds that standard definition. Only a definition that is in the PRG.DAT alone needs the runtime hash. That hash was propagated to every definition whose ID and raw hash equal a 4.4 definition: all of 4.0–4.5, 186 of 201 in 4.9 and 181 of 246 in 4.13.
- **Language variants.** Three 4.4 modules exist in `logic/de` and `logic/en` with different definitions. They are kept as separate variants.
- **QuadClient packages.** The package file hash differs between every pair of versions for all 407 packages. The members of each 4.4 `.hst`/`.hsp` equal its unpacked `data` folder (79 of 79). So the script now also writes a content hash over the members, which identifies a package across versions and against an installation.
- **Size.** The script's per-archive JSON is 598 KB, and its deduplicated form 424 KB. The catalogue is 89 KB. The size was reduced by:
  - one entry per distinct definition, with a version bit set;
  - 128-bit fingerprints;
  - no paths, installer names or per-archive file lists.

Assumed, not verified:
- version keys taken from archive names;
- completeness of any inventory: none is verified, so a module missing from the catalogue is *unknown*, never *custom*;
- that 4.13 HSL files compile by the 4.4 rules;
- that Expert prefers a project's `hs_logic` module to an installed one with the same ID. The experimental rebuild relies on this and is marked as such.

Merged with the dependency step of `dependencies.py` (developed in parallel): that is the only interactive step. The catalogue classifies its items (`catalogue_class`, `expected_versions` in `WORK/dependencies.json`) and gives the `--needs` checklist; a separate `--interactive` mode was dropped.

Tests: 23 unit checks (`catalogue_lookup.py`) and 35 integration checks (`test_dependencies.py`, synthetic data only). They include:
- that the generated project is byte-identical with no catalogue, the catalogue, or a newly imported version;
- an end-to-end run of the inventory script on a ZIP.

## 2026-12-07 — Recovery window: guided recovery, tunnel option, later Expert versions

Goal: make the toolkit usable for an owner who does not know the PRG.DAT, HST, HS3 or HS4 formats, without a second reconstruction engine: the window only orchestrates the existing tools.

Built:
- **Guided recovery** ([gui/workspace.py](../gui/workspace.py)): one recovery folder per recovery, with the original download, the decoded program, supplied files, one step 03 work folder per run, the HST files saved in Expert and the reports. `workspace.json` keeps fingerprints of every step's inputs; a changed input makes that step and the later ones outdated, and a closed recovery continues where it was.
- **Five separate levels**: download intact, project rebuilt, accepted by Expert, same structure as the original, tested on the HomeServer. "Ready for transfer" (with Gira's software) only after the first four.
- **Dependencies**: a checklist (available, missing, different version, not checked); the experimental rebuild only after an explained, explicit choice, withdrawn when the list changes.
- **Fixes found on the way**: tab 3 with a decoded JSON failed (no `--reference`); the project panel could lose its result when two files were chosen quickly; folders did not open on macOS.
- **Detection**: Expert's version from `experte.exe`'s version resource (4.4.0.313 and 4.13.0.1044 read from the installed programs), Documents through the Windows known folder (OneDrive), the firmware of a PRG.DAT for the migration compare.
- **Tunnel option** (tabs 1 and 5, off by default): also `127.x` for a tunnel ending on the computer; still never a host name or public address.
- **Later Expert versions**: logic modules whose exact definition only a later catalogued version ships lead to "Recommended use: Expert X". On the 4.4 vendor sample: no recommendation, as expected.

Observed with Expert 4.4 under Wine, through the recovery folder: rebuild (exit 4), Expert check 0 errors, export, audit. The audit of that demo input reported 8 findings, and the window said "do not transfer".

Not verified: the guided recovery on Windows with a real installation; a project that really uses modules of a later version; the tunnel against a device (not tested live by design).

Tests: 31 workspace scenarios, 15 window workflow checks (skipped without a screen), 23 window core checks, 2 catalogue checks for later versions, 1 extractor test for the tunnel option.


## 2026-12-07 — Expert installer unpacked without installing

The Expert download from Gira is a ZIP around an NSIS setup `.exe`. [expert_unpack.py](../03-reconstruction/expert_unpack.py) (and **From installer…** in the window) opens it with 7-Zip, never running it, into `HS+FS Experte <version>`. Layout measured on 4.4 and 4.13: the program files at the top (`experte.exe`, `dat/logik.dat`, `hsv/<language>/*.hspt`, `designs/`, `quad_config/`), the documents part under `$DOCUMENTS/Gira/HS+FS Experte <version>/` (the bundled `logic/*.hsl`: 112 in 4.4, 164 in 4.13), and `$APPDATA`. The installer's `$PLUGINSDIR` is left out. Unpacking took about 11 s (4.4) and 26 s (4.13, from the ZIP) here.

`logic_library.documents_dirs` now also looks in `$DOCUMENTS/Gira/<folder>` of such a folder. On a demo project, all 11 logic modules were *available* with the unpacked 4.4 folder. The door-communication modules 16914, 16916, 16918 and 16930 are among the bundled `.hsl` files of 4.4 and 4.13: Gira standard modules, not custom ones.

Not verified: 7-Zip versions other than the one here; unpacking on Windows itself (the CI runner's 7-Zip runs the synthetic test).

Tests: 6 checks (`expert_unpack.py`, a synthetic 7-Zip archive standing in for the installer), 1 window check.

Then, on request: everything the window makes now goes into one folder `Data` next to the tools, instead of Documents and the step folders: `Recoveries`, `Downloads`, `Decoded`, `Projects`, `Backups`, `Expert` and `window-settings.json` (the old settings file is read once). `/Data/` is gitignored. The test runs use their own `Data` folder, and a check makes sure none is made in the repository.

Fix after a report from Windows: renaming the freshly unpacked folder failed with "access denied" (WinError 5), most likely a virus scanner still reading the new files. 7-Zip now writes straight into the final folder, nothing is renamed, and a mark file written last tells a finished folder from an interrupted one (which is completed by unpacking again). The folder is now named after the version only (`Data\Expert\4.4`), which keeps paths short; `logic_library` finds the `$DOCUMENTS` part in such a folder too.

Next report: with an unpacked Expert, every QuadClient template, plug-in, symbol and design stayed *not checked*. `dependencies.quad_root` only knew the installed layout (`users/<Public|user>/Documents/Gira/<folder>/quad`). It now also takes `$DOCUMENTS/Gira/HS+FS Experte <version>/quad` of an unpacked installer. On the demo project all 49 QuadClient items then became *available* with the unpacked 4.4.

Then: the symbol `5-100_mnu_btn_ico_aussen.xaml` was reported *missing* although Expert 4.4 ships it (`quad/client/design_*/icons*.zip`). Installed icons are indexed without their symbol package prefix (`5-100_`), but the project named the icon with it. The check now also looks the icon up without the prefix. QuadClient template 1-120: Expert 4.4 ships version 2.1.140715 and 4.13 version 3.2.240222, so a project made with a newer template reports *different version* against 4.4; that is expected, not a fault of the check.

## 2026-12-08 — Dependency catalogue: 13 Expert versions

The owner inventoried the Expert installers 4.0, 4.1, 4.2, 4.3, 4.5, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12 and 4.13 with `Expert-Catalogue.bat` and sent the report (metadata only). It was merged into the shipped catalogue with `import_catalogue.py --base`: the 4.4 inventory stays, no version membership of any existing entry was lost (checked per entry), and identical definitions are still stored once with a bit per version. The catalogue built on the owner's computer alone lacked 4.4, so it was not used as such.

Now every logic definition of every version has a runtime fingerprint, and every QuadClient package a content fingerprint and its version number. Example: template 1-120 is 2.1.140715 in 4.2–4.5, 2.1.170727 in 4.7–4.8, 2.2.190205 in 4.9, 3.0.190611 in 4.10–4.11, 3.2.220712 in 4.12 and 3.2.240222 in 4.13. All 27 test suites pass with it, including the check that the generated project does not depend on the catalogue.

Then, on request: the advice now names the best Expert version, not only a later one. Logic modules (exact runtime fingerprint) and QuadClient templates (version from `CLIENT_PROJECT.XML`) are counted per catalogued version; the version that ships most of them is recommended, and what it lacks is listed per other version ("Additional from Expert 4.8: …"). On the owner's latest program download all 91 counted parts (logic modules and templates) belong to Expert 4.4, the version the project was made with: no additional parts.

## 2026-12-08 — Step 06 as a project updater: update check with the catalogue

With 13 catalogued Expert versions, step 06 now reports what moving a project to Expert 4.13 changes, not only the container and settings. `06-conversion/project_update.py` (read only) takes the project's own Expert version from its parts (the catalogued version that ships most of its logic definitions and QuadClient packages), compares every logic module a block uses with Expert 4.13's definition, and, for a changed module, checks every link of every block against the new inputs and outputs. QuadClient packages are compared by version (and by slots and parameters with the 4.13 quad folder), the design by name.

- On the owner's latest program download (Expert 4.4): 80 of the 85 module definitions are unchanged in 4.13; 5 changed (two selection switches gain an input, a power function changes an input, sunrise and sunset get another formula), but no block of the project uses them. All six QuadClient templates and both weather plug-ins have newer versions in 4.13.
- On a project rebuilt from Gira's sample: 10 of 11 modules used by blocks are unchanged, one changed module keeps every link valid, 16 QuadClient packages change version and the D1024V design is not shipped with 4.13 (last in 4.11). The project's parts are those of Expert 4.0, while its header names 2.8.
- The converted `.hs4` itself is unchanged by the check; the next measurement is an Expert 4.13 export of the owner's converted project, audited with step 04 in migration mode (logic isomorphism by source object ID).

Then, on request: the owner gives the Expert 4.13 installer as downloaded (or its folder) and step 06 uses it. `--expert` now takes the ZIP or setup `.exe` too; it is unpacked into `Data/Expert/4.13` with `expert_unpack.py` and never run. Measured first on the projects in the 4.13 test installation: Expert 4.13 rewrites `hs_dat/logstruc.txt` whenever it saves a project, but keeps the project's `hs_dat/logik.dat`, also after its own *Projekt importieren* (only projects made new in 4.13 hold 4.13's `dat/logik.dat`). Step 06 therefore replaces `hs_dat/logik.dat` with 4.13's only when every logic block keeps its links, keeps it otherwise (or with `--keep-logic`), and leaves `logstruc.txt` to Expert. On the project rebuilt from Gira's sample, run from the 4.13 installer ZIP: unpacked in about 10 seconds, 10 modules unchanged, one changed with every link valid, so the converted project got 4.13's logic modules. Open question for the owner's test: whether Expert 4.13 compiles with the project's `hs_dat/logik.dat` or its own. Tests: 4 new checks (replace, keep on request, keep when a link breaks, refuse a folder that is no Expert).

Then, on request: step 06 should be a real updater that does better than Gira's import and converts logic links. Measured on all modules of Expert 4.4 and 4.13 (built-in and bundled HSL): Gira adds inputs at the end (9069, 9070), fills in a missing definition row (9076), changes an input default (18052 input 2: 0 → -1), renames a port at the same place (9049 input 3 "Trigger" → "On/Off" since 4.0) and changes formulas and internal state (9049, 9069, 9084, 9085). No input was removed or moved. New `06-conversion/logic_update.py` plans every changed module: ports matched by name (logstruc.txt of both versions in the project's language, the HSL 5000 line) or position; links and constants follow their port; an input a block left at its default keeps the old default as a constant; a removed port in use is a problem. Step 06 applies the plan to the blocks and takes 4.13's `logik.dat` only when every block can be carried over. On a copy of the rebuilt sample project with 4.4 definitions and blocks of 9069 and 9076 added: both carried over (new input 3 of 9069 at its default 0, formula change reported). Tests: 11 checks in `logic_update.py`, 1 more end-to-end in `hs3_to_hs4.py` (a changed default kept as a constant).

Then, on request: no functionality may be lost beyond the logic, above all the QuadClient links. Compared all templates Expert 4.4 and 4.13 both ship: 4.13 adds slots and parameters (PIN, state, scenes), adds variants (1-107: 3 → 8), renames a parameter (1-108 `par_minxvalue` → `par_minvalue`), drops one (1-107 `par_position_rm`), turns yes/no parameters into choices (1-118 `par_use_state`, 1-125 `par_modify`) and changes defaults, many of them only icons. New slots carry `used_on_subtemplate` (counted from 1). New `06-conversion/quad_update.py` checks every function and carries it over; step 06 writes only the changed attributes. On a project rebuilt from a real program download (79 functions): 3 fan functions would have lost their feedback link in 4.13 (`True` read as 0 by a choice), now converted to `1`; no link lost. Step 04's migration mode now judges the QuadClient by function: every reference connection must be in the export, parameter values compare yes/no = 1/0, and parameters of one template version only are version-specific. A 4.13 export with the QuadClient compiled is still needed (Windows). Tests: 11 checks in `quad_update.py`, 2 more in `migration.py`.

Then, on request: the converted `.hs4` must be complete enough to use directly, users and passwords included (the conversion runs locally). Measured: step 06 already copies every user record (`13001`) unchanged, and an Expert 4.13 export of the converted project holds the source passwords. What blocked direct use was the password policy. Expert 4.13 keeps it in settings record `10001` fields 13–14, which projects made before Expert 4.5 lack; the blank 4.13 project has `1`, `0` (the 4.5+ rules), so every older password was an error. Flipping each field of every settings record in turn and then bisecting found that only `0`, `1` together (each alone does nothing) is the setting *Passwortsicherheit*, which Expert 4.13 offers only for projects made before 4.5. With it, the check reports no password error; with a QuadClient configuration present, a weak password is shown as a warning only (3 errors → 1, the remaining one being the QuadClient configuration under Wine). An export with this setting and the original passwords differs from one with strong test passwords only in the password table and the timestamp. Step 06 now writes `0`, `1` for such projects, reports it as an assumption, and keeps the 4.13 rules with `--new-password-rules`. Tests: 3 new checks (setting written, option, a 4.5+ project keeps its own setting) and users carried over unchanged.

## 2026-12-08 — QuadClient of Expert 4.13 compiles under Wine

Question from the owner: why does the QuadClient part not compile under Wine? Expert runs `transfer.exe` (QuadClient compiler), which always starts QuadConfig (`config.exe`) first. Two gaps of wine-mono 8.1 stopped QuadConfig:

- `RSACryptoServiceProvider.VerifyHash` accepts only an OID, not a hash algorithm name. QuadConfig's property grid checks its licence with `VerifyHash(hash, "SHA1", signature)`, so it failed with "SHA1 is an unsupported hash algorithm". .NET maps the name to its OID first.
- Mono's `System.Windows.Forms` has no resource `System.Windows.Forms.resources`, so the property grid's toolbar texts failed with `MissingManifestResourceException`.

`03-reconstruction/mono_fix.cs` patches wine-mono's own assemblies in the Wine prefix (originals kept); `expert_env.py` applies it for Expert 4.13 and later. Not for 4.4: there QuadConfig then works and shows an "Addon Import" dialog for symbols its client lacks, a check that the crash had hidden.

With QuadConfig running, its upgrade of a configuration saved before 4.12 (no `qcVersion`) turned out to be wrong in three ways:
- The user flag su="True" becomes role 1 (group member) and su="False" role 2 (group administrator): the rights are swapped, and the check fails with "no user with system administrator rights".
- It asks to add a user QCAdmin and always adds a top-level menu "Gebäudesteuerung".
- Remote rights are saved as 0.

Step 06 (`quad_format.py`) now writes the role itself (su → system administrator, else group member), drops su, and marks the file `qcVersion="1.0"`, so QuadConfig takes its ordinary upgrade path (one notice, no new user or menu). It reports remote rights, missing administrators, duplicate or non-ASCII login names.

Result on the converted vendor sample: Expert 4.13's check under Wine reports 1 error, the missing password of the Gira device portal for the weather forecast plug-in (new in 4.13, to be entered by the owner); with a test value, 0 errors, and the export contains the compiled QuadClient. Step 04 in migration mode against Expert 4.4's export of the same project: no judged difference; 292 objects equal, logic isomorphic, 56 QuadClient functions with 199 of 199 connections and equal parameters.

Finding on the way: Expert numbers runtime objects in the order of the object records in the project file, not by source ID (186 of 186 TRANS_KO entries agree with file order, 25 with sorted order; in 4.13, field 22 agrees 302 of 302). The vendor sample happens to be sorted. Step 04 now uses file order.

## 2026-12-08 — Step 06 on a real project: Expert 4.13 check, export and migration audit

On request: the full chain for the owner's own installation. Steps:
1. a fresh step 03 rebuild from the latest program download, with Expert 4.4 under Wine (0 check errors, compiled);
2. the step 06 conversion;
3. the Expert 4.13 check (0 errors) and export under Wine, the QuadClient included;
4. a step 04 `--migration` audit against the 4.4 export.

The first audit showed hundreds of differences. They came from four gaps, now fixed:

- **Object numbering.** Expert numbers internal objects (`11001`) and bus objects (`11002`) together, in file order (683 of 683 agree with 4.13 field 22). Step 04 read only `11001`; the vendor sample has no bus objects.
- **QuadConfig's own objects and logic** (IDs from 1000000000; RGBW conversion blocks, for example). Each QuadConfig version generates and numbers them itself: 15 objects in the 4.4 export, 30 in the 4.13 export. Step 04 now counts them per side and treats them as one kind of object in the logic and the QuadClient links. The logic is isomorphic.
- **QuadClient.** None of these is a loss; step 04 now judges them with `--export-quad` (the export's Expert templates), and step 06 counts the unused values.
  - 84 parameter values compiled empty by 4.13. The functions' own settings hide them in the 4.13 templates: the ON/OFF texts of 1-102 in +/− mode, and the preset temperatures of 1-122 with presets switched off. QuadConfig 4.13 drops such values on saving.
  - 15 links only in 4.13: five new slots of template 1-120, which QuadConfig links to its own objects.
- **Network settings.** A real defect of step 06: the 4.13 export had DHCP and no device portal.
  - Source `10006` field 34 is new in 4.13: 1 = DHCP, and the blank project has 1.
  - Field 4 changed its meaning. Expert 4.4 has *Internetzugang* with 8 values (ISDN, router, dedicated line). Expert 4.13 has *Portal* with 3 values: 0 none, 1 keep the connection, 2 only on request (its `lang.xml`).
  - Measured with ten controlled 4.13 compilations of a synthetic variant: runtime `8007` field 0 = 100 + value; the device portal `4047` is compiled only for 1 and 2; field 34 = 1 gives `dhcp;` in every address field; field 35 changed nothing.
  - Step 06 now writes DHCP off and maps 6/3 → 1 and 5/1 → 2. Step 04 now compares `8007` and `4047` by content, so a DHCP export is a finding.

After the fixes: **no judged difference**. 682 objects and 614 group addresses equal, logic isomorphic, every QuadClient connection of the 4.4 export present, network and device portal equal.

Other settings records differ in runtime content in the same way in Gira's own 4.13 sample, so the version causes them, not the conversion. Among them: user names and PINs move to the password records, and 4.13 compiles no daily sync time or interval for the time server. The weather plug-in note now appears only when its settings lack the portal password; this project has one.

## 2026-12-08 — Gira's own upgrade route compared with step 06

On request: step 06 must do at least as well as Gira's own route. The Expert 4.13 help names that route: archive in the old Expert, then *Projekt importieren* in the new one. Since Expert 4.12, older projects can only be imported, and the help names 4.11 as the version to come from. Opening an `.hs3` directly gives "Ältere Projekte können nur importiert werden".

**Route followed** under Wine, for Gira's sample project and the owner's project (rebuilt by step 03):
1. archive in Expert 4.4;
2. import in Expert 4.11.3 (official download, signed by Gira), save, archive with "Projekt+QuadClient";
3. import in Expert 4.13, save;
4. check in Expert 4.13.

**Wine workaround for the import.** Expert unpacks the archive with its 7-Zip and then moves the files into the project folder with one `SHFileOperation` call (`FO_MOVE`, `unzip\*.*`, `FOF_MULTIDESTFILES | FOF_NOCONFIRMMKDIR`) before the destination folder exists. Windows creates the folder. Wine 9 returns `ERROR_CANCELLED` (its `move_files` requires an existing destination, and with `FOF_MULTIDESTFILES` it moves only as many entries as there are destinations). Expert shows "Schritt 8: Fertig." and closes with an empty project folder. Workaround for the measurement: create the folder beforehand and use a local copy of Expert without that flag. Both versions behave the same way. Not automated in this repository.

**QuadClient templates.** Expert 4.11 does not ship the `0-x` templates of a 4.4 project. It reports "Die Funktionsvorlage … wurde nicht gefunden" for every function until they are imported (*QuadClient Import*; step 06's `--quad-import` does the same).

**Result, Expert 4.13 check of the owner's project.** Gira's route gives 5 errors. Step 06 gives 0. Gira's sample project: 5 errors against 1 (the weather plug-in password). Each error was traced by putting one of Gira's settings records into step 06's result:
- `99997` field 5 = 0: no device type.
- `26001` field 11 empty: the web server port of the project is lost.
- `10001` without *Passwortsicherheit*: the old passwords fail the 4.5+ rules.
- QuadConfig (already 4.11) maps su="True" to usertype 1 and su="False" to 2. The system user loses its rights, the other user becomes group administrator, and no system administrator is left ("Die Konfiguration für den QuadClient enthält Fehler"). Step 06 already maps su="True" to 3.
- The 16 warnings for remanent bus objects come from the same objects in both results. Expert listed them only when its check also found an error.

**Where Gira's route did better: changed in step 06 (v0.2.0).**
- **Object endpoints.** From Expert 4.11, `11001`/`11002` fields 9–13 are the HTTP endpoint of an object (help "K.-Objekte"): ID, description, tags, read and write groups. Expert 4.4 has `COBJ<id>` in fields 9 and 10 and a text in 11. On every object of both projects, Gira's import writes:
  - field 9: the group address with `_` for `/` for a bus object, nothing for an internal object;
  - fields 10 and 11: empty;
  - fields 12 and 13: `1`.
  Expert 4.13 compiles fields 9 and 10 into runtime `4000` fields 14 and 16. Step 06 kept `COBJ<id>` there, so the endpoints had other IDs. It now writes Gira's values and reports a dropped field-11 text; Gira's import drops it silently.
- **Status slots.** `10002` slots 4, 7, 8, 11, 12, 17, 18, 29 and 41 are 0 in Expert 4.13's blank project and sample, and Gira's import sets them to 0. Step 06 kept the old system objects there. It now clears them.

After the change, the owner's project has the same objects and status slots as Gira's result. The Expert 4.13 check gives 0 errors. Step 04 `--migration` against the 4.4 export finds no judged difference; the only changed unjudged item is the endpoint ID of the 614 bus objects.

## 2026-12-08 — Converted project on Gira's virtual HomeServer 4.13

On request: test the converted project on a HomeServer without touching the real one. Expert 4.13 ships `firmware/vm/hs-vm.iso`, a HomeServer 4.13 for VirtualBox or VMware (help "HS as a virtual machine"). The container has no hardware virtualisation, so QEMU ran it by software emulation (TCG, 2 CPUs, 2 GB, e1000 network card).

**What the image needs under QEMU**
- **Install.** Booting from the ISO installs onto a 2 GB disk and ends with "Please remove the installation medium and restart the system."
- **Disk controller.** The installed system's initrd loads `ahci`, `mptspi` and `virtio`, but not the IDE driver. On QEMU's default IDE disk it finds no `/dev/sda1`, its init fails and the system restarts in a loop. With an AHCI disk (`-device ahci` + `ide-hd`) it boots.
- **Console.** The HomeServer firmware starts only after Enter on the console ("Press ENTER to start"). For logging, the kernel and initrd were taken from the installed disk and booted with `console=ttyS0`, with the serial port on a socket so that Enter can be sent. The console then prints the device status (firmware, project, load status).
- **Network.** User-mode networking was set to the subnet of the VM's factory address, and DHCP gives the VM that address. To reach it from Expert under Wine, the address was added to the container's loopback and relayed with `socat` to QEMU's forwarded ports. A direct `hostfwd` on that address fails: slirp then keeps the address as the source, and the guest drops a connection that seems to come from itself.

**Transfer and result.** Expert 4.13 transferred a test copy of the converted project with *Über Netzwerk*, only to the VM:
- the copy's network settings point to the VM;
- the login was the factory login from Gira's help;
- a VM that holds a project accepts a transfer only from that project's users, so the VM was reinstalled for a new run. A copy of the clean disk now makes that a file copy.

Results:
- **Check:** 0 errors.
- **Transfer:** "Daten erfolgreich übertragen".
- **Load:** status OK.
- **Debug page** (a throwaway test user added to the copy):
  - no scan errors and no Stamm-Error;
  - no exception in `hs_main`;
  - logic and timers run;
  - remanent memory loaded.
  The only exception is the CA bundle download in `hs_admin`, because the VM has no internet.
- **Master data:** the section lists 68 record types with counts. 65 equal the Expert 4.13 export of the same project; the 3 user records have the test user extra.
- **Visualisation:** the browser visualisation logs in and opens the project's (empty) start page.

**Not tested here:** the QuadClient app and KNX.

**Firmware notes from the Expert 4.13 help.** From 4.10 the device must already run 4.9; from 4.7 it must be an HS4/FS4. A USB stick with `hs.iso` and "factory reset" can update an HS4/FS4 on 4.8 or older directly, but it erases all data. A downgrade is possible only to 4.8, also erasing all data.

## 2026-12-09 — Unpacked Expert on Windows lacks its library

Report from the owner: with an Expert 4.13 unpacked by **From installer…** (never installed), Expert 4.13 on Windows reported four door-communication logic modules (`.hsl`) missing in its `logic` folder and "Language files not complete", and QC Config could not open the converted project. The same project gave 0 check errors under Wine.

- **Cause.** Gira's installer puts Expert's library outside the program folder: `$DOCUMENTS` (logic modules, QuadClient templates and plug-ins, help, templates) in Public Documents, `$APPDATA` (settings) in the user's AppData. Expert looks for it only there. The unpacked folder keeps it inside `Data\Expert`; the Wine set-up (`expert_env.py`) already copied it into the prefix, which is why it worked there.
- **Fix.** The window now offers to copy the library there after unpacking, and before generating or converting with an unpacked Expert whose library is missing. It only adds files and never replaces one.
- **Second finding.** Step 06 counted every template and plug-in file in the project folder as needed (40 in this project). The QuadClient functions use only 6 templates, all shipped with Expert 4.13. It now counts only those used by functions (`tpl`) and plug-ins (`parent`), and lists the others as unused.

## 2026-12-09 — Step 06 without a hand-made blank 4.13 project

On request: the blank Expert 4.13 project step 06 needed (File → New in Expert 4.13, save) was the step most likely to stop a user. Step 06 takes from it only its `99999` line, its system objects (`11001` below ID 1000), the first record of each settings family (ID 0) and the device type (`99997`). These 83 records, measured from a blank project saved by Expert 4.13 under Wine, are now `06-conversion/blank413.json`. Left out: the random project ID (`99006`), the save information (`99996`, with a path and date) and the project's key (`27001`). Without `--blank`, step 06 writes a signed blank `.hs4` from them. The Expert 4.13 sample project of the installer was not usable instead: it is a 4.12 project, lacks system objects 41–51 and differs in most settings.

Check: the owner's project converted with the built-in values and with the real blank project gives the same 2711 records; only the date in the `99999` line differs.

## 2026-12-09 — UX audit fixes and a bundled theme

From a UX audit on request ([ux-audit-2026-12-09.md](ux-audit-2026-12-09.md)):

- **Tab 3** asks for the original PRG.DAT in a field (filled in when it is found) instead of a pop-up, and hands the rebuilt project on to tab 6.
- **Expert fields** all offer the same two buttons: **Browse…** for a folder and **From installer…**.
- **Tab 4** is filled in from tab 3 after a rebuild.
- **Theme.** The window uses the Sun Valley theme (sv-ttk 2.6.1, MIT licence), included in `gui/third_party` so that nothing has to be installed. If it cannot load, the window keeps the plain Tk look.

CI findings on Windows after the change: the theme needs the window passed explicitly (`set_theme('light', root)`); `tests/run_all.py` crashed printing a failing suite's output in the console's code page (now printed with replacement); and the Stop test could finish before it was stopped (the stand-in now runs longer).

## 2026-12-09 — QuadClient slots defined as `<internal>`

Report from the owner: step 03 stopped on template 1-120 (colour picker) as *differs*, although the version installed in Expert equals the project's. The check said that five slots the project connects were not defined (`slot_4byte`, `slot_4byte_rm`, `slot_color`, `slot_color_rm`, `slot_save`). They are defined, as `<internal id=…>` elements: slots that QuadConfig fills itself, which a compiled project also connects. The dependency check of step 03, the function check of step 06 and the update check of step 06 read only `<slot>` elements. All three now count both, and ignore commented-out elements. Checked against template 1-120 of Expert 4.4 and 4.13: all five slots are found. The GUI now also explains a stop at the dependency check in a window, and tab 2 hands the decoded PRG.DAT to tab 3.

## 2026-12-09 — Library of an unpacked Expert goes to the user's own Documents

Correction from the owner, who works on Windows with Expert unpacked, never installed: the library (`$DOCUMENTS`: logic modules, QuadClient templates and plug-ins, help) belongs in the user's own `Documents\Gira\HS+FS Experte <version>`, not in Public Documents. Public Documents was taken from the Wine set-up, where Expert also finds it. The window now copies it to the user's own Documents (where Windows has that folder, also in OneDrive); its settings (`$APPDATA`) still go to `AppData\Roaming`. Tab 6 looks for Expert 4.13's `quad` folder there too, and in Public Documents only when only that one exists. The Wine set-up (`expert_env.py`) is unchanged.

## 2026-12-09 — One folder per project and format

Report from the owner: after tab 3 had written `<name>.hs3` and its project folder `<name>` into `Data\Projects`, tab 6 refused to write `<name>.hs4` there, because the converted project needs a project folder of the same name. On request, each project now gets its own folder in the chosen folder: `<name> HS3` for step 03 (in tab 3 and the guided recovery; `<name> HS4` when step 03 itself makes an `.hs4` with Expert 4.12 or later) and `<name> HS4` for step 06. A name whose HS3 or HS4 folder exists already gets `-2`, `-3` in the guided recovery, as before.

## 2026-12-09 — Correction: the library belongs in Public Documents after all

Tested by the owner on Windows with Expert 4.13 unpacked: with the library in the user's own Documents, Expert 4.13 still reported the four door-communication logic modules missing. With the same `$DOCUMENTS` part copied to `C:\Users\Public\Documents\Gira\HS+FS Experte 4.13`, those errors were gone. This agrees with the official Expert 4.4 installation on Windows Server 2022 ([template notes](../03-reconstruction/QUADCONFIG-TEMPLATES.md)). Expert keeps the library in the shared Public Documents and the user's projects, backups and templates (`Projekte`, `Backups`, `Vorlagen`) in the user's own Documents. The change of the previous entry is undone: the window copies the library to Public Documents again, and its settings to the user's AppData.
