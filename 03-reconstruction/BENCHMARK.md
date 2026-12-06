# Blind round-trip benchmark

[Back to step 03](README.md)

[benchmark.py](benchmark.py) tests the reconstruction toolkit on real projects that someone else made. Each test is blind and runs offline.

## Corpus and distribution terms

The corpus is a local folder. Its candidates are publicly distributed Gira demonstration projects (Gira partner downloads, KNX user forum downloads), plus the vendor sample project of the Expert installation.

- **Third-party projects stay local.** They are never added to Git, never quoted and never redistributed. Every user downloads them under the terms of their source and adds them with `benchmark.py add`.
- **The manifest stays local too.** `corpus.json` holds the source and the SHA-256 of every archive and project, so a run can be repeated on exactly the same files.
- **Only sanitized results are published.** A published result holds counts, record codes, datatype codes, logic-module numbers, stage statuses and problem categories. Numbers and quoted text are removed from it.

## Procedure

```
python3 benchmark.py add ID ARCHIVE_OR_HS3 --bench DIR [--source URL] [--note TEXT]
python3 benchmark.py run [ID ...] --bench DIR --base BASE.hs3 --blank BLANK.hs3 --expert "<Expert program folder>" [--home ENV]
python3 benchmark.py publish --bench DIR [--out results.md]
```

For each project, the run does the following:

1. **Reference.** The local Expert compiles the original HS3 offline ("Save in file" / "In Datei speichern", never "Via network" / "Über Netzwerk") into `blind/reference.hst`. This file is what a HomeServer would hold.
2. **Blind reconstruction.** `reconstruct.py` gets a folder that holds only `reference.hst`. The original HS3 is never given to it. The template (`--base`) comes from the vendor sample project, not from the project under test.
3. **Workflow.** The reconstruction passes these stages: generated, Expert check, compiled, then the structural audit against `reference.hst` (step 04).
4. **Independent comparison.** The reconstructed HS3 is compared with the original HS3, which the generator never saw. The comparison covers:
   - record counts per source family;
   - objects per datatype;
   - logic modules;
   - visualisation records;
   - QuadClient.
5. **Inventory.** The run records everything that was left out or not supported:
   - record families;
   - datatypes;
   - logic modules;
   - visualisation elements;
   - QuadClient dependencies.

## Levels

| Level | Meaning |
| --- | --- |
| L1 reconstructed | Generated, the Expert check finds 0 errors, and the result is compiled with a verified HST structure |
| L2 audited | L1, and the structural audit stage passed: step 04 finds no open difference with `reference.hst` (reviewed findings in `--accept` are weighed by that stage) and the QuadClient rights do not differ. An accepted-findings list never overrides a stage that needs review |

Functional equivalence is never claimed. Only a test on an installation can show it.

## Results

