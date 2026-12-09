# Step 06 — HS3 → HS4 converter (Expert 4.x project to Expert 4.13)

Converts an editable Expert 4.x project (`.hs3` and its folder) into an Expert 4.13 project (`.hs4` and its folder), offline. It does this without the old Expert and without Gira's archive-and-import route; how its result compares with that route is measured [below](#compared-with-giras-own-route). The rules were measured on Expert 4.4 projects; see [Other versions](#limitations) below. An `.hs4` project is not converted: Expert 4.13 opens it directly.

[Back to project overview](../README.md)

Without the command line: tab **6 · Convert HS3 → HS4** under *Advanced tools* of the optional [recovery window](../gui/README.md) runs this step.

## HS3 → HS4 v0.2.0

**Experimental.** The rules were measured on the Expert 4.4 vendor sample and checked on a real project, with Expert 4.13 (build 4.13.0.250731) as the judge, under Wine, including the QuadClient part (QuadConfig 4.13 runs under Wine with step 03's wine-mono fixes). Always let Expert 4.13 check the result, and audit its export with [step 04](../04-validation/).

The input can be a project you have, or one that [step 03](../03-reconstruction/) rebuilt. Python 3.8 or newer, standard library only. The tool reads `.hs3` files with step 03's `hs3_source.py`, so keep the repository layout.

### What changes

| Part | Expert 4.4 (`.hs3`) | Expert 4.13 (`.hs4`) | What the tool does |
| --- | --- | --- | --- |
| Container | Header, `<@START>`/`<@END>` sections, MD5 over the body | No header or sections; the `99999` record first; last line `99991\|` + MD5 over every line before it ([hs4_source.py](hs4_source.py)) | Writes the 4.13 container. The `99999` line (Expert version and build) comes from the blank 4.13 project. |
| System objects (`11001`, 14 fields, ID below 1000) | Role named by tags in fields 9–11 (`SYSOBJ`, `MEM_FREE`, …) | Tags empty, fields 12–13 `1`; the role follows from the ID | Clears the tags. Without this, Expert 4.13 reports "Ungültige Tags (Endpunkt) angegeben" for each such object. |
| Communication objects (`11001`, `11002`, fields 9–13) | An internal identifier (`COBJ<id>`) in fields 9 and 10, a text in field 11, field 12 empty | The object's HTTP endpoint (from Expert 4.11): 9 endpoint ID, 10 description, 11 tags, 12 and 13 the user groups that may read and write it. Expert 4.13 compiles the ID and the description (runtime `4000` fields 14 and 16) | Writes what Expert's own import writes (measured on every object of two projects): the group address with `_` for `/` as endpoint ID of a bus object, none for an internal object, fields 10 and 11 empty, 12 and 13 `1` (the value of a new object). A text in field 11 is reported (Gira's import drops it without a word). Objects that already have endpoint settings (saved by Expert 4.11 or later) are kept. |
| New system objects | 5–40 | 5–51 (connections, holiday, TKS gateway, push notification, KNX scan, certificate) | Adds the ones the project lacks, taken from the blank project, when their ID is free. |
| Dropped system objects | ISDN, ISDN lock, DynDNS and NTP status (8 objects) | Not present | Keeps them, with empty tags, and reports them. They have no system function in 4.13. |
| Renamed system objects | For example "Speicherplatz", "Telefon-Alarmierung" | Other names; **objects 37 and 38 swap their names** (serial number and project ID) | Reports them and changes nothing. Check every use of these objects. |
| Settings (`10001`, `10002`, `10003`, `10006`, `10043`, `99997`) | Shorter | Extra fields | Appends the blank project's values for the new fields, except the ones below. |
| Status slots (`10002`) | Slots 4, 7, 8, 11, 12, 17, 18, 29 and 41 hold system objects | These slots are gone: 0 in the blank project and in Gira's 4.13 sample | Sets them to 0, as Expert's own import does, and reports it. |
| Network (`10006` field 4) | *Internetzugang*: 0 none, 1/3 ISDN on request/permanent with the device portal, 2/4 the same with DynDNS.org, 5/6 router on request/keep the connection (with the portal), 7 dedicated line | *Portal*: 0 no connection to the portal, 1 keep the connection, 2 only on request (Expert 4.13's `lang.xml`). Measured: runtime `8007` field 0 = 100 + this value; the device portal (`4047`) is compiled only for 1 and 2 | 6 and 3 → 1, 5 and 1 → 2, 0 → 0. ISDN values are reported (the portal connection now goes through the network); DynDNS.org and the dedicated line (no portal in 4.4) become 0. Copying 6 unchanged would compile no device portal. |
| Network (`10006` field 34, new) | No DHCP | 1 = DHCP: the runtime holds `dhcp;` instead of the addresses. The blank project has 1 | Writes 0: the project keeps its fixed IP address. With the blank's 1, the HomeServer would ask for an address by DHCP after the transfer. |
| Users and passwords (`13001`) | 37 fields | 56 fields | Copied unchanged: every user with name, password and rights. Expert 4.13 reads the 37-field records, compiles their passwords and extends them when it saves the project. QuadClient users stay in `quadconfig/project.xml`. |
| Password policy (`10001` fields 13–14) | Not present (projects made before Expert 4.5) | `1`, `0`: the 4.5+ password rules; Expert reports every older password as an error and does not transfer | Writes `0`, `1`: the project setting *Passwortsicherheit*, which Expert 4.13 offers only for projects made before 4.5. The existing HomeServer and QuadClient passwords stay valid; Expert shows a weak password as a warning only. Reported as an assumption. `--new-password-rules` keeps `1`, `0`. |
| Device type (`99997` field 5) | 0 | Must be set; else "Kein gültiger Geräte-Typ ausgewählt" | Takes the blank project's value and reports it as an assumption. |
| QuadClient templates and plug-ins | In the project folder (`qc_hst`, `qc_hsp`, `qc_hsm`) | In Expert's `quad` folder; otherwise Expert reports "Die Funktionsvorlage … wurde nicht gefunden" and does not open the project | Counts only those the QuadClient functions (`tpl`) and plug-ins (`parent`) use; others in the folder are listed as unused and not needed. Reports the ones not installed. With `--quad-import`, adds them as QuadClient Import does, never replacing a file. The [update check](#update-check-what-changes-in-expert-413) also compares their versions. |
| Logic modules (`hs_dat/logik.dat`) | The built-in modules of the Expert that saved the project | Expert 4.13's `dat/logik.dat`, in a project made in Expert 4.13 | With `--expert`: replaced by Expert 4.13's, and the blocks converted to it, when the [update check](#update-check-what-changes-in-expert-413) can carry every block over; otherwise kept, and the blocking modules are reported. `--keep-logic` always keeps it, as Expert 4.13's own *Projekt importieren* does. The project's own modules (`hs_logic`) are never touched. |
| Logic structure (`hs_dat/logstruc.txt`) | Written by the Expert that saved the project | Written again by Expert 4.13 when it saves the project (measured on every project saved in 4.13) | Kept. |
| QuadClient functions (`quadconfig/project.xml`) | Made for the template versions of the Expert that saved the project | Read with Expert 4.13's template versions | With Expert 4.13's quad folder: every function is checked and carried over to the newer template (see [QuadClient functions](#quadclient-functions-carried-over-to-the-newer-templates)). `--keep-quad` leaves the file as it is. |
| Design | The design of the Expert that saved the project | Expert 4.13's | Kept with the project folder; the update check reports whether 4.13 ships it. |

Families that only Expert 4.4 has (`10008`, `10020`, `10036`, `10041`, `12001`, `12101`, `25201`) are kept and listed. Expert 4.13 opens a project that holds them without a message. It does not compile `10020`, which 4.4 compiles into runtime `8023`.

Settings that only the blank project has (`26001`, `26003`, `26010`, `27001`) are not copied. `27001` holds a key of that project.

### Update check: what changes in Expert 4.13

A project moved to Expert 4.13 is compiled with Expert 4.13's logic modules and QuadClient packages, not with those of the Expert that made it. [project_update.py](project_update.py) checks what that changes, with step 03's [dependency catalogue](../03-reconstruction/catalogue/README.md) (Expert 4.0 to 4.13) as the reference. It only reads; its findings go into the report under `update`, and its problems and review items into the report's lists.

- **The project's own Expert version** is taken from its parts: the catalogued version that ships most of the logic definitions in its folder and of its QuadClient packages. The `.hs3` header can name another one (a project started from Gira's sample keeps the sample's old version); the report then says both.
- **Logic modules, per module used by a block** (record `20101`, module in field 7):
  - the project's definition comes from its folder (`hs_dat/logik.dat`, `hs_logic/*.hsl`), else from the catalogue for the project's version;
  - Expert 4.13 ships the same definition (catalogue, or `--expert`): nothing to do;
  - another definition: with `--expert`, [logic_update.py](logic_update.py) plans how every block carries over (see below). A link or constant on an input or output that no longer exists is a **problem** naming the blocks. Otherwise it is a review item that says what is converted and what only Expert's formula decides;
  - not in Expert 4.13 and not in the project folder: a **problem**, because Expert 4.13 cannot compile those blocks;
  - the project's own HSL modules travel with the project folder.
- **QuadClient templates and plug-ins:** the project's package version, the Expert versions that shipped it, and the version Expert 4.13 uses (its quad folder, else the catalogue). Packages that change version are listed together. With the quad folder, the slots and parameters the 4.13 version of a template no longer has are listed too.
- **Design:** whether Expert 4.13 ships the project's visualisation design.

Without the catalogue (`--catalogue ""`) and without `--expert`, nothing is compared and nothing is assumed.

**Carrying the logic over.** Expert's own import keeps the old project's module file and leaves every block as it is. Step 06 converts the blocks to Expert 4.13's definitions instead ([logic_update.py](logic_update.py)):

| Change between the versions | Measured example (4.4 → 4.13) | What step 06 does |
| --- | --- | --- |
| Input added at the end | 9069, 9070 gain input 3 "0=value / 1=event only" | Links stay; the new input takes its default, which is reported. |
| Input or output inserted or moved | none measured, handled anyway | Ports are matched by name (the project's `hs_dat/logstruc.txt` against 4.13's `dat/<language>/logstruc.txt`, or the HSL `5000` line), else by position. Links (`20105`) and constants (`20111`) move with their port. |
| Default value of an input changed | 18052 input 2: 0 → -1 | A block that left that input at its default gets the old default as a constant, so it behaves as before. |
| Missing definition row filled in | 9076 input 2 | Nothing to convert. |
| Port renamed at the same place | 9049 input 3 "Trigger" → "On/Off" (4.0 → 4.13) | Reported for every block that uses it. |
| Input or output removed | none measured | A block using it cannot be converted: a problem, and the project keeps its old module file. |
| Formula, internal state, remanence | 9049, 9069, 9084, 9085 | Cannot be converted by a project tool: reported. |

Given `--expert`, the converted project gets Expert 4.13's logic modules (`hs_dat/logik.dat`) and its blocks are converted when every block of every changed module can be carried over, so that it holds what a project made in Expert 4.13 holds. Each block change is listed in the report (`logic_definitions.block_changes`). If one module stands in the way, the project keeps the old file as a whole and the report names the module and its blocks (`logic_definitions`). The original project folder is never changed. QuadClient templates and plug-ins are not part of a 4.13 project folder: Expert 4.13 uses the ones installed in its quad folder, so the update check lists the version changes and `--quad-import` adds the missing ones.

Not yet verified with Expert 4.13 itself: whether it compiles a block with the project's `hs_dat/logik.dat` or with its own `dat/logik.dat`. The owner's test (an Expert 4.13 export of the converted project, audited with step 04 in migration mode) answers that.

### QuadClient functions carried over to the newer templates

A QuadClient function links slots of its template to objects and sets parameters; a parameter left unset takes the template's default, and parameters decide which slots are used. QuadConfig drops a link on a slot that is hidden, without an error. Expert 4.13 ships newer versions of the standard templates, so a function can lose links although the project file did not change. [quad_update.py](quad_update.py) checks every function against the template it was made with (the project's `qc_hst` package, else the template of the Expert that made the project: `--source-expert`, or that version installed or unpacked in `Data/Expert`) and Expert 4.13's.

| Change between the template versions | Measured example (4.4 → 4.13) | What step 06 does |
| --- | --- | --- |
| Yes/no parameter became a choice | 1-118 `par_use_state`: `True` → choice 0/1/2; read as a number, `True` would be 0 and hide the feedback slot | Converts the value (`True` → `1`), so the slot stays linked. Also without the old template. |
| Default of a slot-deciding parameter changed | (handled; none in the measured project) | Writes the old default into the function, so it keeps its links. |
| Default of a look-only parameter changed | button icons and colours | Left to Expert 4.13: the QuadClient gets the newer look. |
| Parameter renamed | 1-108 `par_minxvalue` → `par_minvalue` | Keeps the value under the new name. |
| Parameter dropped | 1-107 `par_position_rm` | Reported. |
| Variants (subtemplates) added | 1-107: 3 → 8, 1-101: 2 → 4 | Matches the function's variant by its text key and renumbers it if needed. |
| New slots for new variants only (`used_on_subtemplate`) | PIN and state slots | Not required for the old variants; a link on a slot of another variant is a problem. |
| Linked slot gone or hidden | (none in the measured project) | A problem naming the function and slot. |
| New required slot unlinked | (reported when it applies to the variant) | Reported (QuadConfig warns). |

A parameter that another parameter of the same function hides in the newer template (for example the ON/OFF texts of a dimmer in +/− mode, or the preset temperatures of a setpoint function with presets switched off) is not used by that function. QuadConfig 4.13 drops such values when it saves, and the compiler writes them empty. Step 06 counts them as *unused with their settings* and changes nothing.

Only attributes of the changed functions are written; the rest of `project.xml` stays byte for byte. On a project rebuilt from a real program download (79 functions, Expert 4.4 templates): no link lost, 3 functions carried over (`par_use_state`), and 16 dropped `par_position_rm` values reported. Without the 4.4 templates, those 3 functions would have lost their feedback link in Expert 4.13.

The result is checked with step 04: `hst_audit.py --migration` compares the Expert 4.13 export with the original program download or HST, including every QuadClient connection and parameter (yes/no equal to 1/0; parameters of one template version only are version-specific).

### QuadClient users and configurations saved before Expert 4.12

QuadConfig before Expert 4.12 saves `quadconfig/project.xml` without a version. Expert 4.13's QuadConfig upgrades such a file itself, but measured on the vendor sample its upgrade does harm, so [quad_format.py](quad_format.py) does it first:

| Item | Before 4.12 | Expert 4.13 | QuadConfig 4.13's own upgrade | Step 06 |
| --- | --- | --- | --- | --- |
| QuadClient user rights | `su` ("System-Benutzer") yes/no; compiled into the su column of the user list | `usertype`: 0 guest, 1 group member, 2 group administrator, 3 system administrator; the compiler writes su = 1 for 2 and 3 | `su="True"` → group member, `su="False"` → group administrator: the rights are swapped, and its check fails with "Es wurde kein Benutzer mit einer Systemverwalter-Berechtigung ausgestattet" | `su="True"` → system administrator, otherwise group member; `su` is dropped. The compiled user list stays as it was |
| File without a version | – | `qcVersion="5.6"` | Asks to add a user QCAdmin and always adds a menu "Gebäudesteuerung" | Marks the file `qcVersion="1.0"`: QuadConfig takes its ordinary upgrade path, shows one notice ("Bitte die Hinweise zur Version im changelog beachten") and saves the file in its own format |
| Remote rights (`rsy`, `rsu`, `rno`) | "Remote als System-/Super-/Normal-Benutzer" | No longer exist (saved as 0) | Drops them | Reports the users that had one |

Checked as QuadConfig 4.13 checks: at least one system administrator, each login name once, login names of printable ASCII only (no umlauts or spaces). Reported: the weather forecast plug-in (1-3) needs the password of the Gira device portal in Expert 4.13 ("Passwort: Bezeichnung fehlt" otherwise), when its settings (`plugins/1-3_<id>.xml`, `portalID`) hold none; the tool cannot invent one. `--keep-quad` leaves the file as it is.

### Use

You need:
- the Expert 4.x project, i.e. the `.hs3` with its folder next to it;
- optional: a blank project saved by Expert 4.13 (*Neues Projekt*, then save) with `--blank`. Its `99999` line, its system objects and its default settings are the reference. Without it, the built-in [blank413.json](blank413.json) is used: those values, measured from such a project (its random project ID, save information and key left out). On a real project, the conversion with the built-in values and with a real blank project gives the same records;
- recommended: `--expert`, Expert 4.13 as downloaded from Gira (the ZIP or the setup `.exe`) or its program folder. An installer is unpacked into `Data/Expert/4.13` with step 03's [expert_unpack.py](../03-reconstruction/expert_unpack.py) (7-Zip; the installer is never run, a version already unpacked there is reused). Its logic modules are checked link by link and taken over when that is safe (see above); its quad folder is used when `--quad` is not given. The recovery window fills in an installed Expert 4.13; you can choose an installer instead. The installer holds no blank project, so `--blank` is still needed.

```sh
python3 hs3_to_hs4.py --self-test
python3 hs3_to_hs4.py PROJECT.hs3 [--blank BLANK.hs4] --out "<Expert 4.13 project folder>" [--name NAME] \
        [--expert gira_experte_setup_v4.13.0.zip | "<Program Files>/Gira/HS+FS Experte 4.13" [--keep-logic]] \
        [--source-expert gira_experte_setup_v4.4.0.zip] [--keep-quad] [--new-password-rules] \
        [--quad "<Public Documents>/Gira/HS+FS Experte 4.13/quad" [--quad-import]]
```

The tool writes these new files and never overwrites one:
- `NAME.hs4`;
- the folder `NAME/`, a copy of the project folder;
- `NAME-conversion.json`, the report: changes, assumptions, problems, items to review and next steps.

| Exit status | Meaning |
| --- | --- |
| 0 | Converted; nothing to review |
| 1 | Error; nothing written. Examples: the input does not match its own signature (`--allow-modified` converts it anyway), the output exists, or the blank project is not signed. |
| 2 | Converted, with problems or items to review in the report |

Then, in Expert 4.13:
1. Open `NAME.hs4` and run the check (*Prüfen*).
2. Users and passwords are those of the project, so the HomeServer can be used with the existing logins. Where the check warns "Das verwendete Passwort erfüllt nicht die notwendigen Voraussetzungen", that password does not meet the 4.13 rules; changing it is recommended, not required. With `--new-password-rules` these are errors, and Expert does not open the transfer dialog until each is changed. The tool never chooses or changes passwords.
3. Export to a file (*Übertragen → Über USB-Speicher → Als Datei:*) and audit the export against the 4.4 export or the PRG.DAT with step 04 in migration mode: `hst_audit.py --migration NAME.hst ORIGINAL.hst --reference-source PROJECT.hs3`. The strict mode would report every renumbered object.

Under Wine, step 03's `expert_env.py --home ENV check NAME.hs4` and `export` do the check and the export with Expert 4.13. The tab *Über Netzwerk* is never used.

### Measured on the vendor sample

| Version | Expert 4.13 check |
| --- | --- |
| Container only | Does not open the project: function templates not found |
| Container only, QuadClient part set aside | 30 errors: system object tags, device type, passwords |
| With the rules above, QuadClient included | One error, not from the conversion: the weather forecast plug-in needs the device portal password. Also a warning for the 2 sample passwords (equal to the user name) and a notice that the KNX interface is discontinued |
| Same, with a test value for that password | **0 errors**; the export holds the compiled QuadClient |

Export (QuadClient compiled, with the original passwords) compared with Expert 4.4's export of the same project, with step 04's `--migration` mode and the 4.4 project as `--reference-source`: **no judged difference**.
- **Objects:** all 292 objects equal, plus the 10 new system objects.
- **Logic:** 117 logic blocks and 78 links in both; **isomorphic** by source object ID (the strict audit marks it as different, because the added system objects shift the runtime object numbers).
- **QuadClient:** 56 functions; all 199 connections of the 4.4 export are in the 4.13 export, none added; parameters equal; the QuadClient user unchanged in the compiled user list.
- **Record types:** the 65 types both exports have are equal in count. On one side only:
  - design texts (`8043`): the 4.4 design is not installed in 4.13;
  - `8023`, from `10020`;
  - 7 types that are new in 4.13 (`8010`, the passwords, among them).

### Measured on a real project

A project rebuilt with step 03 from a real program download (682 objects, 38 logic blocks, 79 QuadClient functions, two QuadClient users), converted and then checked and exported with Expert 4.13 under Wine:

- **Expert 4.13 check:** 0 errors (warnings for remanent bus objects, as in Expert 4.4).
- **Step 04 `--migration`** against Expert 4.4's export of the same project, with `--export-quad`: **no judged difference**. All 682 objects and 614 group addresses equal, the logic isomorphic. Every QuadClient connection of the 4.4 export is in the 4.13 export. Version-specific: 5 new slots of the RGBW template that QuadConfig 4.13 links to objects it generates itself (3 functions), and 84 parameter values that the functions' own settings hide in the newer templates.
- **Found and fixed on the way:**
  - the network settings: before the fix, the export used DHCP and had no device portal (see the table above);
  - step 04 numbered only internal objects (`11001`). Expert numbers internal and bus objects (`11002`) together, in file order.
  - QuadConfig's own objects (IDs from 1000000000) are now compared as a kind of object: each QuadConfig version generates and numbers them itself (15 in 4.4, 30 in 4.13 here).
- **Other settings records** whose runtime content differs between the versions show the same pattern in Gira's own 4.13 sample, so these differences come from the version, not from the conversion. Examples: user names and PINs move from `8005` to the separate password records; the time server keeps its servers, but Expert 4.13 compiles neither the daily sync time nor the interval.

### Compared with Gira's own route

Gira documents one route (Expert help, "Neuerungen 4.12" and "Firmware hochladen"): archive the project in the old Expert, install the new one and use *Projekt importieren*. Expert 4.12 and later import only archives, and Gira names 4.11 as the version to come from. The route was followed for an Expert 4.4 project: archive in 4.4, import in **Expert 4.11.3**, save and archive there ("Projekt+QuadClient"), import in **Expert 4.13**. The same 4.4 project was converted with this step. Both results were checked by Expert 4.13 under Wine.

**Under Wine, the import needs a workaround.** Expert moves the unpacked archive into the project folder with a single `SHFileOperation` call (`FO_MOVE`, source `unzip\*.*`, flags `FOF_MULTIDESTFILES` and `FOF_NOCONFIRMMKDIR`), before the destination folder exists. Windows creates the folder. Wine 9 cancels the call, so Expert reports "Fertig" and closes with an empty project folder. For the measurement the destination folder was created beforehand and a local copy of Expert was used that makes the call without `FOF_MULTIDESTFILES`. That copy is not part of this repository.

**Also needed on Gira's route:** the QuadClient templates of the 4.4 project (`0-x`) are not shipped with Expert 4.11. Expert 4.11 opens the imported project with "Die Funktionsvorlage … wurde nicht gefunden" for every function until they are added with *QuadClient Import*. This step does that with `--quad-import`.

| | Gira's route (4.4 → 4.11 → 4.13) | This step |
| --- | --- | --- |
| Expert 4.13 check, real project | **5 errors** | **0 errors** |
| Expert 4.13 check, Gira's sample project | 5 errors | 1 error (the weather plug-in's portal password, on both routes) |
| Device type (`99997` field 5) | 0: "Kein gültiger Geräte-Typ ausgewählt" | Set to the blank project's value |
| Web server port (`26001` field 11) | Empty: "Ungültiger IP-Port angegeben" | The project's own HTTP port |
| Passwords | The 4.5+ rules apply to the old passwords: an error for each weak one | *Passwortsicherheit* switched on: the old passwords stay valid, weak ones are warnings |
| QuadClient users | QuadConfig (already in 4.11) swaps the rights: the system user becomes a group member, the other user a group administrator. Expert then reports "Die Konfiguration für den QuadClient enthält Fehler" (no system administrator) | Rights kept: system user → system administrator, other users → group member |
| Settings records Expert 4.13 extended (`10006`, `10043`, `10002`, …) | Kept at their 4.4 length | Extended with the blank project's values (the network fields with the rules above) |
| Object endpoints, status slots | Rules in the table above | Same result (since v0.2.0) |
| Objects, group addresses, logic, visualisation, lists | Unchanged | Unchanged. Once Expert 4.13 has saved both results, the two `.hs4` files differ only in the rows above, the time stamps, a project key (`27001`) and the system object this step adds |

Gira's route also shows 16 warnings for remanent bus objects. The objects behind them are the same in this step's result. In these runs Expert listed warnings only when its check also found an error: with each of Gira's settings records put into this step's result, the warnings appeared together with that record's error.

Before v0.2.0 this step kept the 4.4 identifier `COBJ<id>` as endpoint ID and description of every object. Expert 4.13 compiled it, so the HomeServer's HTTP endpoints had other IDs than on Gira's route. With v0.2.0 the real project's objects and status slots are equal to Gira's result. Its export still has no judged difference from the 4.4 export in step 04 (`--migration`); the only difference that changed is the endpoint ID of the 614 bus objects (version-specific).

### Tested on Gira's virtual HomeServer 4.13

Expert 4.13 ships a HomeServer as a virtual machine (`firmware/vm/hs-vm.iso`, help page "HS as a virtual machine"). Gira provides it for testing projects. It runs firmware 4.13 without KNX, iETS, NTP, Gira portal or firmware transfer, and it stops after 12 hours. The converted real project (the one in the measurements above) was put on it:

1. **The VM** ran under QEMU, by software emulation without hardware virtualisation (see the [research log](../docs/research-log.md) for the settings it needs).
2. **A test copy** of the converted project got two changes:
   - its network settings point to the VM;
   - an extra test user, a copy of the user with the most rights, with a throwaway password.
   The project itself was not changed.
3. **Expert 4.13** checked the copy: 0 errors.
4. **Transfer:** Expert transferred the copy with *Über Netzwerk* in the mode *Bilder+Daten+Ansagen*, logged in with the VM's factory login from Gira's help, and only to the VM. Step 05 was not used. Expert reported "Daten erfolgreich übertragen" (30 MB) and "Notfallprojekt erfolgreich geschrieben".
5. **The HomeServer** restarted and loaded the project with status OK.

Read from the VM's debug page (logged in as the test user):

| Section | Result |
| --- | --- |
| Scan errors, Stamm-Error | Empty |
| Exceptions | None in the main process. The admin process reports that it cannot download the CA bundle: the VM has no internet |
| Logic | Calculations run; no loops, no initialisation locks |
| Timer, remanent memory, queues | Running; remanent memory loaded with status OK; no queue errors |
| Master data (record types and counts loaded) | 68 types. 65 are equal to the HST that Expert 4.13 exports for the same project. The 3 user records (`8005`, `8006`, `8013`) each have one more: the test user |
| Visualisation (`/hs`) | Login works and the start page opens. The project's two browser pages are empty, as in the 4.4 project: a HomeServer user needs a start page, and the real operation is the QuadClient |

Not tested on the VM: the QuadClient app (a separate client with its own users) and KNX (the VM has no bus connection). To test the app, run the VM yourself (VirtualBox or VMware, as the Expert help describes) and point the app to the VM's address.

### Upgrading the HomeServer itself

The firmware rules in the Expert 4.13 help ("Firmware hochladen", "Übertragung über USB") decide the route for the device. This step does not change them:

- **From firmware 4.10:** at least 4.9 must already be installed. A device on 4.4 cannot be updated over the network to 4.13 in one step.
- **From firmware 4.7:** the device must be an HS4/FS4.
- **USB:** a USB stick with the new firmware's `hs.iso` and the option "factory reset" can update an HS4/FS4 that runs 4.8 or older, once booting from USB is enabled in its BIOS. All data on the device is lost, including the project and the remanent values.
- **Downgrade:** going back is possible only to 4.8, with `hs-downgrade.iso` from a USB stick, and again all data is lost.
- **Before each update, Gira's procedure:**
  1. note the firmware version;
  2. save the remanent memory;
  3. archive the project;
  4. transfer the whole project after the firmware, without clearing the remanent memory.

### Limitations

- **QuadClient under Wine only.** The QuadClient part was compiled by Expert 4.13's QuadConfig under Wine (with step 03's wine-mono fixes), not yet on Windows.
- **Not on a real device.** The converted project ran on Gira's virtual HomeServer 4.13, not yet on HomeServer hardware. KNX and the QuadClient app were not tested.
- **One project.** The rules come from one project. Visualisation, lists and logic records are kept unchanged. Expert 4.13 accepted them on that project; other projects may hold families that 4.13 reads differently.
- **Other versions.** The rules are written for any `.hs3` of Expert 4.x: settings records keep their fields and get the blank 4.13 project's values for the fields they lack, whatever their length. Converted offline without error: Expert 4.4 projects, and Gira's sample project in the older format that Expert 2.8 saved (as shipped with Expert 4.4; its settings records are shorter). Only the conversion of Expert 4.4 projects was checked in Expert 4.13. A project of another version is converted with a note in the report: let Expert 4.13 check it. The tool also notes a blank project of another version than 4.13.
- **Your data.** A blank project you give, the quad folder and the projects contain vendor and installation content. They stay on your machine and are never part of this repository. `blank413.json` holds only the default values of a new project (no Gira file or code).

Independent project; not affiliated with or endorsed by Gira.
