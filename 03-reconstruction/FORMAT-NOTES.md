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

The original source project may also have companion folders and files (e.g. hs_dat, quadconfig, visualization designs and project metadata). A standalone HS3 is not guaranteed sufficient for complete recovery. A private generator following this design rebuilt one 4.4 installation that was confirmed on its device (see the [audit notes](../04-validation/AUDIT.md#confirmation-on-the-device)). The public, experimental generator of this step ([prg_to_hs3.py](prg_to_hs3.py)) follows the same design.


## Additional compiler-confirmed observations (V4–V6)

- Source 10044 with zero-based field 5 enabled produces runtime 8180 (communication-object gateway). Runtime 4100 is archive-related, not the gateway.
- External object runtime fields 20 and 21 match the reference after gateway activation; their independent meaning is not fully established.
- Source external-object column 19 is the retentive-key enable gate; column 20 supplies the numeric key emitted in runtime field 19. V5 restored the 17 reference keys without treating them as object IDs. Preserve the actual numeric value; this does not restore stored remanent values.
- Preserve native system-object roles instead of adding duplicate IDs for the same roles. The V5 round-trip removed ten duplicates of template system objects and matched the ordinary runtime object table.
- Native QuadConfig companions include project.xml, experte/links.lst and transfer/co.lst, among additional registries and template packages. Source and runtime identifiers must be mapped coherently. The actual matching project directory and native QuadConfig open/save/export must be checked. Supplying the native template packages alone did not make QC appear in the V6 HST.
- The Expert transfer checkbox was actually enabled in the tested UI. The missing .NET 3.5 prerequisite prevented QuadConfig opening; whether this explains the missing export remains a hypothesis pending a positive control.

See [Windows compiler validation](../04-validation/WINDOWS-COMPILER.md).

*Historical (2026-12-03):* the subsequent Windows CI pilot reached the installed Expert GUI and QuadConfig Addon Import dialog. All six referenced template identifiers and slot names were found in the official installed library, but copying the packages into the disposable project did not resolve the modal. *Superseded (2026-12-04):* the cause was a malformed menu-symbol package, and the QuadClient layer of the reconstruction then compiled. See [QuadConfig templates](QUADCONFIG-TEMPLATES.md) and [addon diagnostics](../04-validation/ADDON-DIAGNOSTICS.md#outcome--2026-12-04).

## Project settings records (Expert 4.4, compiler-confirmed unless marked)

Established by controlled recompilation on a disposable runner and by comparing an Expert-saved HS3 after manual edits in the Expert UI. Field numbers are zero-based within the source record. Values below are placeholders.

| Source record | Runtime record | Confirmed fields |
| --- | --- | --- |
| 10006 network | 8007, 4047 | 2 IP address, 3 netmask, 4 internet access type, 5 default gateway, 6 DNS 1, 7 DNS 2, 20 router address, 21/22 router DNS 1/2, 23 device-portal server, 24 device-portal name, 32 HTTP port. The 4.4 record has 34 fields, one more than older sample projects, so do not copy field positions from an older project: with the older positions Expert reports "Invalid DNS server". Fields 23/24 compile to runtime 4047 (`server|name`). |
| 10010 time server | 4048 | 2 enable, 3 daily sync time (`hh:mm`), 4 interval, 5 server 1, 6 server 2 |
| 22700 IP endpoint | 8130 | host and port as stored; the endpoint's message segments (22701) compile to 8131/8132 |
| 16200 data archive | 4100 | `16200|ID|NAME|SIZE|A|1|B|N` compiles to `4100|index|SIZE|A|B|N` |
| 10031 IP interface (UDP) | 8119 | 5 enable; the three port fields are kept as stored |
| 10046 time zones (Project > Other > Time zones) | 8210 | `10046|0|0|0||1|Zxx`: 5 "use own time zone", 6 the zone key from `tz.dat`. Expert writes the zone's POSIX string to 8210. The record is absent from a new project until the setting is used. The neighbouring record 10039 is not the time zone: a key or string stored there is kept but not compiled. |
| 10047 TK-IP gateway | 8220 | 5 enable, 6/7 status objects, 8 IP, 9 TK port, 10 HS port, 11 user, 12 password. Enabling it without IP and credentials fails validation ("user name and password must be specified", "invalid IP address or IP port"). It is not the device portal. |

Internet access type (10006 field 4) follows the order of the Expert UI list: 0 no access, 1–4 ISDN variants, 5 router on demand (portal), 6 router permanent connection (portal), 7 dedicated line. Values 1–4 activate ISDN validation (USB-ISDN adapter, MSN, provider number, ISDN monitoring times), so an ISDN value fails on a system without ISDN data. The runtime 8007 field 0 uses a different enumeration than the source field: source value 6 (router, permanent connection) compiles to runtime 3. The device portal (runtime 4047) is written only when a router mode is selected.

The records under Project > Other follow the order of the UI pages: additional settings, user groups, error times, status objects, AGFEO system, coordinates (10037), global library (10045, `[@GLOB]`), time zones (10046) and DCS-IP gateway (10047). This order was used to locate the time-zone record.

`tz.dat` is installed per language under `dat\de\` and `dat\en\` (not in `dat\` as the help says). Its format is `Zxx|description|POSIX TZ string`. Several keys can share one POSIX string (different city lists), so the key cannot be derived from a runtime 8210 value alone; any key with the same string compiles to the same runtime record.

## Visualisation design and HomeServer users

- **Design reference.** A project design is referenced by `10005|ID|NAME|NAME|1|1`. On load, Expert looks for the design definition in the project companion folder `<project>\<NAME>\` (`client.hsc` plus `ico\`), not in the installation's `designs\<language>\` folder. If the folder is missing, Expert asks whether to remove the design from the project. The standard designs ship with the installer under `designs\de` and `designs\en`; the English and German copies of the same design differ.
- **Visu backgrounds** are looked up in `<project>\<NAME>\visubg\`.
- **Design definition.** The design definition is also stored in the HS3 as records derived from `client.hsc`, in file order. The mapping below was confirmed by recompilation, and the compiled symbol, status, box, font and text-style records were identical to a reference compiled design.

| client.hsc | HS3 source |
| --- | --- |
| 100 / 101 image symbol | 17301 `ID|DESIGN|path|code|file|mime` |
| 200 + 201 dynamic text | 17101 + 17102 (child rows reference the parent ID) |
| 300 + 301 dynamic status symbol | 17201 + 17202 (image codes resolved to 17301 IDs) |
| 400 + 401 dynamic box | 17401 + 17402 |
| 700 font / 701 text style | 17501 (font number appended) / 17502 (font number resolved to 17501 ID) |
| 110 / 111 / 112 / 116 symbol lists | 17302 / 17303 / 17304 / 17308 |
| 117 default font | 17503 |
| 0–9 header, 800 client data, 900 WAP texts | not stored; read from the design folder at compile time |

  A project may override design values; for example, a font size differing from the shipped design must be carried over explicitly.
- **Users.** A HomeServer user (source 13001, runtime 8005/8006/8013) does not compile unless all of the following exist:
  - a transferred design ("At least one design must be transferred");
  - a starting point, i.e. a visu page 18001, which references a background 18101 ("No starting point was assigned to the user");
  - an IP release ("User requires an IP release").

  Confirmed user fields:
  - fields 3/4/5 become runtime 8005 fields 2/3/4;
  - 25 is the PIN;
  - 31 is the start page;
  - fields 21 and 36 must stay 0, otherwise Expert reports that the IP release is missing.

  The remaining permission flags are only partly mapped. Two runtime flags (8005 last field, 8013 field 7) could not be reproduced from any tested source field (13001 fields 20 and 32–35 had no effect).
- **QuadClient users are separate.** The QuadClient login users are not the HomeServer users above. They come from `<users>` in quadconfig/project.xml (`<user id caption name path pw usergrp su rsy rsu rno />`) and are compiled into `opt/quad/system/user_stamm.txt` as `"name"|"pw"|usergrp|su|rsu|rsy|rno` (CRLF; note that rsu comes before rsy here, unlike the XML attribute order), with the four flags written as 1/0. User-group captions are not compiled into the runtime. A reconstruction that starts from a neutral QuadConfig project must therefore replace `<users>` explicitly, or the QuadClient app cannot log in even though every HomeServer user matches.
- **Runtime visu element encoding (8038), partial:**
  - the font field is the 1-based index of the 17501 font;
  - colours are written as RGB hex, whereas the source uses Delphi TColor (BGR) integers;
  - alignment is the source value plus one;
  - the dynamic-text field is the runtime 8018 index (the design's 200-type entries, offset by the header entries).

## Runtime → source mappings used by the generator (round-trip confirmed)

Measured on two Expert 4.4 compilations: a real PRG.DAT, and the vendor sample project converted from its HST,
re-exported and compared with `hst_audit.py`. Field numbers are zero-based and include the record code.

| Runtime | Source | Notes |
| --- | --- | --- |
| 6003 field 3 | 20105 last field | connection flag of a block input (0/1) |
| 6005 commands | 20200 `entry|0|0|object|op|value|type` | runtime kind 1 → op 0 type 2 (fixed value); 2 → op 1 type 2 (value of another object, the value field is that object's ID); 4 → op 3 type 4; 5 → op 4 type 4 (no value field in the runtime) |
| 4000 field 9 | 11001/11002 field 8 | value list; runtime separator `_`, source `,` |
| 4010/4011 | 19001/19002 | list header / entry (`19002|list|0|0|index|0|0|object|0|value|1`); Expert 4.4 does not compile the name (4.13 keeps source ID and name in 4010 fields 3 and 5) |
| 4100/4101 | 16200/16201 | data archive and its members; number format `%.0f`/`%0.Nf` ↔ decimals N |
| 4121/4122 | 16300/16301 | message archive and its messages |
| 4110/4111 | 16400/16401 | status list entries (object, decimals, name) |
| 4044, 4120, 8023, 8053, 8054, 8055, 8061, 8068, 8080, 8081, 8118, 8121 | 10009, 10016, 10020, 10014+10019, 10015, 10017, 10018 (8061 = fields 2–24, 8068 = 25–35), 10027, 10026, 10037 (5–6), 10035 (5–7) | field copies of the settings texts |
| 8122 | 10038 | language texts (day names, filters, …), by position (the runtime numbers have a gap) |
| 8073 | 10023 | refresh rates; source fields 10 and 11 are swapped in the runtime |

### Design and project language

- `8012` names the design. The project language is source 10009 field 6 (`Deutsch`, `English`, as in `dat/langopt.dat`). Expert compiles the design header, client data (8065) and texts (8043) from `designs/<language>/<design>/client.hsc` of the installation, so the language has to be right. It is not compiled directly. `visu_design.detect` picks the language whose `client.hsc` type-900 texts equal the runtime 8043 texts. A project's own copy of a standard design can carry a language suffix (`D1024V_EN`); it is matched with the installed design of that language.
- Runtime design records → HS3: 8021 → 17301, 8015/8016 → 17201/17202, 8018 (numbers ≥ 5; 1–3 are header formats) / 8019 → 17101/17102, 8040/8041 → 17401/17402, 8044 → 17501, 8074 → 17502. Colours: runtime `RRGGBB`, source decimal BGR.
- Codes and labels of dynamic images/texts are not compiled. When the runtime entries line up with the installed `client.hsc`, they are taken from there. A source dynamic text of type 3 (14-byte text) compiles to an empty type 2 with `%.0f`, so the installed entry is used when it compiles to the same runtime.
- Rebuilt from a real PRG.DAT, all 15 design record families equal a hand-verified reconstruction whose compilation matched that PRG.DAT.

### QuadClient visualisation pages

- 8035 → 18101 (background; file in `<project>/<design>/visubg/`).
- 8036 → 18001 `ID|DESIGN|path|background ID|title|field 3|title image ID|1`.
- 8038 → 18005:

  | Source field | Content |
  | --- | --- |
  | 2 | page |
  | 4–7 | x, y, w, h |
  | 8 | action |
  | 10/11 | object / object flag |
  | 12 | text |
  | 13 | dynamic text ID |
  | 14 | font ID (runtime field 7 is the 1-based 17501 number, not a text style) |
  | 15 | horizontal alignment (runtime field 11 minus 1) |
  | 16 | runtime field 10 |
  | 17 | text colour |
  | 18 | background colour (runtime field 9; −1 = none, runtime "") |
  | 19 | 1 |

  The action parameters follow field 19, then mask image, an unknown value (0, 268, 274 or 275 in the sample) and 0.
- 8022 `element|action|parameters` holds element actions. Runtime action 1 (go to page, parameter = runtime page number) = source action 1 with the page ID. Other actions (timer 18 ← 19, user list 15 ← 7, value entry 9 ← 4, date/time 12 ← 8) are seen in the sample project but not generated yet; image elements (8037 ↔ 18002) are not generated yet.
- Runtime users (8005) carry no start page: the generator uses the first reconstructed page.

### Version fingerprint

`versions.py` compares the field count of every record type with the Expert 4.4 layout (identical in both 4.4 compilations). It also uses the firmware build of an HST (`VERSION.DAT`, 145 for 4.4) and the compile date (1005). A different layout, or a record type 4.4 does not compile, means another Expert version.

### HST container (Expert 4.4 export, written back by `prg_to_hst.py`)

- HST = ZIP of `info.dat` and `hs.dat`, both deflated. `hs.dat` is itself a ZIP.
- Members of `hs.dat`, sorted by name:
  - `dat/bg/<D…V>/<file>` holds the QuadClient page backgrounds (images named in 8035 field 3); `dat/ico/<D…V>/<file>` holds all other images;
  - `dat/cl/<path>` holds the PRG `OPT/…` files and other client files;
  - `dat/isdn/<v0…v9, vpin>.isdn`;
  - `data.bef` (`\r\n` in all samples);
  - `putemerg.dat`: every record of a fixed set of types (1005 8301 4000 4005 8043 8005 8006 4048 8054 4120 8055 8061 8068 8081 8080 8122 8053 4044 8023 8007 4047 4110 4111 4070 8059 8062 4049 8120 8160 8180), in stamm order;
  - `stamm.dat`: all runtime records, CRLF, Latin-1, with Expert comments;
  - `version.dat`: the firmware build.
- The PRG files are byte-identical to the HST members. GIF, PNG and ZIP members are stored; the rest are deflated.
- `info.dat`: `KEY=value` lines with CRLF, in the order FW DEV ID VERID CREATED SAVED VER1 VER2 IP PORT TT FM HS1 HS2 CODE.
  - FW: the firmware build. DEV: `HS`.
  - ID and VERID come from the HS3 project (lines 99006 and 99999). VERID has the form `DDMMYYYYHHMMSSmmm`.
  - CREATED: `dd.mm.yy`. SAVED: `dd.mm.yy HH:MM`.
  - VER1/VER2: the Expert version and build.
  - IP and PORT: record 8007, fields 2 and 7.
  - TT: `ALL`. FM: `0`.
  - HS1 = HS2 = lower-case md5 of the `hs.dat` bytes.
  - CODE = upper-case md5 of (a salt string compiled into experte.exe, followed by the `info.dat` text before `CODE=`). Verified on three exports. The salt is read from the local experte.exe at run time and is not stored in this repository.

## Expert 4.13 sources (.hs4)

Expert 4.13 saves the same source records in another container: no header or sections, the `99999` record first, and a last line `99991|` with an MD5 over every line before it. The format is implemented in [hs4_source.py](../06-conversion/hs4_source.py). What changes between 4.4 and 4.13 records (system objects, extended settings, device type, QuadClient packages) is in [step 06](../06-conversion/README.md#what-changes).
