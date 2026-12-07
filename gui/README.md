# Gira HomeServer Recovery window

[Back to project overview](../README.md)

One window with a numbered tab for every step of the toolkit:

1. **Extract** ([step 01](../01-extraction/));
2. **Decode** ([step 02](../02-decoding/));
3. **Reconstruct** ([step 03](../03-reconstruction/));
4. **Compare** ([step 04](../04-validation/));
5. **Upload**, experimental ([step 05](../05-transfer/));
6. **Convert HS3 → HS4**: an Expert 4.x project to Expert 4.13 ([step 06](../06-conversion/)).

The window is optional. Every step keeps its own `.bat` launcher and `.py` script, and they work exactly as before.

The window has no logic of its own. Tabs 2, 3, 4 and 6 and **Check HST (offline)** run the same command lines that the step READMEs describe, and show their output ([gui_core.py](gui_core.py) builds the commands). Tabs 1 and 5 call the same functions as the console tools, with the same checks. Only tabs 1 and 5 contact a HomeServer, and only after you type the confirmation.

## Start

- **Windows:** double-click [Gira-Recovery.bat](../Gira-Recovery.bat) in the repository folder.
- **Elsewhere:** `python3 gui/recovery_gui.py`.

It needs Python 3.8 or newer with tkinter. The installer from python.org includes tkinter; on Linux, install `python3-tk`.

## Tabs

| Tab | You choose | It runs |
| --- | --- | --- |
| **1 · Extract** | the HomeServer's IP address (RFC 1918 private only), Expert port, username and password; the folder for the download | the read-only request of step 01. **Read PRG.DAT** asks you to type `PRG` before anything is sent. The download goes into a new `HS-Recovery-<time>` folder. After a successful read, tab 2 is filled in with the downloaded PRG.DAT. |
| **2 · Decode** | the PRG.DAT (filled in after tab 1); the folder to save in (filled in as the PRG.DAT's folder) | `prg_decode.py --auto-in`. **Convert** makes a new `PRG-Decode-<time>` folder with `projection.json`, `records.txt` and `files\`, and fills in its `projection.json` on tab 3. |
| **3 · Reconstruct** | the decoded JSON from tab 2 (a PRG.DAT or HST also works); the Expert folder, any version (Expert can be downloaded from the Gira website); optionally one **supplied files** folder; where to save the project (Expert's Projekte folder); the project name; what to do when something is missing | `reconstruct.py`. No template project is needed: step 03 takes Gira's sample project from the Expert folder. **1. Generate project** writes the project and stops: then check and export it in Expert. **2. Audit saved HST…** audits the file you saved. |
| **4 · Compare** | the exported HST and the reference (PRG.DAT or HST) | `hst_audit.py --strict`. When the two files come from different Expert versions (firmware 145 and 207), it compares by source object ID (`--migration`). The report is written next to the export, under a new name. |
| **5 · Upload** | the HST; the Expert folder (optional, empty at the start; with it the signature is checked too); the HomeServer's address, port, username and password; the backup folder | **Check HST (offline)** only checks the file and sends nothing. **Back up and upload…** first saves a backup of the project on the HomeServer in a new `HS-Upload-<time>` folder. Only then does it ask you to type `UPLOAD`; anything else stops with nothing uploaded. Experimental: for production transfers use Gira's own software. |
| **6 · Convert HS3 → HS4** | the `.hs3` of an older Expert 4.x; a blank project saved by Expert 4.13; the output folder | `hs3_to_hs4.py`. The rules were measured on Expert 4.4 projects; other 4.x versions are converted with a note in the report. An `.hs4` is not converted: open it in Expert 4.13 directly. Optionally adds the QuadClient templates and plug-ins that Expert 4.13 lacks. It only adds, never replaces, and the option is off by default. |

**Project panel.** As soon as a PRG.DAT (tab 2) or decoded JSON (tab 3) is chosen, the panel on the right shows what it contains: integrity check, compile date, firmware, the Expert version it needs (with a link to Gira's download page), and counts of objects, logic modules and blocks, HomeServer users, QuadClient functions and rooms, and embedded files. Counts only; no names or passwords. When that Expert version is installed, tab 3 picks its folder and its Projekte folder, unless you chose others yourself. Under the Expert folder, the window names the version it found there and warns when the project needs another one.

**What the project needs.** The **ⓘ** button on the **Supplied files** row lists what the program needs from outside: logic modules (by number), designs, QuadClient templates, plug-ins and symbols. For each it says whether it was found in Expert or in your supplied files folder, or is missing, and where to put a missing one. It only reads; nothing is written.

**ⓘ buttons.** Every field has a **ⓘ** button that explains it in a short pop-up.

**Optional fields.** Fields that may stay empty say *(optional)* in their label and are empty when the window opens: the supplied files folder (tab 3), the Expert folder (tab 5) and the QuadClient option (tab 6). All other fields are needed; where a sensible value exists (the port 8000, the folders to save in, Expert's Projekte folder), it is filled in for you and you can change it. The line under the progress bar says this when the window opens.

**Password.** The password field shows dots. Its contents are taken and the field is cleared when a run starts. The password is not saved, logged or passed on a command line, and it is not written to the report.

**Supplied files.** Instead of choosing every HSL file or design, put everything you supply in one folder, in these subfolders:
- `hsl\`;
- `designs\`;
- `quadclient\templates\`, `quadclient\plugins\`, `quadclient\symbols\`.

The first run creates them. Left empty, the folder `dependencies` in the work folder next to the input is used. **Open** shows the folder. Step 03 uses what it finds there. Only what is still missing is rebuilt from the input, or the run stops, as you choose ([Dependencies](../03-reconstruction/README.md#dependencies-what-the-input-needs-dependenciespy)).

While a tool runs, the bar moves and **Stop** ends it. Stop is not available during a transfer with a HomeServer (tabs 1 and 5), so that a transfer is never cut off halfway. The window asks before it closes during one. The line under the bar explains the exit code in plain words.

## Tests

`python3 gui/recovery_gui.py --self-test`, or `Gira-Recovery.bat --self-test`, runs the tests without opening a window. They cover the command lines, the default folders, version detection, the project summary and the dependency list of a synthetic program, the texts of the ⓘ buttons, password handling and the exit-code texts. They contact no HomeServer. The transfer functions of tabs 1 and 5 are tested in steps 01 and 05 against a simulated HomeServer. They are part of `tests/run_all.py`; the Windows launcher check runs them through the `.bat`.
