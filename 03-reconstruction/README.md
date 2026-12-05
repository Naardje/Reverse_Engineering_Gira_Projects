# Step 03 — Editable project reconstruction

[Back to project overview](../README.md)

**Status: in progress (experimental). A compile environment and a generator from decoded runtime records to an Expert project are available; see the limits below.**

Goal: investigate whether decoded project data can be reconstructed as an editable HS3/HS4 engineering project. Missing information must be reported rather than silently invented. No claim of complete or compatible reconstruction is made.

## Compile environment (experimental): [expert_env.py](expert_env.py)

Runs the official Gira HS/FS Expert 4.4 with QuadConfig under Wine on Linux, without a Windows machine, so an HS3 project can be compiled to an HST file automatically.

```
python3 expert_env.py setup                        # asks for confirmation, downloads ~250 MB from Gira + wine-mono, verifies SHA-256
python3 expert_env.py new NAME --template muster   # new project from Gira's sample template (designs, QuadClient templates)
python3 expert_env.py export PROJECT.hs3 OUT.hst   # "Übertragen" → "In Datei speichern"; nothing is sent to a HomeServer
```

- Vendor files are downloaded from the vendors' sites at setup time and checked against fixed SHA-256 values; they are never stored in this repository.
- Wine must run with a minimal environment (large environment variables crash the 32-bit loader); the installer is unpacked with 7z and its Latin-1 file names converted to UTF-8, because the NSIS installer does not run silently under Wine.
- wine-mono provides the .NET runtime for QuadConfig. Without it Expert silently exports an HST without QuadClient files; with it the export contains them.
- The UI is driven with xdotool on a virtual display at fixed positions. It is tested only with the German Expert 4.4.0 and a 1280×1024 display.
- Verified: two independently set-up environments exported the same sample project; [hst_audit.py](../04-validation/hst_audit.py) found the logic isomorphic and only one archive member different.

## Generator (experimental): [prg_to_hs3.py](prg_to_hs3.py)

The basis is the output of step 02 (the `prg_decode.py --auto` folder with `records.txt` and `files/`). A PRG.DAT or an HST is also accepted as input. The original PRG.DAT is used only to validate the result (step 04).

```
python3 versions.py DECODED/                      # which Expert version compiled it, which one to use
python3 prg_to_hs3.py DECODED/ --base TEMPLATE.hs3 --blank BLANK.hs3 --expert "<Expert program folder>" \
        --out PROJECTS/ --name NAME --report report.json
python3 expert_env.py check PROJECTS/NAME.hs3       # Expert's own project check (0 errors expected)
python3 expert_env.py export PROJECTS/NAME.hs3 NAME.hst
python3 ../04-validation/hst_audit.py NAME.hst PRG.DAT
```

What is rebuilt from the runtime:
- objects (with value lists), lists, logic (blocks, connections, constants, commands);
- archives, message archives, the status list, network and settings records, IP requests and HomeServer users;
- the visualisation design (language detected from the design texts) and the QuadClient visualisation pages;
- the QuadConfig project, including users and templates.

Not yet rebuilt:
- HomeServer menu visualisation (8014/8017/8020), image elements on visu pages (8037) and element actions other than "go to page";
- cameras (1040), diagrams (8090–8094) and a few single settings records.

Everything left out, and every assumption made, is listed in the JSON report. Names that are not compiled (object, page and archive names) are replaced by neutral names.

Validation:
- On a real PRG.DAT, Expert's check reports no errors and the export is logic-isomorphic to the original.
- The vendor sample project, converted from its HST and exported again, matches its original in objects, lists, logic, archives and settings.

Only Expert 4.4 is verified. `versions.py` names the version a project needs. `expert_env.py setup --installer` installs another version from an installer you download from Gira yourself. Checks and record mappings for that version are unverified.

Research: [editable format notes](FORMAT-NOTES.md) and [QuadConfig template metadata](QUADCONFIG-TEMPLATES.md).
