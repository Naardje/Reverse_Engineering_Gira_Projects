# QuadConfig function templates — Expert 4.4

## Verified installation layout

The official Expert 4.4 installation tested on Windows Server 2022 uses separate executable and shared-data directories:

| Location (relative to its root) | Observed role |
| --- | --- |
| %ProgramFiles(x86)%\GIRA\HS+FS\HS+FS Experte 4.4\quad_config | QuadConfig executables and related components |
| %PUBLIC%\Documents\Gira\HS+FS Experte 4.4\quad\templates | Standard function-template library (including nested directories) |
| Project companion directory\qc_hst | Project function-template packages |
| Project companion directory\qc_hsp | Project plug-in packages |
| Project companion directory\qc_hsm | Project menu-template packages |
| Project companion directory\quadconfig | Editable QC configuration and reference/transfer lists |

Use the installed paths rather than assuming these are identical across versions, localized installations or customized folders. A standalone HS3 file is not a complete QuadConfig project.

## Template package inspection

A function-template HST is a ZIP archive, distinct in purpose from the Expert full-project transfer HST. The observed packages contain version.xml and interface.xml. For the tested schema, version.xml provides the internal template identifier at header/id and version at header/version. Interface XML contains slot elements with id attributes and, where applicable, subtemplate elements. Use internal identifiers rather than relying solely on filenames.

Six standard template packages were checked against their references in an offline recovery probe:

| Template ID | Function family | Observed package version |
| --- | --- | --- |
| 1-101 | Switching | 2.1.150427 |
| 1-102 | Dimming | 2.1.150402 |
| 1-107 | Shading / roller shutter family | 2.1.130226 |
| 1-118 | Push-button family | 2.1.140313 |
| 1-120 | RGBW | 2.1.140715 |
| 1-122 | Temperature control | 2.1.130129 |

All referenced slot names in that probe were found in the corresponding vendor interfaces. This demonstrates structural slot-name compatibility, not datatype, subtype, access-control or runtime equivalence.

The standard library was present in the clean installed environment. The project companion template set from a separate sample did not contain the six exact internal identifiers. A controlled experiment copied the corresponding original vendor packages from the installed library into a disposable project's qc_hst directory after verifying identifier, version, slot names and matching SHA-256 hashes. QuadConfig still displayed the Addon Import dialog. Therefore simply supplying those six packages is not sufficient in the tested case.

