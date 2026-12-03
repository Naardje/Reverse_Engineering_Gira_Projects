# QuadConfig Addon Import diagnostics

Scope: offline Expert 4.4 on a disposable Windows runner. No production hardware, uploads, credentials or network targets.

## Observed behavior

The installed Expert GUI opens the offline HS3 project. Invoking its transfer command starts separate QuadConfig and transfer processes. QuadConfig displays an Addon Import modal indicating unrecognized plug-ins, templates or symbols. The Expert main window is disabled while the dialog remains active. Repeated snapshots show the same window and stable process CPU usage. This is a blocked UI interaction, not evidence that the compiler itself loops.

The dialog has three list boxes (function templates, symbols, plug-ins). Reading their window text with WM_GETTEXT returned empty strings. This does not establish that the lists contain no entries: list-box items need separate retrieval (for example bounded LB_GETCOUNT/LB_GETTEXT where supported, or UI Automation). Exact missing items have not been independently identified.

The official template inventory found the six referenced function-template identifiers and all used slot names. Copying verified packages into the disposable project did not remove the dialog. See [template notes](../03-reconstruction/QUADCONFIG-TEMPLATES.md).

## Diagnostic procedure (proposed; trace result pending)

1. Record the installed component paths and template inventory before opening the project.
2. Start the genuine, signature-verified Microsoft [Process Monitor](https://learn.microsoft.com/en-us/sysinternals/downloads/procmon) in the isolated test environment before launching Expert.
3. Reproduce the modal, then stop the capture. Inspect file and registry lookups by the relevant executables: experte.exe, config.exe, config_system.exe, transfer.exe and qcconnector.exe.
4. Compare successful lookups and NAME NOT FOUND / PATH NOT FOUND / ACCESS DENIED results. Missing probes can be normal search fallbacks, so do not equate every failed lookup with a missing dependency. Correlate with the modal and a native positive control.
5. On a new disposable copy, test only a specific evidence-supported correction using original local vendor packages. Record before/after hashes and outcomes.
6. If the modal persists, fail promptly, save scoped diagnostics, and do not initiate an unverified transfer.

The first trace experiment has been started; actual requested paths and root cause remain unverified. Keep raw traces, screenshots, registry values and real configuration data private. Export only a reviewed, sanitized technical summary. Do not copy entire system libraries blindly or alter firmware capability flags.

A successful file export is not proof of correct runtime behavior; require the [round-trip validation](ROUNDTRIP.md) gates.
