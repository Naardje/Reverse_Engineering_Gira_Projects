# Gira HomeServer Recovery window

[Back to project overview](../README.md)

The window has two parts:

- **Guided recovery** leads you through the whole recovery, one step at a time, in one recovery folder. You do not need to know the PRG.DAT, HST, HS3 or HS4 formats. Start here.
- **Advanced tools** has a numbered tab for every step of the toolkit:
  1. **Extract** ([step 01](../01-extraction/));
  2. **Decode** ([step 02](../02-decoding/));
  3. **Reconstruct** ([step 03](../03-reconstruction/));
  4. **Compare** ([step 04](../04-validation/));
  5. **Upload**, experimental ([step 05](../05-transfer/));
  6. **Convert HS3 → HS4**: an Expert 4.x project to Expert 4.13 ([step 06](../06-conversion/)).

Both stay available: switch between them with the two tabs at the top. The window opens on the page you used last.

The window is optional. Every step keeps its own `.bat` launcher and `.py` script, and they work exactly as before.

**Look.** The window uses the Sun Valley theme (the look of Windows 11), shipped with the tools in [third_party/sv_ttk](third_party/sv_ttk) (sv-ttk 2.6.1, MIT licence, [LICENSE](third_party/sv_ttk/LICENSE)); nothing needs to be installed. Each tab's main button is blue. With Python 3.8, or if the theme cannot be loaded, the window uses the standard look and works the same.

The window has no recovery logic of its own. The guided recovery and tabs 2, 3, 4 and 6 run the same command lines that the step READMEs describe, and show what they report ([gui_core.py](gui_core.py) builds the commands, [workspace.py](workspace.py) decides which step comes next). Tabs 1 and 5 call the same functions as the console tools, with the same checks. Only tabs 1 and 5 contact a HomeServer, and only after you type the confirmation.

## Everything in one folder next to the tools

Everything the window makes is kept in one folder, `Data`, in the folder where the tools are (where you unpacked the ZIP of this repository). Nothing goes to Documents or elsewhere, unless you choose another folder yourself:

| Folder | What is in it |
| --- | --- |
| `Data\Recoveries` | one folder per guided recovery (`Recovery-<date-time>`) |
| `Data\Downloads` | the PRG.DAT downloads of tab 1 (`HS-Recovery-<date-time>`) |
| `Data\Decoded` | decoded programs of tab 2 for a PRG.DAT from elsewhere; a PRG.DAT already in `Data` is decoded next to itself |
| `Data\Projects` | one folder per project: `<name> HS3` for a project rebuilt in tab 3 or the guided recovery (`<name> HS4` when rebuilt with Expert 4.12 or later), `<name> HS4` for one converted in tab 6; open them in Expert with *File → Open* |
| `Data\Backups` | the backups tab 5 makes before an upload (`HS-Upload-<date-time>`) |
| `Data\Expert` | Expert installers unpacked with **From installer…** (`4.4`, `4.13`: one short folder per version) |
| `Data\window-settings.json` | the last recovery folder and page |

The folders are made when first used. `Data` holds your project and Gira's files: it is never put in git (`.gitignore`). To move everything, move the whole tool folder. Keep that folder's path short (for example not deep inside Downloads): Windows limits paths to 260 characters, and the unpacked Expert holds paths of up to about 125 characters itself.

## Guided recovery

Click **New recovery…** and choose where to keep the recovery folder (suggested: `Data\Recoveries` next to the tools). The window then shows six steps on the left and, on the right, the **next step** in plain words with the buttons for it:

| Step | What happens | Who does it |
| --- | --- | --- |
| 1 Program download | **Use a PRG.DAT I have…** copies it into the recovery folder (the original is only read), or **Read it from the HomeServer…** opens tab 1, whose download goes into the recovery folder. An HST saved by Expert also works. | you choose |
| 2 Decode | step 02 turns the PRG.DAT into readable data | the window |
| 3 What the project needs | a checklist of logic modules, designs and QuadClient parts: **available**, **missing**, **different version** or **not checked**, each with why it is needed and where to put it | the window; you supply missing files |
| 4 Rebuild | step 03 writes the editable project into `Data\Projects\<name> HS3` | the window |
| 5 Check in Expert, save, audit | you open the project in Expert, click *Check* (*Prüfen*), save it with *Transfer → Save in file* (*Übertragen → In Datei speichern*); **Audit saved HST…** compares that file with the original | you in Expert, then the window |
| 6 Test on the HomeServer | you transfer the project with Gira's software and test the installation; **Record the test…** writes what you tested in the report | you |

