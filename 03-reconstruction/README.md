# Step 03 — Editable project reconstruction

[Back to project overview](../README.md)

Without the command line: the guided recovery of the optional [recovery window](../gui/README.md) runs this step for you, with the dependency checklist, the Expert instructions and the audit of the HST you save; tab **3 · Reconstruct** under *Advanced tools* runs it directly. The window stops on missing dependencies by default (`--deps-policy stop`), uses the experimental rebuild only after you confirm its explanation, and passes the original PRG.DAT as `--reference`.

**Status: v0.3.0, experimental. A compile environment, a generator from decoded runtime records to an Expert project and a PRG.DAT → HST packager are available. The per-type mappings are checked on one Expert 4.4 installation, the vendor sample project and public demonstration projects ([benchmark](BENCHMARK.md)); a generic, rule-driven translator (rules derived with Expert as an oracle) is in progress. Expert 4.13 inputs are read; converting a 4.4 project to 4.13 is [step 06](../06-conversion/). See the limits below, the [maintenance record](../docs/maintenance-tool03-v0.2.0.md) and the [QuadClient semantics](SEMANTICS.md) added in v0.3.0.**

**Private result.** One HomeServer 4.4 installation was reconstructed with private, installation-specific tooling:
- Expert compiled the editable project;
- it was [audited](../04-validation/AUDIT.md) against the original program download;
- its owner transferred it to the original device, where it was confirmed ([audit notes](../04-validation/AUDIT.md#confirmation-on-the-device)).

The method and every confirmed format fact are documented here. The experimental public generator below rebuilds that installation and the vendor sample project; it is not yet proven on other installations, and the generic rule-driven translator is still in progress.

Goal: a public tool that reconstructs decoded project data as an editable HS3/HS4 engineering project. It must report missing information rather than invent it. No claim of complete or compatible reconstruction is made for other installations or firmware versions.

## How to use step 03

You need the decoded program download from [step 02](../02-decoding/) and the Gira HS/FS Expert (a free download from Gira) in the version that [versions.py](versions.py) names: on Windows, or under Wine on Linux (`--mode wine`, see `expert_env.py` below). To rebuild the project only its files are needed: `python3 expert_unpack.py <the downloaded ZIP or setup .exe> [--dest FOLDER]` unpacks the installer with 7-Zip, without running it, into a folder named after the version, `4.4` for example (default under `Data\Expert` in the tools' folder), which works as `--expert` folder: sample project, `dat/logik.dat` and the bundled `logic/*.hsl` (found under `$DOCUMENTS` in that folder). Checking and exporting in Expert still needs Expert installed. By default the Expert check and the export are done by you, in your own Expert; the tools write the project before and audit the result after.

```
python3 reconstruct.py DECODED/ --reference PRG.DAT --blank BLANK.hs3 \
        --expert "<Expert program folder>" --out "<Expert project folder>" --name NAME --work WORK
```

0. **Dependencies.** Before anything is written, the workflow lists what the program download needs from outside: logic modules, the visualisation design, QuadClient templates, plug-ins, symbols and designs. Each is compared with your Expert installation and with files you supplied. When something is missing or different, it asks what to do: supply the files and rescan, continue and report what is unsupported, rebuild experimentally, or cancel. See [Dependencies](#dependencies-what-the-input-needs-dependenciespy) below.

   The same list is available without generating, as a checklist of the source files to supply:
   ```
   python3 prg_to_hs3.py DECODED/ --needs --expert "<Expert program folder>"
   ```
   Each item gets a class from the [dependency catalogue](catalogue/) (metadata and fingerprints of what Expert 4.0 to 4.13 ship): standard and available, standard of another Expert version, standard but missing locally, known external, custom or modified, generated, unknown, or manual review. It also gets the Expert versions that ship that exact definition, where to get the file, and whether reconstruction can continue without it. The workflow's dependency step shows the same class per item. An item that is not in the catalogue is *unknown*, never automatically *custom*, because the catalogue is not verified complete. For a version that is not covered, download its installer from Gira and add it with `catalogue/Expert-Catalogue.bat`.
1. **Generate.** The project `NAME.hs3` and its folder are written to `--out`, and the workflow stops (exit status 4). `WORK/NEXT-STEPS.txt` says what to do next.
2. **Check in Expert.** Open `NAME.hs3` and click **Check** (*Prüfen*) in the toolbar. It must report "No errors found." (*Keine Fehler gefunden.*). If it reports errors, keep the list and report it rather than changing the project by hand.
3. **Export in Expert.** **Transfer** (*Übertragen*) → tab **Save in file** (*In Datei speichern*) → choose a file name → **Start** (*Starten*), until "File successfully saved." (*Datei erfolgreich gespeichert.*). Expert 4.13 instead has the tab **Über USB-Speicher** with **Als Datei:**. Never use **Via network** (*Über Netzwerk*): nothing is sent to a HomeServer here.
4. **Audit.** Give the saved file back to the workflow:
   ```
   python3 reconstruct.py --resume --work WORK --hst SAVED.hst --checked
   ```
   `--checked` confirms that the check in step 2 reported no errors. The workflow checks the structure of the HST and audits it against the original program download ([step 04](../04-validation/)). Every difference is listed in `WORK/report.json` and `WORK/audit.json`.
5. **Test on the installation.** Only you can do this; no tool claims that the functions work.

Expert's labels in its English and German versions (from the installed `dat/en/lang.xml` and `dat/de/lang.xml`):

| English Expert | German Expert | Where |
| --- | --- | --- |
| Create a new project | Neues Projekt anlegen | New project dialog |
| Select template for the new project | Vorlage für neues Projekt auswählen | New project dialog |
| Check | Prüfen | Toolbar: project check |
| No errors found. | Keine Fehler gefunden. | Result of the check |
| Transfer | Übertragen | Toolbar: opens the transfer dialog |
| Save in file | In Datei speichern | Transfer dialog: the only tab to use |
| Via network | Über Netzwerk | Transfer dialog: never used by this project |
| Start | Starten | Transfer dialog |
| File successfully saved. | Datei erfolgreich gespeichert. | Transfer dialog messages |
| Important → Transfer | Achtung → Übertragen | Warning box before a transfer |

**Template.** You do not make a template project yourself. Every Expert installation ships Gira's sample project as a ZIP (`.hspt`) in `<Expert program folder>\hsv\<language>\`. Step 03 unpacks it into `WORK\template\` and builds on it ([vendor_sample.py](vendor_sample.py)). It prefers the sample with the QuadClient visualisation (`muster-<date>-av-<language>` in Expert 4.4, `Musterprojekt_QC_…` in Expert 4.13), in your language, then English, then German. Measured with Expert 4.4: a project built on the unpacked sample passes Expert's check with 0 errors and compiles to the same HST as one built on a template Expert made from that sample. Only the export time differs. Expert asks once to convert the older sample format when it opens the project. Expert 4.13's sample was not checked this way yet. `--base TEMPLATE.hs3` still takes a template project you made yourself.

`BLANK.hs3` (optional) is a new empty project made by the same Expert. Everything stays on your machine.

## Dependencies: what the input needs: [dependencies.py](dependencies.py)

A program download refers to things that are not part of it in editable form. The workflow takes stock of them from the input itself before anything is written: the decoded records and the files compiled into it. No KNX or ETS export is needed.

| Kind | Found in the input | Compared with | What decides "available" |
| --- | --- | --- | --- |
| Logic module | instances (6001) and definitions (5001–5012) | `dat/logik.dat`, Expert's `logic/*.hsl`, supplied `.hsl` | the definition rows equal those in the input; the ID alone is not enough |
| Visualisation design | design name and title (8012) | Expert's `designs/<lang>/`, supplied design folders | a `client.hsc` that names the design |
| QuadClient template | `<template id version>` and the devices built from it | `quad/templates/data/<id>/`, supplied packages | same version, and every slot the devices connect is defined in `interface.xml` |
| QuadClient plug-in | `<plugin id version>` and its instances | `quad/plugins/data/<id>/`, supplied packages | same version |
| QuadClient symbol | icons named by menu items and buttons | Expert's icon sets in `quad/client/design_<n>/`, supplied packages | the icon file exists (by name; the compiled copy in the input is noted) |
| QuadClient design | `CLIENT/DESIGN_<n>/CLIENT_DESIGN.XML` | `quad/client/design_<n>/client_design.xml` | the XML content is equal |

Each logic module also gets a category: *native* (in `logik.dat`), *external* (an installed `.hsl`), *custom* (only in the input) or *generated* (used only by logic that QuadConfig writes on every compile).

States: *available*, *supplied*, *generated*, *missing*, *differs* (installed, but another definition or version), *supplied_differs* (you supplied it, but it does not match the input) and *unknown* (no `--expert` given, so nothing is claimed).

### The dependency folder

The workflow creates `WORK/dependencies/` (or the folder named by `--deps`):

```
dependencies/
  README.txt
  hsl/                    logic modules: <number>_<name>.hsl, e.g. from the original project's hs_logic folder
  designs/                visualisation designs: <Design>/client.hsc with ico/ and visubg/
  quadclient/templates/   <id>.hst packages (from a project's qc_hst folder) or unpacked <id>/ folders
  quadclient/plugins/     <id>.hsp packages (qc_hsp) or unpacked <id>/ folders
  quadclient/symbols/     <id>.hsm packages (qc_hsm) or .zip icon sets
```

The folder is scanned again on every run and after every "rescan". The input is loaded once; a rescan neither extracts nor decodes it again. A supplied file is checked against the definition in the input like an installed one. A file that does not match is reported as *supplied_differs* and is used only because you put it there. Nothing is ever downloaded, and an installed template is never replaced by a supplied one.

### What the prompt looks like

On a terminal the workflow stops at every open item and says what is needed, why, what depends on it, where to put it and what happens without it. Example from a public demo project whose design Expert 4.4 does not install:

```
1 dependency item(s) need attention:

visualisation design GIRA1366x768V "GIRA 1366x768 Vollbild": MISSING
  why:        the HomeServer visualisation uses design GIRA1366x768V (428 image(s) in the input)
  place in:   WORK/dependencies/designs
  without it: the template's design is kept: design and visualisation records differ from the original
              (measured on a demo project, BENCHMARK.md)
  continue:   yes

What now?
  1  I have put the files in the dependency folder: rescan
  2  continue; what is missing is reported as unsupported
  3  continue with an experimental rebuild where possible (logic modules defined in the input)
  4  cancel
```

With the design folder copied into `designs/` and answer 1, the rescan reports the design as *supplied* and the workflow goes on.

| Choice | What happens |
| --- | --- |
| 1 rescan | The dependency folder is scanned again and the prompt repeats while something is open. |
| 2 continue | Missing custom logic modules are left out; Expert's check will report them as unknown. Every open item is recorded as *unsupported* in the manifest and the report. |
| 3 experimental rebuild | A missing custom logic module that the input defines is rebuilt as `hs_logic/<n>_Recovered_<n>.hsl`, a *candidate*: its module name and input/output names are not compiled, so they are invented. Other open items are handled as in 2. |
| 4 cancel | No project is written; only the manifest `WORK/dependencies.json`. Exit status 5. |

Where an effect has not been measured, the prompt says so ("not measured"). Measured consequences: Expert 4.13 does not open a project whose QuadClient templates are not installed ([step 06](../06-conversion/)); without its design, a project keeps the template design ([benchmark](BENCHMARK.md)).

### Without a terminal (benchmarks, CI)

`--deps-policy` decides without asking: `continue`, `rebuild` (the default when there is no terminal, the earlier behaviour) or `stop` (exit 5 as soon as something is open). `ask` is the default on a terminal. The benchmark always uses `rebuild`. The recovery window uses `stop`, and `rebuild` only after the owner confirmed the explanation for the items open at that moment.

### Modules of a later Expert version

`--needs` and the recovery window recommend the Expert version that ships the most of the input's logic modules and QuadClient templates: *Recommended use: Expert 4.4*. Modules or templates of other versions (for example HSL files of Expert 4.5 in a 4.4 project) are listed under it: *Additional from Expert 4.5: logic module …*. Newer Expert versions open projects of older ones. The alternative is to keep the earlier Expert and supply those HSL files. Advice only: it changes nothing that is generated ([details](catalogue/README.md#modules-of-a-later-expert-version)).

### The manifest

`WORK/dependencies.json` (schema `gira-dependency-manifest`, version 1) holds every item with its kind, ID, name, version, category, state, where it was found, the definition check, what requires it (logic instances and linked objects, devices, plug-in instances, menu items), why, where to place it, the consequence without it, whether a rebuild is possible, and the resolution. It also holds the policy, the answers given and the counts per kind and state. `report.json` points to it.

The same check runs on its own:

```
python3 dependencies.py DECODED/ --expert "<Expert program folder>" --deps DEPS --init --manifest deps.json
```

`prg_to_hs3.py --needs` still gives the shorter list of design and logic modules.

## Optional: Expert under Wine, automated (development and tests): [expert_env.py](expert_env.py)

Not needed for the steps above. This is how the project's own tests, the [experiments](#generic-reconstruction-profiles-model-workflow-experiments) and the [benchmark](BENCHMARK.md) compile many projects without anybody clicking. `reconstruct.py --mode wine` uses it for steps 2 and 3.

Runs the official Gira HS/FS Expert (4.4; 4.13 with `setup --installer`) with QuadConfig under Wine on Linux, without a Windows machine, so an HS3 project can be compiled to an HST file automatically.

```
python3 expert_env.py setup                        # asks for confirmation (--yes: confirmed beforehand), downloads ~250 MB from Gira + wine-mono, verifies SHA-256
python3 expert_env.py new NAME --template muster   # new project from Gira's sample template (designs, QuadClient templates)
python3 expert_env.py export PROJECT.hs3 OUT.hst   # Transfer → Save in file (Übertragen → In Datei speichern); nothing is sent
```

- Vendor files are downloaded from the vendors' sites at setup time and checked against fixed SHA-256 values; they are never stored in this repository.
- Wine must run with a minimal environment (large environment variables crash the 32-bit loader); the installer is unpacked with 7z and its Latin-1 file names converted to UTF-8, because the NSIS installer does not run silently under Wine.
- wine-mono provides the .NET runtime for QuadConfig. Without it Expert silently exports an HST without QuadClient files; with it the export contains them.
- Expert 4.13's QuadConfig needs two things wine-mono 8.1 lacks, which [mono_fix.cs](mono_fix.cs) adds (built and run with wine-mono's own C# compiler and Mono.Cecil): RSA signature checks that name the hash algorithm ("SHA1") instead of its OID (QuadConfig's property grid checks its licence that way), and the WinForms resource with the property grid's toolbar texts. Only wine-mono's `mscorlib.dll` and `System.Windows.Forms.dll` in the prefix change; the originals are kept as `*.orig`, nothing of Gira is changed. Not applied for Expert 4.4: there the working QuadConfig shows its "Addon Import" dialog, which the automation does not answer. QuadConfig 4.13's notice "Bitte die Hinweise zur Version im changelog beachten" is confirmed; its question to add a user "Admin" stops the check with an error (step 06 prevents it).
- Export and project check are driven with window messages by `expert_check.exe` (built from [expert_check.cs](expert_check.cs) with wine-mono's compiler): toolbar buttons, the transfer dialog's tab, file name, Start (*Starten*) and message boxes are found by class and caption, and the result is read from the dialog's message list ("File successfully saved." / "Datei erfolgreich gespeichert."). A moved or covered window does not change what is done. Creating a new project and the first-run dialog still use xdotool at fixed positions. The automation matches the German captions and is tested only with the German Expert 4.4.0; the English captions are in the table above.
- Verified: two independently set-up environments exported the same sample project; [hst_audit.py](../04-validation/hst_audit.py) found the logic isomorphic and only one archive member different.
- **Time limit.** One Expert operation (open and check, open and export, new project) takes 15–30 s. Every wait inside it ends at one shared limit of 120 s (`GIRA_EXPERT_STEP_LIMIT`). Beyond it, the automation has met a window it does not know: the operation stops and reports the open windows, the message boxes and a screenshot, instead of waiting. Every message to Expert's windows uses `SendMessageTimeout` (3 s), so a busy Expert never blocks the tool.
- An export counts only when the written HST passes a structural check (complete ZIP, info.dat hashes, nested stamm.dat); otherwise it is renamed `*.incomplete`. Expert is stopped after every command, also after an error.
- Wine maps the host file system as drive `Z:`, so Expert can read files outside its prefix. Run the environment as a user, or in a container, without access to unrelated private data.

## Generator (experimental): [prg_to_hs3.py](prg_to_hs3.py)

The basis is the output of step 02 (the `prg_decode.py --auto` folder with `records.txt` and `files/`). A PRG.DAT or an HST is also accepted as input. The original PRG.DAT is used only to validate the result (step 04).

```
python3 versions.py DECODED/                      # which Expert version compiled it, which one to use
python3 prg_to_hs3.py DECODED/ --needs --expert "<Expert program folder>"   # checklist: design, logic modules, QuadClient packages
python3 prg_to_hs3.py DECODED/ --blank BLANK.hs3 --expert "<Expert program folder>" \
        --out PROJECTS/ --name NAME --report report.json [--names observed|inferred|legacy] [--semantics semantics.json]
python3 quad_semantics.py DECODED/ --expert "<Expert program folder>" --investigate   # names, findings, unresolved references
python3 expert_env.py check PROJECTS/NAME.hs3       # optional, Wine (or Check / Prüfen in Expert)
python3 expert_env.py export PROJECTS/NAME.hs3 NAME.hst   # optional, Wine (or Transfer → Save in file / Übertragen → In Datei speichern)
python3 ../04-validation/hst_audit.py NAME.hst PRG.DAT
python3 prg_to_hs3.py --self-test                  # synthetic regression tests (also recon_checks.py, expert_env.py)
```

What is rebuilt from the runtime:
- objects (with value lists), lists, logic (blocks, connections, constants, commands), command lists;
- archives, message archives, the status list, diagrams, cameras and camera archives, network and settings records, IP requests and HomeServer users;
- the visualisation design (language detected from the design texts) and the QuadClient visualisation pages;
- the QuadConfig project, including users and templates.

Objects keep their original source IDs where `TRANS_KO` names them; sequences (lists), data archives and message archives keep theirs where `TRANS_SEQUENZ`, `TRANS_ARCH` and `TRANS_MSG` name them and the ID is free. The QuadClient configuration refers to these items by source ID.

The QuadConfig project also gets the MyTouch button groups, the browser entries with their time-out, and the plug-in links to archives. A controlled QuadConfig experiment (two variants of the vendor sample, compiled offline) confirmed how MyTouch buttons are compiled: `multi` is the mode, `close` is 1/0, `ico_up` is the image, and the commands are encoded as in the menu. Group captions, image categories and URLs that a mode does not use are not compiled; neutral values are written instead. A design image whose installed version differs from the one in the input is taken from the input, because Expert copies design images byte for byte.

Not yet rebuilt:
- HomeServer menu visualisation (8014/8017/8020), image elements on visu pages (8037) and element actions other than "go to page";

Everything left out, and every assumption made, is listed in the JSON report.

Expert 4.4 does not compile object, worksheet and block names. An Expert 4.13 runtime keeps object names and source IDs; step 03 uses them ([retention study](../docs/expert-4.13-runtime-retention.md)). For 4.4 input, since v0.3.0 they are proposed from the QuadClient semantic model ([SEMANTICS.md](SEMANTICS.md)):
- an object that fills a QuadClient slot is named after its floor, room, function and slot, for example `Recovered\QuadClient\Attic\Bedroom\Ceiling light - Brightness value (KO 57)`;
- worksheets are titled after the places and functions of the objects they use;
- logic blocks are named after their installed module.

Names come only from observed facts unless `--names inferred` is given; inferred names are then written under `Recovered (inferred)`. `--names legacy` writes the v0.2.0 neutral names. The policy changes names only; the self-test checks that every binding stays identical. Page and archive names stay neutral.

Validation, kept apart by what it shows:
- **Private result (one installation).** On its real PRG.DAT, Expert's check reports no errors and the export is logic-isomorphic to the original. This holds for that installation only.
- **Measured on reference inputs.** The vendor sample project, converted from its HST and exported again, matches its original in objects, lists, logic, archives and settings.
- **Not claimed.** Compatibility with other installations, other Expert versions or functions the reference inputs do not use. An input from an unverified firmware or record layout is refused unless `--allow-unverified-version` is given.

### Checks, report and stages: [recon_checks.py](recon_checks.py)

The generator reports instead of guessing. Its JSON report holds:

| Key | Content |
| --- | --- |
| `source` | SHA-256, size, integrity checks and every decoder diagnostic of the input (steps 02 and 04). A failed integrity check stops the generator unless `--allow-damaged-input` |
| `version` | firmware, compile date, record layout against the verified Expert 4.4 profile |
| `assumptions` | mappings used that rest on an assumption, for example a value seen in one compilation only |
| `system_objects` | how many template system objects stand for runtime objects (datatype, value fields and status-slot role checked) and why the first other one does not |
| `id_check` | duplicate IDs and unresolved references in the written project; nothing is written when it is not empty |
| `placeholders` | policy (`--placeholders create` or `omit`) and the QuadClient links to objects the program never contained. Placeholders are not counted as recovered objects |
| `logic_module_check`, `recovered_logic_modules` | module definitions against the installation; a rebuilt module is a `candidate` |
| `quadclient`, `quadclient_rights` | QuadClient conversion notes, elements without a user group (`access_defaults`) and the original object rights |
| `semantics` | Naming policy, objects named from observed or inferred semantics, relationship and finding counts, unresolved QuadClient references ([SEMANTICS.md](SEMANTICS.md)); the full model with `--semantics FILE` |
| `assets` | template files kept, files written, input files Expert writes again on export, original files not in the project |
| `stages` | generated → expert_checked → compiled → structurally_audited → functionally_verified; each passed, failed or needs_review |

A stage passes only after the earlier ones; a failed stage resets the later ones. The generator sets `generated`; the others are recorded with their evidence, and `functionally_verified` only after the owner has tested the installation:

```
python3 recon_checks.py stage report.json expert_checked passed --evidence "expert_env check: 0 errors"
python3 recon_checks.py verify-hst NAME.hst                 # structure of the export (also done by expert_env export)
python3 recon_checks.py stage report.json compiled passed --evidence "verify-hst: structure ok"
python3 recon_checks.py rights PRG.DAT NAME.hst              # QuadClient object rights: changed or widened
python3 recon_checks.py stage report.json structurally_audited passed --evidence "hst_audit: findings reviewed"
```

`learn_mapping.py` fits mapping rules to one project and its export (`--types` limits it to some runtime record types). Its output is a list of hypotheses (`status: hypothesis`) until a controlled recompilation confirms each rule. The generator does not use it.

### Generic reconstruction: profiles, model, workflow, experiments

The generator is being turned from the automation of one recovery into a reconstruction engine for unknown projects. The pieces, each with its own self-test in `tests/run_all.py`:

| Piece | Role |
| --- | --- |
| [mapping_profiles.py](mapping_profiles.py) | Version-specific rules, kept out of the generator. Each rule has an id, the runtime and source record families it covers, an evidence status, the Expert versions it holds for and the tests that cover it. `python3 mapping_profiles.py --markdown` lists them, with the stored experiment verdicts (`--version` picks the profile, default 4.4) |
| [project_model.py](project_model.py) | Version-independent intermediate model (`gira-project-model` v1): objects by datatype name, aliases, lists, logic instances and commands, archives, IP requests, HomeServer users. Runtime families it does not model are kept as raw records |
| [reconstruct.py](reconstruct.py) | One workflow: generate → Expert project check → offline compilation → structural audit (step 04). The check and the export are done by you in Expert (default, `--resume` continues) or by `expert_env.py` (`--mode wine`). Stage results in `report.json`; exit 0 passed, 2 needs review, 1 failed, 3 research case, 4 the Expert steps are next, 5 cancelled at the dependency step |
| [experiments.py](experiments.py) | Controlled native experiments: a blank project made by the local Expert, small synthetic records, one source property changed per variant, compiled offline, runtime compared |
| [catalogue/](catalogue/) | Version-aware catalogue of the standard Expert dependencies (logic modules, designs, QuadClient packages, Expert 4.0–4.13), by fingerprint; classifies what an input needs and gives the checklist of source files. Metadata only; it never changes what is generated |
| [benchmark.py](benchmark.py) | Blind offline round trip on real third-party projects: the original HS3 is kept as an independent reference that the generator never sees; sanitized results only. See [BENCHMARK.md](BENCHMARK.md) |

Evidence levels, from strong to weak: `compiler_confirmed` (a controlled compilation changed exactly this), `round_trip_confirmed` (a whole project recompiled to its reference), `observed` (seen in compilations, not isolated) and `hypothesis` (proposed, not tested). An observed correlation is never reported as a confirmed mapping. A rule's status changes only by a code change that cites its evidence.

**Version detection is binding.** The profile is chosen from the detected firmware and record layout. A version without a profile stops the generator with a *research case* (exit 3): a report of what was detected, which families are present and what would be needed. `--allow-unverified-version` applies the 4.4 rules anyway, marks every rule `hypothesis` and keeps the research case in the report.

**Coverage.** The report states per runtime family whether it is reconstructed, regenerated by Expert, partly regenerated or left out, which rules were used and the weakest evidence among them. Records of families not modelled keep their raw lines, a catalogue meaning, the impact of leaving them out (none / setting / function / unknown) and the object IDs they appear to refer to.

**Stages.** `generated`, `expert_checked`, `compiled`, `structurally_audited`, `functionally_verified`. A successful compilation says nothing about functional equivalence; `functionally_verified` needs evidence from the owner's own test of the installation.

```
python3 reconstruct.py INPUT --reference ORIGINAL --expert EXPERT --out PROJECTS/ --work WORK [--accept accepted.txt]
python3 reconstruct.py --resume --work WORK --hst SAVED.hst --checked              # after the steps in Expert
python3 reconstruct.py INPUT ... --mode wine --home ENV                           # Expert under Wine does them
python3 reconstruct.py INPUT ... --stop-after STAGE                               # stop after one stage (see --help)
python3 experiments.py list
python3 experiments.py run datatypes --blank BLANK.hs3 --home ENV      # offline, local Expert; --only VARIANT, --version 4.4
python3 experiments.py evidence
```

Experiment bases get a documentation IP address (RFC 5737) because Expert refuses to export a project without one. Stored results (`experiments/results/`) hold only the synthetic records written by `experiments.py` and the runtime fields they became; no vendor or installation data. `learn_mapping.py` proposes candidate rules from one project and its export; an experiment decides them.

### What the tools automate from a manual reconstruction

The first reconstruction was done by hand, version by version. Each step of that work maps to a part of the tools:

| Manual step | Automated by |
| --- | --- |
| Read the compiled program from the HomeServer, read-only | [01-extraction](../01-extraction) |
| Decode PRG.DAT into records and a JSON projection | [02-decoding](../02-decoding) |
| Write HS3 files that Expert accepts (CRLF, body checksum) | `hs3_source.py` |
| Object fields, flags, remanent keys, gateway use | generator, audited field by field |
| Aliases (runtime 4002 ← source 11004) | generator |
| Map system objects to the template's native ones instead of duplicating them | generator, using a blank Expert project |
| Logic on generated worksheets, constants and commands | generator |
| Gateway (8180 ← 10044), network requests, settings, users | generator |
| Objects and logic that QuadConfig generates itself, such as RGBW modules | not written as logic; QuadConfig regenerates them from the rebuilt QuadClient project |
| QuadClient template parameters (`par_*`) | `quad_project.py` |
| Required template slots whose object is not compiled | neutral placeholder objects, listed in the report |
| Symbol package 0-0.hsm with an unescaped `&` (Addon Import dialog) | repaired in each generated project's copy (`quad_project.repair_packages`); `expert_env.py` stops with an explanation if the dialog still appears |
| Missing .NET 3.5 for QuadConfig | wine-mono on Linux ([expert_env.py](expert_env.py)); Windows: [WINDOWS-COMPILER.md](../04-validation/WINDOWS-COMPILER.md) |
| Compile with the real Expert and compare with PRG.DAT | `expert_env.py check/export` and [hst_audit.py](../04-validation/hst_audit.py) |
| Compare with an independent runtime reference (debug list) | not automated yet: compare the debug list's Stammdaten counts by hand |

### Second route: PRG.DAT → HST → HS3: [prg_to_hst.py](prg_to_hst.py)

`prg_to_hst.py` packs the runtime records and files in the HST container that Expert writes on export. The HST can be audited like an Expert export and passed to `prg_to_hs3.py` as input. It is a cross-check that the steps work in every direction:

```
python3 prg_to_hst.py DECODED/ -o NAME.hst --expert "<experte.exe or Expert home>"   # --version: Expert profile, default detected
python3 ../04-validation/hst_audit.py NAME.hst PRG.DAT     # 0 differences expected
python3 prg_to_hs3.py NAME.hst ...                         # as above
python3 prg_to_hst.py --self-test
```

- The HST signature (`CODE` in info.dat) needs the local experte.exe. Without it, use `--unsigned`: our tools read the file, but Expert or HS transfer may refuse it.
- A PRG.DAT keeps file names in upper case only. Member names are written in lower case.
- Nothing is uploaded; the file is written locally only.

Measured on a real PRG.DAT:
- PRG.DAT → HST: no differences in the audit;
- 791 of 794 members are identical to Expert's own export of the generated project;
- the HS3 generated from that HST is identical to the one generated from the PRG.DAT, apart from project name and ID;
- Expert's check of that HS3 reports 0 errors;
- its export shows the same four known differences from the PRG.DAT as the direct route.

### Logic modules and Expert versions: [logic_library.py](logic_library.py)

Expert's logic is a node graph: module instances with linked inputs and outputs. The generator rebuilds the instances and their links generically; the modules themselves are text definitions that Expert copies into the program download (records 5001–5012) for every module a project uses:
- built-in modules (`dat/logik.dat`) unchanged;
- HSL modules (`logic/<id>_<name>.hsl`, or `hs_logic/` of a project) with the module ID inserted after the record code and comments removed;
- every row re-emitted with a fixed number of fields (5001: 7, 5002: 4, 5003: 5, 5004: 6, 5012: 10, code and ID included).

`logic_library.py` indexes the modules of the local Expert installation and compares every module definition in a program download with it:

```
python3 logic_library.py --expert "<Expert program folder>" --check DECODED/ [--cache FILE]
python3 logic_library.py --self-test
```

| State | Meaning | What the generator does |
|---|---|---|
| built-in / installed | same definition as this Expert installation | nothing |
| generated | used only by logic QuadConfig generates itself (runtime IDs from 1,000,000,000) | nothing: QuadConfig writes it again on every compile |
| differs | same module ID, other definition: typically another Expert version | reports it; Expert would compile its own version. Use the version `versions.py` names |
| missing | a custom module that is not installed | rebuilds `hs_logic/<id>_Recovered_<id>.hsl` from the definition (module name and input/output names are not in a program download); reported as a `candidate` until a controlled recompilation confirms it |

The index holds vendor content: it is built from the user's own installation at run time and the optional cache stays local; it is never part of this repository.

Only Expert 4.4 is verified. `versions.py` names the version a project needs. `expert_env.py setup --installer` installs another version from an installer you download from Gira yourself. Checks and record mappings for that version are unverified. Expert 4.13 runs this way: its HSTs (a flat archive instead of a nested `hs.dat`) are read, and its export uses the page "Über USB-Speicher" with "Als Datei:". Its QuadClient part compiles under Wine: for Expert 4.13 and later, setup, check and export first fix two gaps of wine-mono (see the Wine section above). With Expert 4.13 (its sample project, or `--base`/`--blank` pointing to `.hs4` files) the generator writes a signed `.hs4` project; Expert 4.13 accepted the rebuilt vendor sample with 0 errors. Lists, logic and visualisation still use the 4.4 mappings. The `.hs4` format itself lives in step 06 ([hs4_source.py](../06-conversion/hs4_source.py)). To convert an existing or rebuilt Expert 4.x project (`.hs3`) to Expert 4.13, use [step 06](../06-conversion/).

Research: [editable format notes](FORMAT-NOTES.md), [QuadConfig template metadata](QUADCONFIG-TEMPLATES.md) and [QuadClient as a semantic reconstruction source](SEMANTICS.md).