*Superseded (2026-12-04):* the outstanding requirement was identified. A menu-symbol package had an unescaped `&` in its version.xml ([diagnostics](../04-validation/ADDON-DIAGNOSTICS.md#outcome--2026-12-04)).

## Device parameters in project.xml

Verified on Expert 4.4 by reading the managed QuadConfig assemblies (interoperability analysis; no vendor code is reproduced here) and by a successful export:

| What | Source project.xml (device attribute) | Generated client_project.xml |
| --- | --- | --- |
| Slot link | `tpl_` + slot id, value = object id (`-` = explicitly unlinked) | `<connect slot="…" tag="…"/>` |
| Parameter | `par_` + parameter id | `<set parameter="…" value="…"/>` |

Template interface.xml declares parameters as `<parameter id="…" type="…" …>`. In the tested standard templates the ids themselves already start with `par_` (and many slot ids with `slot_`). The project attributes therefore carry a double prefix, for example `par_par_mode="2"` and `tpl_slot_dim="…"`.

How the components read these values:
- QuadConfig (config) replaces a missing or empty parameter attribute with the template default.
- The transfer component reads the attributes as stored.
- Template defaults can disable conditional slots. A reconstruction that omits parameters can therefore lose slot connections, and logic generated for them, without an error; only the generated client_project.xml shows it.
- When the original compiled client_project.xml is available (for example inside a decoded PRG.DAT), its `<set>` values are the authoritative source for these attributes.

An incorrectly prefixed attribute is ignored silently (the defaults apply), so verify the generated client_project.xml rather than relying on the absence of errors.

## Navigation, plug-ins and designs in project.xml

Confirmed by decompiling the managed QuadConfig components for interoperability and by an export whose generated client_project.xml matched the reference:

- **Rooms and floors.** `<floor>` and `<room>` carry `id`, `floorid`, `caption`, `usergrps`, `visible` and the client flags `qc`, `gipc`, `gac`. A room also has `ftext` (the header text used in function lists) and `bg`. The flags are parsed leniently, so write them explicitly.
- **Room and function members.** `<roomdevice>` / `<functiondevice>` carry `deviceid`, `caption`, `usergrps`, `qc`, `gipc`, `gac`. Member and menu IDs must not collide with device IDs; allocate new IDs above the highest ID in use and update `<info mid=…>`.
- **Functions.** `<function>` carries `id`, `caption`, `useroomtext`, `bg`, `key`.
- **Menus.** Menu entries of list types 1/2/3/4 compile to command types 1/3/4/7. Room, function, floor and hierarchic menus have their own elements.
- **Plug-ins.** A `<plugin>` instance (`id`, `caption`, `parent`, `quad_2_pos`, `quad_3_pos`, `usergrps`, client flags, `coCallPlugIn`) needs its project file `quadconfig/plugins/<class>_<id>.xml`. Its communication-object links go in `quadconfig/plugins/links.xml` (`<link plugin_id=… id=… type="911001"/>` for an object).
- **Client designs.** `qcdesigns` has `design_0` … `design_6`. `design_0` is the mobile-client design and must be enabled explicitly if the original used it.
- **Transfer log keys seen:** `kwslotcon` (unconnected required slot), `kwnomenu` (no navigation), `kfexcproj` (project.xml could not be read, for example a wrongly prefixed attribute), `kfnodesign`, `kwnodev`.

When a decoded original client_project.xml is available, take navigation, plug-in instances and their links from it and compare the regenerated file. Do not infer them.

## Semantic metadata of a template

Read from the installed Expert 4.4 template library (62 templates) for the [semantic model](SEMANTICS.md). The schema was inspected for interoperability; no vendor file is reproduced here.

| Where | What it gives |
| --- | --- |
| `interface.xml` `<template function_key folder has_timer>` | Function family (light, shutter_jalousie, firing, window, …) and whether the function can have a timer |
| `<slot id text help type required>` | Slot caption and help (text keys), slot type (`KO_NUM`, `KO_ALPHA`, `SCENE`, `SEQ`, `PLUGIN`, `NAVIGATION`), required flag (default true) |
| `<internal id connect dtype>` | Slots filled by QuadConfig itself (generated objects, tags from 1,000,000,000) with their runtime datatype code |
| `<parameter … type default>` with `<entry id name>` and `<dependency>` | Parameter caption, type, default, named choices of a SELECT, slots/parameters it hides |
| `<subtemplates><subtemplate text>` | Names of the subtemplates; the index is the number after `_` in the compiled `template` attribute |
| `<hslogic id co_min co_max><node logic slot>` | Generated logic ("cp") and the slot each logic node is joined to |
| `version.xml` `header/id`, `version`, `name` | Template identifier, version and name key |
| `config_lang.xml`, `language.xml` (template folder), `quad_config/config/language.xml` (program folder, shared `#tpl.*` keys) | `<text key default><lang id value>`: the texts behind the keys, per language |

Elements whose name starts with `_` (`_slot`, `_parameter`, `_entry`, `_dependency`, `_node`) are disabled and are skipped. Built-in logic-module names and their input/output names are in the program folder's `dat/<language>/logstruc.txt`; HSL modules carry them in their `5000` header.

## Proposed reconstruction checks

- Resolve each device's tpl attribute against locally installed template metadata; preserve the subtpl value.
- Map each tpl_ attribute to a declared slot ID; separately verify source object type, direction, required slots, subtype and access semantics.
- Restore every parameter as `par_<parameter id>`; compare the generated `<set>` values and `<connect>` slots with the compiled original.
- Do not silently substitute a similar template or invent a missing slot.
- Keep package inventory and hashes local; never distribute vendor packages or real project configuration in this repository.
- Require fresh native QC generation and semantic validation before marking a reconstruction complete.

See [addon diagnostics](../04-validation/ADDON-DIAGNOSTICS.md) and [Windows validation](../04-validation/WINDOWS-COMPILER.md).
