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

The standard library was present in the clean installed environment. The project companion template set from a separate sample did not contain the six exact internal identifiers. A controlled experiment copied the corresponding original vendor packages from the installed library into a disposable project's qc_hst directory after verifying identifier, version, slot names and matching SHA-256 hashes. QuadConfig still displayed the Addon Import dialog. Therefore simply supplying those six packages is not sufficient in the tested case. It does not establish whether the outstanding requirement is a symbol, plug-in, registration, path, additional template or another prerequisite.

## Proposed reconstruction checks

- Resolve each device's tpl attribute against locally installed template metadata; preserve the subtpl value.
- Map each tpl_ attribute to a declared slot ID; separately verify source object type, direction, required slots, subtype and access semantics.
- Do not silently substitute a similar template or invent a missing slot.
- Keep package inventory and hashes local; never distribute vendor packages or real project configuration in this repository.
- Require fresh native QC generation and semantic validation before marking a reconstruction complete.

See [addon diagnostics](../04-validation/ADDON-DIAGNOSTICS.md) and [Windows validation](../04-validation/WINDOWS-COMPILER.md).
