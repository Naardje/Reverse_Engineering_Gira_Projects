# Audit of tool 03: how generic is the conversion?

Question: how generically does step 03 turn a compiled program download (PRG.DAT or HST) into an editable Expert project, for any installation and not just for the projects it was developed on?

Only counts, record codes and categories are published here. No installation data appears in this document.

## Method

- **Every input that compiles locally went through the complete workflow:** generate, Expert check, compile and export, then the step 04 audit against the original. Each Expert step stayed under 2 minutes.
- **Two measures are kept apart:**
  - *coverage*: the record families that the generator handles (`report.json`, `coverage`);
  - *equality*: the record lines and objects that equal the original after recompilation (`audit.json`).
- **The code was read for hard limits:** refusals, research cases, "only when" assumptions, and what the template contributes unchanged.
- **The mapping registry was read for its evidence:** `mapping_profiles.py --markdown` gives the status of every rule and its experiment results.

## Inputs

| Input | Independent of the development? | Notes |
| --- | --- | --- |
| A real installation (decoded PRG.DAT and two HST round trips of it) | partly: the generator was developed on it | one project, three input forms |
| The vendor sample project of Expert 4.4 | no: the template comes from the same installation | the largest feature mix |
| Demo project A (published by the vendor) | yes | first run after the needs list; uses a design that Expert 4.4 does not install |
| Demo project B (published by the vendor) | yes | the original does not compile in Expert 4.4 (QuadClient configuration error): research case |
| Demo project C (public vendor download, made with Expert 4.7) | yes | three blank settings filled so that the original compiles; no visualisation design |

So four distinct projects compile, and two of them are fully independent. That is the main limit of every statement below.

## Results

| Input | Expert check | Objects equal | Record families equal | Open audit findings |
| --- | --- | --- | --- | --- |
| Real installation | 0 errors | all (3 placeholders added on purpose) | all but 2 (8013, compile time stamp) | 3 + 1 unjudged |
| Vendor sample | 0 errors | all | 64 of 72 | 8 |
| Demo project A, HST only | 0 errors | all | 39 of 61 | 26 |
| Demo project A, design supplied | 0 errors | all | 52 of 61 | 14 (4 decoder notices on both sides) |
| Demo project C | 0 errors | all | all | 5 (1 archive member, 4 decoder notices on both sides) |

What remains open on each input:

- **Real installation.**
  - One user flag (8013 field 7). No known source field sets it; Expert sets it itself.
  - The QuadClient placeholder objects, which are intended.
  - Four logic instance keys (6001 field 3), which are an ordering value, reported and not judged.
  - The logic is isomorphic and the QuadClient object rights are equal.
- **Vendor sample.** The HomeServer menu visualisation (8014, 8017, 8020, 8022), the visualisation image elements (8037, 8038) and their images (8021).
- **Demo project A.**
  - **HST only.** The project's own design is not installed. The generator keeps the template design, so every design and visualisation family differs.
  - **Design supplied.** What is left is the visualisation elements (8037, 8038, 8022), the images (8021), the HomeServer menu (8020), two user fields, 8120 and the debug page setting (4049).
- **Demo project C.** One archive member differs.

## What is generic by construction

- **No project-specific code.** Every mapping is a rule in `mapping_profiles.py`, with its evidence and its status. 15 of the 37 rules are backed by controlled experiments (`experiments.py`); each experiment varies one source field and compiles it in Expert.
- **A version-independent intermediate model.** `project_model.py` is a version-independent model; the writer for Expert 4.4 builds the source records from it.
- **Unknown input is reported, not guessed.** A record family that is not catalogued, a command of an unknown kind, an unknown list entry or an unknown telegram part is listed in the report; the rest of the project is still built. Demo project A showed this: its new families appeared as findings, not as wrong records.
- **References are checked before writing.** Every source ID reference is checked (`recon_checks.validate_ids`). A project with a dangling reference is not written.
- **What is missing is asked for.** `--needs` lists the design and the logic modules that the installation lacks, and both can be supplied (`--design-dir`, `--hsl-dir`). Without them, a missing logic module is rebuilt from its compiled definition.

## Limits

