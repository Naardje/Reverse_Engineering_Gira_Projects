# QuadClient as a semantic reconstruction source

[Back to step 03](README.md)

**Status: experimental, v0.1.0 ([quad_semantics.py](quad_semantics.py)). Measured on the vendor sample project, on synthetic fixtures and on the private reference installation. Expert checked and exported projects written with the new names ([Expert check](#expert-check-of-semantic-names)).**

A program download keeps no object names, worksheet names or folder structure. Its QuadClient configuration, however, is the engineer's own description of the building. The compiled `opt/quad/client/client_project.xml` still states:

- the floors and rooms, and how they are nested;
- every function (QuadClient "device"): its caption, template, subtemplate and parameter values;
- which communication object fills which slot of which function;
- where each function is placed: rooms and function lists;
- the objects that menu entries, the header, timers and plug-ins refer to.

The registers in `opt/quad/system/` (`TRANS_KO`, `USER_KO`, `TRANS_ARCH`, …) connect these references to runtime objects. The installed QuadConfig template library tells what each template, slot and parameter means:
- captions in the project language;
- slot types;
- parameter choices;
- which slots feed the logic QuadConfig generates.

The runtime records add datatypes, group addresses, aliases and the logic graph.

The earlier `quad_labels()` used one of these facts: "this tag fills slot X of the function with caption Y". `quad_semantics.py` joins all of them into one relationship graph. From that graph it proposes object names, object hierarchies and worksheet descriptions, and it investigates references that do not resolve. It needs no external KNX or ETS inventory.

## Evidence levels

Every relationship, name and worksheet description says how it is known:

| Evidence | Meaning | Example |
| --- | --- | --- |
| `observed` | Stated by the compiled program (runtime records, `client_project.xml`, registers, plug-in project files). Also: vendor metadata of the installed template or logic module, for an identifier that the compiled program names. | Object 57 fills slot `dim_val` of function 220 placed in room "Bedroom"; the installed template calls `dim_val` "Brightness value". |
| `derived` | Computed only from observed relationships. It assumes nothing about data that is not there. | The generated logic group 1000000001 implements function 220 because it reads and writes that function's slot objects. A worksheet title summarising the places of the observed names it uses. |
| `inferred` | A rule-based interpretation that the compiled program does not state. It always carries a `rule` and a `confidence` (`high`, `medium`, `low`). | An object that also listens (alias) to the main group address of a named object is given that object's name, marked as such. |

Vendor metadata is applied to the installed template version. A program download does not record which template version compiled it, so a caption can differ when the original used another version. Slots and parameters that the installed template does not declare are reported (`slot_not_in_template`, `parameter_not_in_template`).

## Relationships

| Relationship | From → to | Source | Evidence |
| --- | --- | --- | --- |
| `has_group_address`, `listens_to_alias` | object → group address | 4000, 4002 | observed |
| `located_in` | room → floor | `rooms@parent` | observed; inferred (high) when the compiled list has no `parent` attribute and the room only follows its floor |
| `shows_device_group` | room → device group | `rooms/room@device_group` | observed |
| `member_of`, `placed_in` | function → function list / room | `device_groups/device` (with the caption used there) | observed |
| `instance_of` | function → template (with subtemplate name) | `devices/device@template` | observed |
| `has_parameter` | function → parameter (value, caption, meaning of a choice, default) | `devices/device/set` + template | observed |
| `uses_slot`, `fills_slot`, `serves_function` | function ↔ slot ↔ object | `devices/device/connect`, `<tags>`, `TRANS_KO` | observed |
| `refers_to` | function → scene / sequence / plug-in | `connect@id`, `TRANS_SZENE`, `TRANS_SEQUENZ` | observed |
| `has_timer`, `enables_timer_of`, `controls_visibility_of` | function → timer / object → function | `@uhr`, `@enable_uhr`, `@visible_slot` | observed |
| `shown_in_header`, `state_of_menu`, `set_by_menu`, `opens` | object/menu → header, menu, group, room, plug-in | `header`, `menu` | observed |
| `shown_in_plugin`, `shows_archive` | object → plug-in instance; plug-in → archive | `plugins/project/*.xml` (`dpt`, diagram `line@tag`, `archid`, `archiv_*@id`) | observed |
| `archived_as`, `status_list_entry` | object → archive / status list (with the compiled title) | 4101, 4111 | observed |
| `instance_of`, `feeds`, `writes`, `commands` | logic instance ↔ module ↔ objects (with installed port names) | 6001, 6003, 6004, 6005, `logstruc.txt`, HSL `5000` header | observed |
| `implements` | generated logic group → function | 6003/6004 + `connect` | observed |
| `internal_to` | generated object → function | 6003/6004 | derived |
| `drawn_on` | logic instance → worksheet | the generator's grouping | derived |
| `shares_telegrams_with` | object → named object | alias or same main group address | inferred |
| `logic_neighbour_of`, `group_address_neighbour_of` | object → named object | logic neighbourhood; same middle group | inferred |

## Names and hierarchies

An object with an observed role is named from its function, the place of that function and the captions of the slots it fills:

```
QuadClient\<floor>\<room>\<function caption in that room> - <slot caption>[ / <other slot caption>]
```

- **Place.** The place is the function's first room. Without a room, it is the folders in the function's own caption (engineers often write captions as `Building\Floor\Room\Lamp`), else its first function list.
- **Several functions.** When an object serves several functions, the one placed in a room comes first; the others are listed in `also`.
- **Other observed roles.** Objects without a function slot are named from the header, menu, plug-in, archive or status-list role that refers to them.

Objects without an observed name may receive an inferred one. The rules are tried strongest first:

1. a generated object used only by the generated logic of one function (high);
2. the same main group address as a named object (high);
3. an alias to, or from, the main group address of a named object (medium);
4. connected by logic only to named objects of one place (medium; low with one neighbour);
5. a group address in a middle group whose named objects all belong to one place (low).

## Logic worksheets

The generator draws one worksheet per connected group of ordinary logic. The model gives each worksheet:
- a title: the dominant place and function of the named objects it reads and writes;
- a description: the modules used (installed names), the named inputs and outputs, and the objects that have no name.

Two versions are kept:
- `title`/`description` use observed names only (`derived`);
- `title_inferred`/`description_inferred` also use inferred names.

Logic blocks are named after their installed module (`Runtime 12 - Gate AND, 2 Inpt (module 9002)`). Built-in names come from `dat/<language>/logstruc.txt`, HSL names from the module's `5000` header. Output entries carry the label of their object.

## Use in the generator: names only

```
python3 prg_to_hs3.py DECODED/ ... --names observed|inferred|legacy [--lang en] [--semantics semantics.json]
```

| `--names` | Objects | Worksheets and blocks |
| --- | --- | --- |
| `observed` (default) | Observed names under `Recovered\…`, ending in `(KO <runtime ID>, <group address>)`; all other objects keep the neutral v0.2.0 name | Observed-only titles; module names |
| `inferred` | As above, plus inferred names under `Recovered (inferred)\…` | Titles may use inferred names |
| `legacy` | v0.2.0 names (`Recovered KNX\<main>\<GA> KO n <label>`) | v0.2.0 names |

**Bindings are never changed.** Object IDs, datatypes, flags, group addresses, aliases, logic links, commands and the QuadConfig project are produced exactly as before, from the runtime. The self-test generates one input under all three policies. It checks that the HS3 is identical outside the name fields and that the QuadConfig output is byte-identical. Names are not compiled into the runtime, so the audit (step 04) is unaffected by the policy.

The report has a `semantics` section: policy, language, how many objects got an observed or inferred name, relationship and finding counts, and the number of unresolved references. `--semantics FILE` writes the whole model. It describes your installation, so keep it local (`semantics*.json` is ignored by Git).

## Standalone use and investigation

```
python3 quad_semantics.py DECODED/ --expert "<Expert program folder>" [--templates DIR] [--lang en] \
        [--out semantics.json] [--investigate]
python3 quad_semantics.py --self-test
```

`--investigate` lists unresolved references with candidate explanations. Candidates are `inferred`, are never applied, and are meant for a person to check:

- **Slot object that does not resolve** (not in `TRANS_KO`; the original function did not work either). Candidates are objects that no function uses, scored by:
  - the datatype the same template slot has in other functions;
  - a group address in the same middle group as the function's other objects.
  Objects that only repeat a group address the function already uses are excluded.
- **Alias to a group address that is no object's main address.** The sender is outside the HomeServer project. Without an ETS inventory its meaning stays open, and that is said instead of guessed.

Other findings:

| Finding | Meaning |
| --- | --- |
| `slot_datatype_mismatch` | Text slot (`KO_ALPHA`) filled with a numeric object, numeric slot with a text object, or a generated slot with another datatype than the template declares |
| `slot_datatype_inconsistent` | One template slot is filled with objects of different datatypes in different functions |
| `slot_unconnected` | A required slot that the compiled parameters leave visible is not connected |
| `slot_object_unresolved`, `reference_unresolved`, `translation_target_missing` | A reference in `client_project.xml` or a register does not reach a runtime object |
| `template_not_installed`, `slot_not_in_template`, `parameter_not_in_template` | Template metadata missing or from another version |
| `function_not_in_navigation`, `navigation_parent_missing` | Navigation gaps |
| `generated_logic_unattributed` | Generated logic that touches no function's object |
| `alias_owner_missing`, `alias_group_address_unowned`, `group_address_shared`, `logic_object_missing`, `object_unreferenced` | Runtime-level observations |

## Measured on the vendor sample project

The English sample project of Expert 4.4 contains both the compiled QuadClient files and the original HS3, with the engineer's object names. This allows a check without an ETS inventory. Runtime records were not available for the sample, so stand-in object records were built from the HS3 for the 183 objects in `TRANS_KO`. Logic descriptions were therefore tested only with synthetic fixtures. Vendor content is not reproduced here.

- **Metadata.** 62 installed templates were read; 11 text keys did not resolve. 81 logic-module names were read.
- **Names.** 183 of 183 QuadClient-linked objects received an observed name. Before the plug-in fix below, the diagram's object was the one exception.
- **Places.** For every one of them, the proposed room matched the original name: 170 literally and 12 by synonym (QuadClient "Guest bath" = "Small bathroom attic" in the object names).
- **Slot meanings.** The slot captions agree with the original naming scheme, for example "Brightness value" for objects named "…, V".
- **Swapped names?** One pair of heating "operation mode" objects is bound to the Kitchen and Living-room functions the other way round from their original names. The objects are internal (no group address), and their runtime-ID neighbours agree with the QuadClient binding rather than with the names. The model reports what is bound; it does not decide whether the binding or the names were wrong.
- **Findings.** One switching slot (`dim_s`) is filled with an 8-bit object while 15 other functions use 1-bit objects (`slot_datatype_inconsistent`). One function is in no room or list.

The investigation also exposed a **generator gap**, now fixed. The diagram plug-in links its objects with `line@tag`, not `dpt`, and QuadConfig lists these as object links (type 911001) in `quadconfig/plugins/links.xml`. `quad_project.build` only scanned `dpt`, so such a link was missing from the rebuilt project. It now adds them (observed in the compiled plug-in file, which is identical to the source).

Plug-ins also refer to archives by source ID (`archid`, `archiv_*@id`), and functions refer to sequences by source ID (`tpl_seq_val`). The generator now keeps the original source ID of a sequence, data archive or message archive whenever the QuadClient registers name it (`TRANS_SEQUENZ`, `TRANS_ARCH`, `TRANS_MSG`, and `TRANS_CAMARCH` for camera archives) and the ID is free. Where an ID is taken, a new one is given; the report counts the kept IDs (`reconstructed.source_ids_kept`). Plug-in archive references are now written to `plugins/links.xml` with the type of the family they name, as QuadConfig lists them: 16201 for a data-archive series (`archiv_*@id` = archive ID × 100 + member), 16300 for a message archive and 16100 for a camera archive. A reference to an ID that the project does not hold stays a QuadClient warning. The blind benchmark found this gap: QuadConfig refused the conversion (`kfseqnf`) because a function named a sequence ID that the reconstruction had renumbered.

## Expert check of semantic names

The generator was run on the program download of the private reference installation under each policy. Each project was then checked and compiled offline by Expert 4.4 ("Save in file" / "In Datei speichern"), and the resulting HST was audited against the original program (step 04). Only counts and lengths are given here.

| Policy | Names written | Longest name | Expert check | Export | Audit against the original |
| --- | --- | --- | --- | --- | --- |
| `legacy` | v0.2.0 names | — | 0 errors | compiled | 4 findings, 1 unjudged |
| `observed` | 269 observed | 119 characters | 0 errors | compiled, structure verified | identical to `legacy` |
| `inferred` | 269 observed + 152 inferred | 167 characters, some non-ASCII (CP1252) | 0 errors | compiled, structure verified | identical to `legacy` |

The semantic model left 276 objects without a name and reported 3 unresolved references. Logic was written as 19 worksheets with 32 blocks under every policy.

- **Names.** Expert accepted names of up to 167 characters, including non-ASCII CP1252 characters. The generator's own limit is 200 characters. Names between 168 and 200 characters have not been seen by Expert yet.
- **Bindings.** The audit is the same for all three policies, as expected: Expert 4.4 compiles no names into the runtime (Expert 4.13 does keep object names: [retention study](../docs/expert-4.13-runtime-retention.md)).
- **QuadClient.** Users and rights are equal under every policy.

## Open points

- **Names above 167 characters.** Expert has accepted names up to 167 characters. The range up to the generator's limit of 200 is not measured.
- **Template versions.** Template captions come from the installed version. A program download does not name the version that compiled it.
- **Old project layouts.** The older `client_project.xml` layout (no `parent`, `uid` or `<tags>`) is read; its floor/room nesting is then inferred from document order.