**The recovery folder** keeps everything together, in numbered folders: `1-download` (the original download), `2-decoded`, `3-supplied-files` (the files you supply), `4-work` (one `run-N` folder per rebuild), `5-expert-exports` (the HST files you save in Expert) and `6-reports`. `workspace.json` remembers which steps are done. Nothing in it is ever overwritten.

**Close and continue later.** The window reopens the last recovery folder when it starts; **Continue a recovery…** opens another one. Steps that are done are not repeated.

**When an input changes, the steps after it run again.** For every step, the window remembers fingerprints of what it used: the PRG.DAT, the Expert folder and version, the files in `3-supplied-files`, the project name and folder, the saved HST. When one of them changes, that step shows **input changed: run again** and every step after it waits. A step whose inputs did not change keeps its result.

**Best Expert version.** The window recommends the Expert version that ships the most of the project's logic modules and QuadClient templates. Parts of other versions are listed under it (*Additional from Expert 4.13: …*), and the checklist names their version in the column *Since Expert*.

**Missing parts.** The checklist has **Open folder** (the folder of the selected line), **Add files…** (copies the files into the folder of the selected line; `.hsl` files go to `hsl` by themselves), **Check again**, and a double-click shows the details of a line. The rebuild stops before anything is written while something is missing.

**Experimental rebuild.** Only when the original files cannot be found: **Experimental rebuild…** explains what it does (a logic module rebuilt from the copy compiled into the PRG.DAT is not the original file; what cannot be rebuilt is left out) and is used only after you answer *Yes*. It is never chosen by default. The choice holds only for the list you saw: when the list changes, you are asked again.

