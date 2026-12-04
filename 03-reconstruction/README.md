# Step 03 — Editable project reconstruction

[Back to project overview](../README.md)

**Status: in progress. A compile environment is available; the project generator is not yet published.**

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

Research: [editable format notes](FORMAT-NOTES.md) and [QuadConfig template metadata](QUADCONFIG-TEMPLATES.md).
