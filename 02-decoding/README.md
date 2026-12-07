# Step 02 — Project data decoding

[Back to project overview](../README.md)

Without the command line: the guided recovery of the optional [recovery window](../gui/README.md) runs this step for you, and tab **2 · Decode** under *Advanced tools* runs it directly.

## PRG.DAT decoder v0.3.0

**Experimental.** Reads a PRG.DAT retrieved in [step 01](../01-extraction/) and writes a local JSON projection of what it contains. It runs offline and only reads the input.

### Quick start

Requires Python 3.8 or newer (standard library only).

```sh
python3 prg_decode.py --self-test
python3 prg_decode.py path/to/prg.dat -o projection.json --records records.txt
```

Only continue if all offline tests pass. On Windows, drag a `prg.dat` onto `PRG-Decode.bat`: it runs the self-test first, then writes a new `PRG-Decode-*` folder next to the input. The launcher also works when started from a terminal by a relative path (fixed after v0.3.0; tested in Windows CI and in a private run against a real 4.4 PRG.DAT).

| Option | Effect |
| --- | --- |
| `-o FILE` | Writes the JSON projection (described below). |
| `--records FILE` | Writes the runtime records, one per line. The format is compatible with [`logic_isomorphism_check.py`](../04-validation/logic_isomorphism_check.py) and [`hst_audit.py`](../04-validation/hst_audit.py). |
| `--extract DIR` | Writes every embedded file into a new directory. Names that could escape it, or that are not valid on Windows (`NUL.PNG`, `COM1.X`, `a<b`, a trailing dot, ...), refuse the whole extraction. |
| `--auto` | Writes `projection.json`, `records.txt` and `files/` into a new `PRG-Decode-<time>` folder next to the input (what the Windows launcher does). Cannot be combined with `-o`, `--records` or `--extract`. This folder is the input of [step 03](../03-reconstruction/). |
| `--auto-in DIR` | The same, but makes the `PRG-Decode-<time>` folder in the existing folder `DIR` (what tab 2 of the [recovery window](../gui/README.md) does). |
| `--redact` | Leaves out user data and the record types listed under [Redaction](#redaction) (and the user file when extracting). Reduces what output contains; it does **not** make it safe to publish. See below. |

Output files and directories must not exist yet. The tool never overwrites anything, including the input. Each output appears only when it is complete:
- files are written to a hidden temporary file and then given their final name;
- `--extract` and `--auto` folders are filled under a hidden name and renamed at the end;
- embedded names are all checked before anything is written.

A failed run therefore leaves no partial output.

| Exit status | Meaning |
| --- | --- |
| 0 | Decoded. Problems in the data are listed under `problems` and do not change the status. |
| 1 | Error: unreadable or unsupported input, an exceeded limit, an output that already exists, an unsafe embedded name, or a failed self-test. Nothing is written. |
| 2 | Wrong command-line usage (from argparse). |

### What is checked and decoded

- **Container:** offsets; the embedded-file directory (any number of groups), verifying every extent against its own MD5 and length; shared extents are reported. A header MD5 that does not match is reported as a problem, not treated as fatal, because other firmware versions may use those bytes differently. See [FORMAT-NOTES.md](FORMAT-NOTES.md).
- **Runtime records:** counts per record type. Records are split on `|` outside quotes, and unbalanced lines are reported.
- **Communication objects (4000) and aliases (4002):** object ID, class, type and group address, with the raw fields kept. Group addresses outside the KNX three-level ranges (main 0–31, middle 0–7, sub 0–255) are kept as written and reported.
- **Logic:** modules (5001 with their 5002/5003/5004/5012 parts) and instances (6001) with decoded input bindings (6003) and outputs (6004/6005). Formulas are kept as inert text and never evaluated.
- **QuadClient layer:**
  - registers (tags, translations, rights) and whether they agree;
  - every function with its connections resolved to object ID and group address, its parameters, and its navigation groups;
  - floors, rooms, function groups, menu and header tags.
- **Problems:** duplicate IDs, references to missing objects, instances or modules, malformed register lines and unmapped connections. These are reported in `problems` instead of stopping the run. The same diagnostics, plus unparsed lines and an unreadable QuadClient project, are available to other tools through `diagnostics()`; the HST audit reports them as findings.
- **Unresolved record types:** listed with their counts, kept verbatim in `--records`, and not interpreted.
- **Users:** every QuadClient login user (name, password, user-group bitmask and bit positions, superuser and the other flags) and every HomeServer user (records 8005/8006/8013, all fields as written, including name, password, PIN and IP release). This is everything needed to rebuild the users in a reconstructed project.

### Redaction

`--redact` withholds:

- QuadClient user names and passwords, the QuadClient users file, and its hash (also in `container.entries`);
- all fields of HomeServer users (8005/8006/8013);
- these whole records, replaced by `CODE|<redacted>`: 4047 device portal, 4048 time servers, 8007 network settings, 8130–8132 IP endpoints and their messages, 8220 TK-IP gateway (IP address, user name, password);
- runtime lines without a numeric record code (replaced by `<redacted unparsed line>`), because their content cannot be classified.

Record positions stay the same, so line numbers still match. The projection lists what was withheld under `redaction`.

**Redacted output is not automatically safe to publish.** It still contains:

- the structure of your installation, object and function names, group addresses and logic;
- record types whose meaning is unknown, which may hold credentials, addresses or other personal data;
- every embedded file except the users file, with `--extract`.

Review every file before you share it, and share as little as the question needs. The tool prints this warning whenever `--redact` is used.

### Resource limits

The input file is refused by its size before it is read, and reading stops one byte past the limit (pipes, growing files). Besides the per-item limits (96 MiB input, the same as the extractor's; 64 MiB per decompressed block; 2 million pickle operations per block), the decoder enforces cumulative limits over one input (class `Limits`):

| Budget | Default |
| --- | --- |
| decompressed bytes, all blocks together | 128 MiB |
| pickle operations, all blocks together | 4 million |
| values visited while checking unpickled data (memo references counted each time) | 10 million |
| runtime records / characters per record | 1 million / 1 MiB |
| embedded file entries / bytes (shared extents counted each time) | 100,000 / 256 MiB |
| XML elements in the QuadClient project | 1 million |

An input over a limit is refused with an error; nothing is guessed. Pass a `Limits` object to `decode()` or `read_container()` to change them.

### Verification

- 32 offline tests on synthetic fixtures run under `--self-test`. They cover:
  - pickle protocols 0–4;
  - refusal of pickles that load classes, of trailing bytes, oversize or truncated gzip, bad checksums and offsets, and duplicate embedded names;
  - every cumulative limit, including a 124-byte pickle that references one list 2^60 times and a directory that lists one extent 50 times;
  - reference problems and quoted pipes;
  - user decoding and redaction, including 8220 credentials, network records, the users-file hash and the CLI warning;
  - contained extraction, Windows-reserved names and no partial output on failure;
  - refusal of a DTD in UTF-16, UTF-8 (with BOM) and ISO-8859-1 documents;
  - the input size check and its agreement with the extractor's limit;
  - group-address ranges;
  - a CLI that never overwrites.
- `python tests/run_all.py` runs these tests together with those of the other steps; GitHub Actions runs it on Linux and Windows.
- Against one real Gira HomeServer 4.4 program download (kept private), version 0.1.0 of the decoder:
  - verified all embedded extents;
  - decoded every object, alias, logic instance and client function without problems;
  - matched an independent earlier decoder field for field on objects, aliases, client registers and all function connections.
- Nothing in the code is specific to one installation: no object IDs, addresses, names or counts are built in.
- Versions 0.2.0 and 0.3.0 add limits, redaction, diagnostics and safer output. They do not change what is decoded, except the new group-address range problem. They have been tested on synthetic fixtures only. See the maintenance records for [v0.2.0](../docs/maintenance-v0.2.0.md) and [v0.3.0](../docs/maintenance-v0.3.0.md).
- Other firmware versions are unverified. Where the observed 4.4 layout could plausibly vary (header digest, number of directory groups, unknown record types, missing QuadClient), the decoder reports it and continues. A layout it cannot read is refused, not guessed.

### Safety and limitations

Input is untrusted data:
- pickle blocks are checked opcode by opcode against a primitive-only allowlist before loading, and class loading is refused;
- XML with a DTD or entities is refused. The XML parser itself reports them after decoding, so the check works in every encoding it accepts;
- sizes, decompression and nesting are bounded, per item and cumulatively (see [Resource limits](#resource-limits)).

**The projection describes your own installation**: names, group addresses and structure, and by default also **all user names, passwords and PINs** in plain text, as the device stores them. Keep it local and never publish it. If you must share output, create it with `--redact` and review it first (see [Redaction](#redaction)). Git ignores `PRG-Decode-*` folders and `projection*.json` / `records*.txt` files; anything else you create is your responsibility.

Field meanings beyond those listed in the format notes remain provisional. A projection is not an editable Expert project; rebuilding one is [step 03](../03-reconstruction/).

Independent project; not affiliated with or endorsed by Gira.