**What has been shown.** Five separate lines, each with an ⓘ that says what it does and does not mean:
1. **Download intact**: the PRG.DAT passed its own checksums;
2. **Project rebuilt**: step 03 wrote the project (not yet checked by Gira's software);
3. **Accepted by Gira Expert**: Expert's Check reported no errors and Expert saved the HST;
4. **Same structure as the original**: the audit found no unexplained differences between that HST and the PRG.DAT;
5. **Tested on the HomeServer**: you confirmed it after your own test; no tool can.

Only when the first four are green does the window say the project is ready for transfer, and then with Gira's own software (HS/FS Expert or HS Transfer). When the audit finds differences, it says **do not transfer**. The experimental upload (tab 5) is not part of the guided recovery.

**Messages.** The line under the progress bar says what the result means; for known problems a second line says what to do. The tools' own output is behind **Show details**.

## Start

- **Windows:** double-click [Gira-Recovery.bat](../Gira-Recovery.bat) in the repository folder.
- **Elsewhere:** `python3 gui/recovery_gui.py`.

It needs Python 3.8 or newer with tkinter. The installer from python.org includes tkinter; on Linux, install `python3-tk`.

## Advanced tools

| Tab | You choose | It runs |
| --- | --- | --- |
| **1 · Extract** | the HomeServer's IP address (RFC 1918 private only; tick **through a tunnel on this computer** to also accept `127.0.0.1` for an SSH port forward, off at every start), Expert port, username and password; the folder for the download | the read-only request of step 01. **Read PRG.DAT** asks you to type `PRG` before anything is sent. The download goes into a new `HS-Recovery-<time>` folder. After a successful read, tab 2 is filled in with the downloaded PRG.DAT. |
| **2 · Decode** | the PRG.DAT (filled in after tab 1); the folder to save in (filled in as the PRG.DAT's folder) | `prg_decode.py --auto-in`. **Decode** makes a new `PRG-Decode-<time>` folder with `projection.json`, `records.txt` and `files\`, and fills in its `projection.json` and the PRG.DAT you decoded on tab 3 (and that PRG.DAT on tab 4). |
| **3 · Reconstruct** | the decoded JSON from tab 2 (a PRG.DAT or HST also works); the original PRG.DAT (filled in after **Decode** in tab 2, or found by its checksum when it is next to the decoded folder); the Expert folder, any version (Expert can be downloaded from the Gira website; **From installer…** takes that download, see below); optionally one **supplied files** folder; where to save the project (`Data\Projects` by default); the project name (letters, digits, `-` and `_`, at most 40; a space, a dot or another character becomes `_` as you type); what to do when something is missing (**stop** by default; the **experimental rebuild** only after you confirm its explanation) | `reconstruct.py`. No template project is needed: step 03 takes Gira's sample project from the Expert folder. The saved HST is audited against the original PRG.DAT of the field above. **1. Generate project** writes the project and stops: then check and export it in Expert. When it stops at the dependency check, a window lists each part that is missing or in another version in the Expert you chose, with the versions, and what you can do. **2. Audit saved HST…** audits the file you saved. |
| **4 · Compare** | the exported HST and the reference (PRG.DAT or HST); both filled in from tab 3 (the original PRG.DAT, and the HST chosen with **2. Audit saved HST…**) | `hst_audit.py --strict`. When the two files come from different Expert versions (firmware 145 and 207), it compares by source object ID (`--migration`). The report is written next to the export, under a new name. |
| **5 · Upload** | the HST; the Expert folder (optional, empty at the start; with it the signature is checked too); the HomeServer's address (with the same tunnel tick box as tab 1), port, username and password; the backup folder | **Check HST (offline)** only checks the file and sends nothing. **Back up and upload…** first saves a backup of the project on the HomeServer in a new `HS-Upload-<time>` folder. Only then does it ask you to type `UPLOAD`; anything else stops with nothing uploaded. An HST that did not pass the audit of the open recovery is marked in red, and uploading it asks you first. Experimental: for production transfers use Gira's own software. |
| **6 · Convert HS3 → HS4** | the `.hs3` of an older Expert 4.x (filled in after tab 3 generates one); optionally a blank project saved by Expert 4.13 (empty: the built-in Expert 4.13 defaults); the output folder | `hs3_to_hs4.py`. The rules were measured on Expert 4.4 projects; other 4.x versions are converted with a note in the report. An `.hs4` is not converted: open it in Expert 4.13 directly. Optionally adds the QuadClient templates and plug-ins the project uses that Expert 4.13 lacks. It only adds, never replaces, and the option is off by default. The optional field *Expert 4.13 folder* takes a program folder, with **Browse…** or **From installer…** as in tab 3; an installed or unpacked Expert 4.13 is filled in. With it, the update check compares the logic modules link by link, and the converted project gets Expert 4.13's logic modules when every block keeps its links. |

**From installer…** (next to the Expert folder, in tab 3 and in the guided recovery's settings) takes the Expert download from the Gira website, the ZIP (`gira_Experte_Setup_v4.4.0.zip`, for example) or the setup `.exe` in it, and unpacks it with 7-Zip into `Data\Expert\<version>` (for example `Data\Expert\4.4`) next to the tools, about a minute. The installer is never run and nothing is installed. That folder is then filled in: its sample project, logic modules (`dat/logik.dat` and the bundled `.hsl` files), designs and QuadClient files are used like those of an installed Expert. To open, check and save the project, Expert also needs its library where Gira's installer puts it, outside its own folder: the logic modules, QuadClient templates and plug-ins and help in `Public Documents\Gira\HS+FS Experte <version>`, its settings in `AppData\Roaming\Gira`. Expert only looks there; without it Expert reports missing logic modules and QC Config cannot open the project. After unpacking, and before generating or converting with an unpacked Expert whose library is not there yet, the window offers to copy it. It only adds files and never replaces one; these are the only files the tool writes outside `Data`. Needs 7-Zip (free, 7-zip.org); without it the window says so. The unpacked files are Gira's: keep them on your computer.

**Where Expert keeps what.** Gira's installer spreads Expert over four places. With an installed Expert this happens unnoticed. With an unpacked one, the window copies the library and the settings to their places (after you agree):

| Folder | What is in it | With an unpacked Expert |
| --- | --- | --- |
| `C:\Program Files (x86)\Gira\…`, or `Data\Expert\<version>` next to the tools | the program itself | stays in `Data\Expert\<version>` |
| `C:\Users\Public\Documents\Gira\HS+FS Experte <version>` (in Explorer: *Public Documents*, shared by all users) | the library: logic modules (`logic`), QuadClient templates and plug-ins (`quad`), help, templates | copied from `$DOCUMENTS\Gira\HS+FS Experte <version>` in the unpacked folder |
| `Documents\Gira\HS+FS Experte <version>` (your own Documents, also when it is in OneDrive) | your own files: `Projekte`, `Backups`, `Vorlagen` | made by Expert itself |
| `C:\Users\<you>\AppData\Roaming\Gira\HS+FS Experte <version>` | your settings (`experte.dat`, layouts) | copied from `$APPDATA\Gira\HS+FS Experte <version>` |

Note the folder `Documents` in the Public path: `C:\Users\Public\Gira` is not looked at. Without the library in Public Documents, Expert reports *Definition for the logic module is missing in 'logic' directory*, and QC Config may not open the project. To copy it by hand, copy the folder `HS+FS Experte <version>` from `Data\Expert\<version>\$DOCUMENTS\Gira` into `C:\Users\Public\Documents\Gira`.

**Project panel.** As soon as a PRG.DAT (tab 2) or decoded JSON (tab 3) is chosen, the panel on the right of the advanced tools shows what it contains: integrity check, compile date, firmware, the Expert version it needs (with a link to Gira's download page), a *Recommended use* line with the best Expert version and, under it, the parts of other versions ([details](../03-reconstruction/catalogue/README.md#modules-of-a-later-expert-version)), and counts of objects, logic modules and blocks, HomeServer users, QuadClient functions and rooms, and embedded files. Counts only; no names or passwords. When you choose another file while one is still being read, the panel shows the file chosen last. When that Expert version is installed or unpacked in `Data\Expert`, tab 3 picks its folder, unless you chose another one yourself. Under the Expert folder, the window names the version it found there and warns when the project needs another one.

**What the project needs.** The **ⓘ** button on the **Supplied files** row lists what the program needs from outside: logic modules (by number), designs, QuadClient templates, plug-ins and symbols. For each it says whether it was found in Expert or in your supplied files folder, or is missing, and where to put a missing one. It only reads; nothing is written.

**ⓘ buttons.** Every field has a **ⓘ** button that explains it in a short pop-up.

**Optional fields.** Fields that may stay empty say *(optional)* in their label and are empty when the window opens: the supplied files folder (tab 3), the Expert folder (tab 5), and the Expert 4.13 folder, the blank 4.13 project and the QuadClient option (tab 6). Without a blank project, step 06 uses the values of a blank Expert 4.13 project it carries itself. The original PRG.DAT in tab 3 is filled in for you after **Decode** in tab 2, or when it is found next to the decoded program, and tab 4 is filled in from tab 3. All other fields are needed; where a sensible value exists (the port 8000, the folders to save in, all in `Data` next to the tools), it is filled in for you and you can change it. The line under the progress bar says this when the window opens.

**Password.** The password field shows dots. Its contents are taken and the field is cleared when a run starts. The password is not saved, logged or passed on a command line, and it is not written to the report.

**Supplied files.** Instead of choosing every HSL file or design, put everything you supply in one folder, in these subfolders:
- `hsl\`;
- `designs\`;
- `quadclient\templates\`, `quadclient\plugins\`, `quadclient\symbols\`.

The first run creates them. Left empty, the folder `dependencies` in the work folder next to the input is used. **Open** shows the folder. Step 03 uses what it finds there. While something is still missing, the run stops before anything is written, unless you chose the experimental rebuild ([Dependencies](../03-reconstruction/README.md#dependencies-what-the-input-needs-dependenciespy)).

While a tool runs, the bar moves and **Stop** ends it; a stopped step is never counted as done. Stop is not available during a transfer with a HomeServer (tabs 1 and 5), so that a transfer is never cut off halfway. The window asks before it closes during one. The line under the bar explains the result in plain words, a second line says what to do about known problems, and **Show details** shows the tools' own output.

**Expert and Documents.** The window finds Expert in Program Files by `experte.exe` and reads its version from the program itself, so a renamed folder is still recognised. Expert versions unpacked into `Data\Expert` are found too (an installed one comes first). Expert 4.13's QuadClient folder (tab 6) is looked for where Windows says Public Documents is. On macOS, **Open** uses the Finder.

## Tests

- `python3 gui/recovery_gui.py --self-test` (or `Gira-Recovery.bat --self-test`): the command lines, default folders, Expert version from `experte.exe`, Documents moved to OneDrive, firmware of a PRG.DAT for the migration compare, the project summary and dependency list of a synthetic program, the explanations of known messages, the texts of the ⓘ buttons, password handling and the exit-code texts. No window is opened.
- `python3 gui/workspace.py --self-test`: the guided recovery without a window: a changed PRG.DAT, Expert folder, supplied file or HST makes the steps after it outdated; missing parts and the informed choice; stopped and cancelled steps; closing and reopening the recovery folder; the five levels and when a project counts as ready for transfer. Decoding and recording the test run the real tools; the two steps that need Gira Expert are replaced by a stand-in that writes the same report stages.
- `python3 gui/gui_tests.py --self-test`: the window itself, driven through its buttons with the dialogs answered by the test: a new recovery, decoding, the checklist, the experimental rebuild declined and chosen, a failing rebuild with its explanation, Stop, a changed input, the panel with two files chosen quickly, the upload warning, and reopening the window. Needs a screen; without one it is skipped and says so.

They contact no HomeServer and use synthetic data only. The transfer functions of tabs 1 and 5 are tested in steps 01 and 05 against a simulated HomeServer. All three are part of `tests/run_all.py`; the Windows launcher check runs the first through the `.bat`.
