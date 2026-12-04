# Step 02 — Project data decoding

[Back to project overview](../README.md)

## PRG.DAT decoder v0.1.0

**Experimental.** Reads a PRG.DAT retrieved in [step 01](../01-extraction/) and writes a local JSON projection of what it contains. It runs offline and only reads the input.

### Quick start

Requires Python 3.8 or newer (standard library only).

```sh
python3 prg_decode.py --self-test
python3 prg_decode.py path/to/prg.dat -o projection.json --records records.txt
```

Only continue if all offline tests pass. On Windows, drag a `prg.dat` onto `PRG-Decode.bat`: it runs the self-test first, then writes a new `PRG-Decode-*` folder next to the input.

| Option | Effect |
| --- | --- |
| `-o FILE` | Writes the JSON projection (described below). |
| `--records FILE` | Writes the runtime records, one per line. The format is compatible with [`logic_isomorphism_check.py`](../04-validation/logic_isomorphism_check.py) and [`hst_audit.py`](../04-validation/hst_audit.py). |
| `--extract DIR` | Writes every embedded file into a new directory. Names that could escape it are refused. |
| `--redact` | Leaves out user names, passwords, PINs and user records (and the user file when extracting). Use this only for output you want to share, for example in a bug report. |

Output files and directories must not exist yet. The tool never overwrites anything, including the input.

### What is checked and decoded

- **Container:** offsets; the embedded-file directory (any number of groups), verifying every extent against its own MD5 and length; shared extents are reported. A header MD5 that does not match is reported as a problem, not treated as fatal, because other firmware versions may use those bytes differently. See [FORMAT-NOTES.md](FORMAT-NOTES.md).
- **Runtime records:** counts per record type. Records are split on `|` outside quotes, and unbalanced lines are reported.
- **Communication objects (4000) and aliases (4002):** object ID, class, type and group address, with the raw fields kept.
- **Logic:** modules (5001 with their 5002/5003/5004/5012 parts) and instances (6001) with decoded input bindings (6003) and outputs (6004/6005). Formulas are kept as inert text and never evaluated.
- **QuadClient layer:**
  - registers (tags, translations, rights) and whether they agree;
  - every function with its connections resolved to object ID and group address, its parameters, and its navigation groups;
  - floors, rooms, function groups, menu and header tags.
- **Problems:** duplicate IDs, references to missing objects, instances or modules, malformed register lines and unmapped connections. These are reported in `problems` instead of stopping the run.
- **Unresolved record types:** listed with their counts, kept verbatim in `--records`, and not interpreted.
- **Users:** every QuadClient login user (name, password, user-group bitmask and bit positions, superuser and the other flags) and every HomeServer user (records 8005/8006/8013, all fields as written, including name, password, PIN and IP release). This is everything needed to rebuild the users in a reconstructed project.

### Verification

- 16 offline tests on synthetic fixtures run under `--self-test`. They cover:
  - pickle protocols 0–4;
  - refusal of pickles that load classes, of trailing bytes, oversize or truncated gzip, bad checksums and offsets, and duplicate embedded names;
  - reference problems and quoted pipes;
  - user decoding and redaction;
  - contained extraction;
  - a CLI that never overwrites.
- Against one real Gira HomeServer 4.4 program download (kept private), the decoder:
  - verified all embedded extents;
  - decoded every object, alias, logic instance and client function without problems;
  - matched an independent earlier decoder field for field on objects, aliases, client registers and all function connections.
- Nothing in the code is specific to one installation: no object IDs, addresses, names or counts are built in.
- Other firmware versions are unverified. Where the observed 4.4 layout could plausibly vary (header digest, number of directory groups, unknown record types, missing QuadClient), the decoder reports it and continues. A layout it cannot read is refused, not guessed.

### Safety and limitations

Input is untrusted data:
- pickle blocks are checked opcode by opcode against a primitive-only allowlist before loading, and class loading is refused;
- XML with a DTD or entities is refused;
- sizes, decompression and nesting are bounded.

**The projection describes your own installation**: names, group addresses and structure, and by default also **all user names, passwords and PINs** in plain text, as the device stores them. Keep it local and never publish it. To share output, create it with `--redact`. Git ignores `PRG-Decode-*` folders and `projection*.json` / `records*.txt` files; anything else you create is your responsibility.

Field meanings beyond those listed in the format notes remain provisional. A projection is not an editable Expert project; rebuilding one is [step 03](../03-reconstruction/).

Independent project; not affiliated with or endorsed by Gira.