1. **Expert version.** Only Expert 4.4 (firmware 145) has a verified profile. An input from another firmware is a research case: nothing is generated unless `--allow-unverified-version` is given, and then every rule counts as a hypothesis. Profiles for 4.12 and 4.13 do not exist yet.

   A first test with Expert 4.13 (firmware 207):
   - Its HSTs are read (new flat layout), its version is recognised, and the needs list works.
   - Rebuilding needs a 4.13 profile and a writer for its `.hs4` source format. Expert 4.4 cannot load modules that are newer than 4.4.
   - Follow-up: the `.hs4` writer exists (since moved to [step 06](../06-conversion/), which also converts 4.4 projects to 4.13). Objects, users and the design are mapped for 4.13, and the rebuilt vendor sample compiles in 4.13 with 0 errors (research log). The other changed layouts are still open.

   See the research log, "A newer Expert".
2. **Breadth of the corpus.** Each new independent project has shown new families. Demo project A brought five gaps at once:
   - system objects with group addresses;
   - internal objects with group addresses;
   - IP telegrams;
   - IP-telegram and list commands;
   - list entries in command form.

   Demo project C brought four more: a program without a design, a second internet access value, the object gateway's address entries and a user field. More projects are expected to bring more. Features never seen in any input are not rebuilt, only reported. Examples whose source families appear in no input: HomeServer-internal timers, and any family that neither the vendor sample nor the demo projects use.
3. **Features that are not rebuilt yet:**
   - the HomeServer menu visualisation (source 12001/12101, runtime 8014/8017/8020/8022);
   - image elements on QuadClient visualisation pages (8037);
   - a design that is neither installed nor supplied.
4. **Settings that keep the template value.** Seven runtime families have no known source mapping: 4049, 4070, 8059, 8062, 8120, 8160 and 8301. For each, the template's value is kept and the audit shows whether it equals the original. The same goes for template source records with no known runtime counterpart (for example 16512, 16600, 16602, 26101, 10048).
5. **Information the runtime does not hold.** These come out neutral and are not recovered:
   - the names of objects, worksheets, pages and archives;
   - comments;
   - the worksheet layout;
   - the design images that the project did not use;
   - the editor names of a custom logic module.

   The QuadClient project is rebuilt only when the input contains it.
6. **Structural assumptions:**
   - runtime object IDs must be 1..N, or generation stops;
   - the status list is rebuilt only when input and template both have exactly one;
   - two values of the internet access mode are known;
   - a logic module rebuilt from its compiled definition is a hypothesis until Expert compiles it back to the same rows.
7. **Template dependency.** The generator needs two projects that the user makes with the same Expert:
   - a template project from the vendor sample;
   - a blank project.

   Content families of the template are removed first and settings are patched in place.

## Fixed during this audit

- **Template content cleanup.** The IP telegram families (22000, 22004, 22500, 22501) were rebuilt from the input but not removed from the template first. A template holding IP telegrams would have kept them next to the rebuilt ones. They are now removed with the other content families.
- **Invariant test.** A new self-test checks that every content family a mapping rule writes is removed from the template first.

## Fixed after this audit (demo project C)

- A program without a design no longer gets the template design.
- Internet access value 5 ↔ 7.
- Object gateway address entries.
- User field 8005.24 ↔ 13001.21.

## Verdict

For a program compiled by Expert 4.4 that uses objects, logic with installed or supplied modules, lists, archives, the status list, cameras, diagrams, command lists, IP telegrams, IP requests, users and settings, plus a QuadClient visualisation on an installed or supplied design, the conversion is effectively generic:
- Expert accepts the result without errors;
- objects and logic equal the original after recompilation;
- the open differences are known and listed.

It is not yet generic for:
- projects with a HomeServer menu visualisation or QuadClient image elements;
- a design that nobody supplies;
- programs from another Expert version;
- features that no corpus project has shown so far.

## Priorities

1. More independent projects in the local corpus: the cheapest way to find unknown families.
2. The QuadClient image elements (8037) and the HomeServer menu visualisation (the L2 steps still open).
3. A design rebuilt from the closest installed design plus the runtime values, when nobody supplies one.
4. The seven settings families without a source mapping (controlled experiments).
5. A profile for a second Expert version (4.12 or 4.13), measured with the same experiment library.