See [benchmark results](#measured-expert-44) below. Results that come from the vendor sample are not independent: the generator's template is derived from the same installation.

<a id="measured"></a>
### Measured (Expert 4.4)

| Corpus | Reference | Level | Generated | Expert check | Compiled | Audit (step 04) |
| --- | --- | --- | --- | --- | --- | --- |
| Vendor sample project (German, Expert 4.4) | compiled | **L1 reconstructed** | passed | 0 errors | passed, structure verified | 8 open findings |
| Demo project A (published by the vendor, 2011, about 50 objects) — HST only | compiled | **L1 reconstructed** | passed | 0 errors | passed, structure verified | 26 open findings |
| Demo project A — with its design folder supplied (`--supplied`) | compiled | **L1 reconstructed** | passed | 0 errors | passed, structure verified | 14 open findings (4 of them decoder notices identical on both sides) |
| Demo project B (published by the vendor, 2010, QuadClient plug-in demo) | **not compiled** | research case | — | — | — | — |
| Demo project C (publicly downloadable from the vendor, 2018, URL endpoint demo, made with Expert 4.7), prepared with three settings | compiled | **L1 reconstructed** | passed | 0 errors | passed, structure verified | 5 open findings (1 archive member, 4 decoder notices identical on both sides) |

The demonstration projects were published by the vendor. They stay on the test machine and only these counts are published. They are independent of the generator's template.

- **Demo project A** uses a design that Expert 4.4 does not install. It is the first case for the needs list (`prg_to_hs3.py --needs`). From the HST alone the generator keeps the template design, so the design and visualisation records differ. With the project's design folder supplied, they match except for the visualisation elements still open for L2.
- **Demo project C** is a public download (no login). As published, the original does not pass Expert 4.4's check: three settings are deliberately left blank (the object gateway is disabled, there is no administrator password, the web server port is not valid). A copy with only those three settings filled is the corpus input; its project content is unchanged.
- **Demo project B** does not compile even as the original: Expert 4.4's check reports an error in the QuadClient configuration ("Die Konfiguration für den QuadClient enthält Fehler"). Its QuadConfig project comes from an older QuadConfig version. It is kept as a research case.

The first run of demo project A found 40 findings and these gaps, now fixed:
- system objects with a group address and gateway flags;
- internal objects with a group address: Expert refused the project 5 times with "Ungültige Gruppen-Adresse";
- IP telegrams to send and to receive (8140/8141, 8150/8151);
- logic commands that send an IP telegram or run a list (6005 class 8 and class 2);
- list entries that send an IP telegram.

**Gaps that the benchmark found and that are now fixed:**

1. **Text commands.** A logic command that sends text was written with source entry type 2. The Expert check refused it ("Invalid value used in command." / "Ungültiger Wert in Befehl verwendet.", 4 times). The model now names such a command `set_text`, and the generator writes entry type 11. A controlled experiment (`experiments.py logic_commands`) confirms entry type 11 and shows entry type 2 refused.
2. **Sequence and archive IDs.** QuadConfig refused the conversion (`kfseqnf`): a QuadClient function named a sequence by its original source ID, which the generator had renumbered. Sequences and archives now keep the source ID that the QuadClient registers name.
3. **Logic commands on archives.** Logic commands that target a data archive or a message archive are rebuilt (source 20200 target class 3; confirmed by `experiments.py logic_archive_commands`).
4. **QuadClient files in the HST.** The archive and message registers, the MyTouch buttons, the browser entries and four design images now match the reference. Plug-in archive links are written to `plugins/links.xml`. The audit compares QuadClient registers as sets of lines and ignores the compile time stamp in `PUTEMERG.DAT`.
5. **Single settings.** The status slots (10002 from 4005, by a measured slot table), the source 14020 records (runtime 1072), the design title (8012, from the project's own `client.hsc`) and the file order of the status list (16400, 16403, 16401) now match the reference. Controlled experiments: `experiments.py system_roles`, `calendar_14020`.
6. **Command lists.** Command lists (source 14030/14031/14032, runtime 8115/8116/8117) are rebuilt. A command in a list is laid out as a logic command. Controlled experiment: `experiments.py command_list`. Lists that QuadConfig generates itself are left to QuadConfig.
7. **Cameras.** Cameras (source 15000, runtime 1040), camera archives (16100, 8024) and logic commands that store a camera image are rebuilt. Camera archives keep the source ID that `TRANS_CAMARCH` names. Controlled experiment: `experiments.py cameras`. Logic and the QuadClient registers now match the reference completely.
8. **Diagrams.** Diagrams (source 25201, runtime 8090–8094) are rebuilt. On the vendor sample the rebuilt record equals the original field for field, except the name, which is not compiled. Controlled experiment: `experiments.py diagram` (78 variants, one field each).
9. **Decoder.** Step 02 reported logic commands with six fields (valueless commands, archive and camera commands) as `malformed_binding`. It now reads the target class.
10. **Demo project A.** System and internal objects with a group address, IP telegrams (source 22500/22501 and 22000/22004, runtime 8140/8141 and 8150/8151), and commands and list entries that send a telegram or run a list. Controlled experiment: `experiments.py ip_telegram` (40 variants).
11. **Demo project C.** Four gaps, now fixed:
    - A program without a visualisation design (no 8012) got the template design. The template design is now removed, and users get start point 0.
    - Internet access mode 5 (runtime) ↔ source value 7.
    - The object gateway's address entries (runtime 8180 fields 2–16 ↔ source 10044, one flag and three texts per entry). They are written only when present.
    - User field 8005.24 ↔ source 13001 field 21.

    Results: 24 findings on the first run, 5 now.
12. **What the input needs.** `prg_to_hs3.py --needs` lists the design and the logic modules that the installation lacks. `--design-dir` and `--hsl-dir` take them from the user before conversion.

**Open for L2** (step 04 against `reference.hst`):

| Area | Runtime families | What is missing |
| --- | --- | --- |
| HomeServer menu visualisation | 8014, 8017, 8020, 8021, 8022 | Menu pages, elements and element commands are not rebuilt |
| Visualisation images | 8037, 8038 | Image elements on visualisation pages |
| Archive members | — | 42 visualisation images only in the reference (see visualisation) |

These families are not rebuilt. The generator lists them in `report.json` under `unsupported_functions` (family, meaning, number of records) and as one problem line "not rebuilt (unsupported)", so that a user knows which functions to rebuild in Expert. The layout of 8021 is not decoded.

The independent comparison with the original HS3 shows the same picture. Objects, datatypes, logic modules, lists, archives, cameras (15000, 16100), diagrams (25201) and settings are rebuilt. The source families of the HomeServer menu visualisation (12001, 12101) and the image elements (18002, 18004) are not. (An earlier version of this paragraph also listed cameras and diagrams as not rebuilt; items 7 and 8 above closed those gaps.)
