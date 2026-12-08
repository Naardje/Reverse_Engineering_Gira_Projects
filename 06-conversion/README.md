# Step 06 — HS3 → HS4 converter (Expert 4.x project to Expert 4.13)

Converts an editable Expert 4.x project (`.hs3` and its folder) into an Expert 4.13 project (`.hs4` and its folder), offline. It does this without the old Expert and without Gira's archive-and-import route. The rules were measured on Expert 4.4 projects; see [Other versions](#limitations) below. An `.hs4` project is not converted: Expert 4.13 opens it directly.

[Back to project overview](../README.md)

Without the command line: tab **6 · Convert HS3 → HS4** under *Advanced tools* of the optional [recovery window](../gui/README.md) runs this step.

## HS3 → HS4 v0.1.0

**Experimental.** The rules were measured on one project, the Expert 4.4 vendor sample, with Expert 4.13 (build 4.13.0.250731) as the judge, under Wine. The QuadClient part has not been compiled (see the limitations). Always let Expert 4.13 check the result, and audit its export with [step 04](../04-validation/).

The input can be a project you have, or one that [step 03](../03-reconstruction/) rebuilt. Python 3.8 or newer, standard library only. The tool reads `.hs3` files with step 03's `hs3_source.py`, so keep the repository layout.

### What changes

