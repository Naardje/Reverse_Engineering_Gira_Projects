# Gira HomeServer Recovery window

[Back to project overview](../README.md)

One window with four tabs: **decode** ([step 02](../02-decoding/)), **reconstruct** ([step 03](../03-reconstruction/)), **convert 4.4 → 4.13** ([step 06](../06-conversion/)) and **compare** ([step 04](../04-validation/)).

Steps 01 and 05 are not in it. They talk to a HomeServer, keep their own launchers, and ask for every confirmation on purpose. Step 02 also keeps its launcher, `PRG-Decode.bat`.

The window runs the same command lines the step READMEs describe and shows their output. It has no logic of its own ([gui_core.py](gui_core.py) builds the commands). Nothing is sent to a HomeServer.

## Start

- **Windows:** double-click [Gira-Recovery.bat](../Gira-Recovery.bat) in the repository folder.
- **Elsewhere:** `python3 gui/recovery_gui.py`.

It needs Python 3.8 or newer with tkinter. The installer from python.org includes tkinter; on Linux, install `python3-tk`.

## Tabs

| Tab | You choose | It runs |
| --- | --- | --- |
| **Decode** | the PRG.DAT; where to save the JSON (filled in as `<name>-projection.json` next to it) | `prg_decode.py -o`. **Convert** writes the JSON, a new file only. |
| **Reconstruct** | the PRG.DAT or HST; a template project made in Expert from its vendor sample; the Expert folder (found in Program Files when installed); one **supplied files** folder; what to do when something is missing | `reconstruct.py`. **1. Generate project** writes the project and stops: then check and export it in Expert. **2. Audit saved HST…** audits the file you saved. |
| **Convert 4.4 → 4.13** | the `.hs3`; a blank project saved by Expert 4.13; the output folder | `hs3_to_hs4.py`. Optionally adds the QuadClient templates and plug-ins that Expert 4.13 lacks. It only adds, never replaces, and the option is off by default. |
| **Compare** | the exported HST and the reference (PRG.DAT or HST) | `hst_audit.py --strict`. When the two files come from different Expert versions (firmware 145 and 207), it compares by source object ID (`--migration`). The report is written next to the export, under a new name. |

**Supplied files.** Instead of choosing every HSL file or design, put everything you supply in one folder, in these subfolders:
- `hsl\`;
- `designs\`;
- `quadclient\templates\`, `quadclient\plugins\`, `quadclient\symbols\`.

The first run creates them. **Open** shows the folder. Step 03 uses what it finds there. Only what is still missing is rebuilt from the input, or the run stops, as you choose ([Dependencies](../03-reconstruction/README.md#dependencies-what-the-input-needs-dependenciespy)).

While a tool runs, the bar moves and **Stop** ends it. The line under the bar explains the exit code in plain words.

## Tests

`python3 gui/recovery_gui.py --self-test`, or `Gira-Recovery.bat --self-test`, runs the tests without opening a window. They cover the command lines, the default folders, version detection and the exit-code texts. They are part of `tests/run_all.py`; the Windows launcher check runs them through the `.bat`.