| Part | Expert 4.4 (`.hs3`) | Expert 4.13 (`.hs4`) | What the tool does |
| --- | --- | --- | --- |
| Container | Header, `<@START>`/`<@END>` sections, MD5 over the body | No header or sections; the `99999` record first; last line `99991\|` + MD5 over every line before it ([hs4_source.py](hs4_source.py)) | Writes the 4.13 container. The `99999` line (Expert version and build) comes from the blank 4.13 project. |
| System objects (`11001`, 14 fields, ID below 1000) | Role named by tags in fields 9–11 (`SYSOBJ`, `MEM_FREE`, …) | Tags empty, fields 12–13 `1`; the role follows from the ID | Clears the tags. Without this, Expert 4.13 reports "Ungültige Tags (Endpunkt) angegeben" for each such object. |
| New system objects | 5–40 | 5–51 (connections, holiday, TKS gateway, push notification, KNX scan, certificate) | Adds the ones the project lacks, taken from the blank project, when their ID is free. |
| Dropped system objects | ISDN, ISDN lock, DynDNS and NTP status (8 objects) | Not present | Keeps them, with empty tags, and reports them. They have no system function in 4.13. |
| Renamed system objects | For example "Speicherplatz", "Telefon-Alarmierung" | Other names; **objects 37 and 38 swap their names** (serial number and project ID) | Reports them and changes nothing. Check every use of these objects. |
| Settings (`10001`, `10002`, `10003`, `10006`, `10043`, `99997`) | Shorter | Extra fields | Appends the blank project's values for the new fields. |
| Device type (`99997` field 5) | 0 | Must be set; else "Kein gültiger Geräte-Typ ausgewählt" | Takes the blank project's value and reports it as an assumption. |
| QuadClient templates and plug-ins | In the project folder (`qc_hst`, `qc_hsp`, `qc_hsm`) | In Expert's `quad` folder; otherwise Expert reports "Die Funktionsvorlage … wurde nicht gefunden" and does not open the project | Reports the ones not installed. With `--quad-import`, adds them as QuadClient Import does, never replacing a file. The [update check](#update-check-what-changes-in-expert-413) also compares their versions. |
| Logic modules (`hs_dat/logik.dat`) | The built-in modules of the Expert that saved the project | Expert 4.13's `dat/logik.dat`, in a project made in Expert 4.13 | With `--expert`: replaced by Expert 4.13's when the [update check](#update-check-what-changes-in-expert-413) finds that every logic block keeps its links; otherwise kept, and the blocking modules are reported. `--keep-logic` always keeps it, as Expert 4.13's own *Projekt importieren* does. The project's own modules (`hs_logic`) are never touched. |
| Logic structure (`hs_dat/logstruc.txt`) | Written by the Expert that saved the project | Written again by Expert 4.13 when it saves the project (measured on every project saved in 4.13) | Kept. |
| QuadClient versions, design | The versions of the Expert that saved the project | Expert 4.13's | Changes nothing; the update check reports what differs. |

Families that only Expert 4.4 has (`10008`, `10020`, `10036`, `10041`, `12001`, `12101`, `25201`) are kept and listed. Expert 4.13 opens a project that holds them without a message. It does not compile `10020`, which 4.4 compiles into runtime `8023`.

Settings that only the blank project has (`26001`, `26003`, `26010`, `27001`) are not copied. `27001` holds a key of that project.

### Update check: what changes in Expert 4.13

A project moved to Expert 4.13 is compiled with Expert 4.13's logic modules and QuadClient packages, not with those of the Expert that made it. [project_update.py](project_update.py) checks what that changes, with step 03's [dependency catalogue](../03-reconstruction/catalogue/README.md) (Expert 4.0 to 4.13) as the reference. It only reads; its findings go into the report under `update`, and its problems and review items into the report's lists.

- **The project's own Expert version** is taken from its parts: the catalogued version that ships most of the logic definitions in its folder and of its QuadClient packages. The `.hs3` header can name another one (a project started from Gira's sample keeps the sample's old version); the report then says both.
- **Logic modules, per module used by a block** (record `20101`, module in field 7):
  - the project's definition comes from its folder (`hs_dat/logik.dat`, `hs_logic/*.hsl`), else from the catalogue for the project's version;
  - Expert 4.13 ships the same definition (catalogue, or `--expert`): nothing to do;
  - another definition: with `--expert`, every link of every block (`20105` connections and `20111` constants) is checked against the 4.13 definition. A link to an input or output that no longer exists, or whose definition changed, is a **problem** naming the blocks. When all links still match, it is a review item: the module may behave differently;
  - not in Expert 4.13 and not in the project folder: a **problem**, because Expert 4.13 cannot compile those blocks;
  - the project's own HSL modules travel with the project folder.
- **QuadClient templates and plug-ins:** the project's package version, the Expert versions that shipped it, and the version Expert 4.13 uses (its quad folder, else the catalogue). Packages that change version are listed together. With the quad folder, the slots and parameters the 4.13 version of a template no longer has are listed too.
- **Design:** whether Expert 4.13 ships the project's visualisation design.

Without the catalogue (`--catalogue ""`) and without `--expert`, nothing is compared and nothing is assumed.

**Rebuilding with Expert 4.13's parts.** Given `--expert`, the converted project gets Expert 4.13's logic modules (`hs_dat/logik.dat`) when no block would lose or change a link, so that it holds what a project made in Expert 4.13 holds. If one module stands in the way, the project keeps the old file as a whole and the report names the module and its blocks (`logic_definitions`). The original project folder is never changed. QuadClient templates and plug-ins are not part of a 4.13 project folder: Expert 4.13 uses the ones installed in its quad folder, so the update check lists the version changes and `--quad-import` adds the missing ones.

Not yet verified with Expert 4.13 itself: whether it compiles a block with the project's `hs_dat/logik.dat` or with its own `dat/logik.dat`. The owner's test (an Expert 4.13 export of the converted project, audited with step 04 in migration mode) answers that.

### Use

You need:
- the Expert 4.x project, i.e. the `.hs3` with its folder next to it;
- a blank project saved by Expert 4.13 (*Neues Projekt*, then save). Its `99999` line, its system objects and its default settings are the reference;
- recommended: `--expert`, Expert 4.13 as downloaded from Gira (the ZIP or the setup `.exe`) or its program folder. An installer is unpacked into `Data/Expert/4.13` with step 03's [expert_unpack.py](../03-reconstruction/expert_unpack.py) (7-Zip; the installer is never run, a version already unpacked there is reused). Its logic modules are checked link by link and taken over when that is safe (see above); its quad folder is used when `--quad` is not given. The recovery window fills in an installed Expert 4.13; you can choose an installer instead. The installer holds no blank project, so `--blank` is still needed.

```sh
python3 hs3_to_hs4.py --self-test
python3 hs3_to_hs4.py PROJECT.hs3 --blank BLANK.hs4 --out "<Expert 4.13 project folder>" [--name NAME] \
        [--expert gira_experte_setup_v4.13.0.zip | "<Program Files>/Gira/HS+FS Experte 4.13" [--keep-logic]] \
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
2. Expert 4.13 checks passwords against stricter rules. Where the check reports "Das verwendete Passwort erfüllt nicht die notwendigen Voraussetzungen", set a new password for that user. Expert does not open the transfer dialog until then. The tool never chooses passwords.
3. Export to a file (*Übertragen → Über USB-Speicher → Als Datei:*) and audit the export against the 4.4 export or the PRG.DAT with step 04 in migration mode: `hst_audit.py --migration NAME.hst ORIGINAL.hst --reference-source PROJECT.hs3`. The strict mode would report every renumbered object.

Under Wine, step 03's `expert_env.py --home ENV check NAME.hs4` and `export` do the check and the export with Expert 4.13. The tab *Über Netzwerk* is never used.

### Measured on the vendor sample

| Version | Expert 4.13 check |
| --- | --- |
| Container only | Does not open the project: function templates not found |
| Container only, QuadClient part set aside | 30 errors: system object tags, device type, passwords |
| With the rules above | No errors left from the conversion. Remaining: the 2 user passwords, a notice that the KNX interface is discontinued, and the QuadClient error under Wine |

Export (with test passwords, QuadClient part set aside) compared with Expert 4.4's export of the same project:
- **Objects:** all 292 objects are present, plus the 10 new system objects.
- **Logic:** 117 logic blocks and 78 links in both. The strict audit marks the logic as different, because the added system objects shift the runtime object numbers. Step 04's `--migration` mode compares by source object ID. With the 4.4 project as `--reference-source`, it finds the logic **isomorphic** and the objects, group addresses and aliases equal. Its one judged finding is the QuadClient part, which was set aside in this export.
- **Record types:** 66 of 84 have equal counts. The others are:
  - lists and objects that QuadConfig generates (not compiled here);
  - design texts (`8043`): the 4.4 design is not installed in 4.13;
  - `8023`, from `10020`;
  - records that are new in 4.13.

### Limitations

- **QuadClient not compiled.** QuadConfig 4.13 does not run under wine-mono, because its licence check needs SHA-1 RSA. The QuadClient part of a converted project has therefore not been compiled. Check it on Windows.
- **One project.** The rules come from one project. Visualisation, lists and logic records are kept unchanged. Expert 4.13 accepted them on that project; other projects may hold families that 4.13 reads differently.
- **Other versions.** The rules are written for any `.hs3` of Expert 4.x: settings records keep their fields and get the blank 4.13 project's values for the fields they lack, whatever their length. Converted offline without error: Expert 4.4 projects, and Gira's sample project in the older format that Expert 2.8 saved (as shipped with Expert 4.4; its settings records are shorter). Only the conversion of Expert 4.4 projects was checked in Expert 4.13. A project of another version is converted with a note in the report: let Expert 4.13 check it. The tool also notes a blank project of another version than 4.13.
- **Your data.** The blank project, the quad folder and the projects contain vendor and installation content. They stay on your machine and are never part of this repository.

Independent project; not affiliated with or endorsed by Gira.
