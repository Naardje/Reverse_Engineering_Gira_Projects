# Corrective maintenance of tools 01, 02 and 04 (v0.2.0)

[Back to project overview](../README.md)

This page records a corrective maintenance pass that followed an independent static code audit of:

- `01-extraction/hs_transfer_readonly.py` (tool 01);
- `02-decoding/prg_decode.py` (tool 02, now v0.2.0);
- `04-validation/hst_audit.py` (tool 04, now v0.2.0).

Each audit finding was first checked against the code and reproduced with a synthetic input. Only then was it fixed and covered by a regression test. All fixtures are synthetic. No installation data was used. No HomeServer was contacted. The validated reference project was not touched.

## Summary

| # | Finding | Review | Tool | Fix |
| --- | --- | --- | --- | --- |
| 1 | Incomplete redaction (including record 8220) | Confirmed | 02 | Sensitive record types withheld; users-file hash removed everywhere; explicit warning |
| 2 | No cumulative resource limits | Confirmed, with two amplification paths | 02 | `Limits` with cumulative budgets |
| 3 | Duplicate object / instance IDs silently overwritten | Confirmed | 04 | Duplicates reported; logic verdict `undetermined` |
| 4 | Decoder diagnostics dropped by the audit | Confirmed | 02, 04 | `diagnostics()`; every problem kind becomes a finding |
| 5 | Formula order within a module not compared | Confirmed | 04 | Per-module order comparison of 5012 |
| 6 | Unmodelled logic fields ignored or lumped together | Confirmed | 04 | All fields in the graph; one entry per differing field |
| 7 | QuadClient functions identified by name and template only | Confirmed | 04 | Match by full signature, including navigation place |
| 8 | Navigation order not in the findings | Confirmed | 04 | Order-only difference is a finding |
| 9 | Finding counts taken from truncated example lists | Confirmed | 04 | `*_count` fields; findings use them |
| 10 | No regression tests or CI | Confirmed | all | 19 new tests; `tests/run_all.py`; GitHub Actions |

## 1. Redaction (tool 02)

**Review.** `--redact` removed the QuadClient users and the HomeServer user records (8005/8006/8013). It kept every other record verbatim in `--records`, including:

- 8220 (TK-IP gateway): IP address, user name and password, per the [reconstruction format notes](../03-reconstruction/FORMAT-NOTES.md#project-settings-records-expert-44-compiler-confirmed-unless-marked);
- 8007 (network addresses), 4047 (device-portal name), 4048 (time servers) and 8130–8132 (IP endpoints and their message text, which can carry tokens).

The SHA-256 of the users file was cleared under `quadclient.users_file`, but the same hash stayed in `container.entries`. Lines without a numeric code were kept as they were, although their content could not be classified. Reproduced with a synthetic 8220 record: the password appeared in the redacted records.

**Fix.**

- `SENSITIVE_RECORDS` lists the withheld types with the reason for each. Their lines become `CODE|<redacted>`. Whole records are withheld because the runtime field positions are not all confirmed.
- Lines without a numeric code become `<redacted unparsed line>` (fail closed).
- The users-file hash is also cleared in `container.entries`, and the entry is marked `withheld`.
- The projection lists what was removed under `redaction`, with per-type counts and a warning.
- The CLI prints the warning on every `--redact` run.
- Line positions are kept.

The documentation no longer suggests that redacted output is safe to share. It states that names, group addresses, logic, unknown record types and embedded files remain, and that output must be reviewed before it is shared.

The audit (tool 04) applies the same list: lines of these record types are counted and compared, never copied into the report.

**Compatibility.** `redacted` is still a string, and the details are in the new `redaction` key. More records are replaced than before, which is intended.

**Tests:**

- `test_redaction_covers_credentials_and_network_records`
- `test_cli_redact_warns_and_writes_no_credentials`
- `test_sensitive_record_lines_are_withheld` (audit)

## 2. Cumulative resource limits (tool 02)

**Review.** Each limit applied to one item at a time:

- 64 MiB per decompressed block, 2 million operations per pickle;
- the number of records, the record length, the number of directory entries and the number of XML elements were not bounded beyond the input size.

Two inputs consumed far more than their size:

- **Memo amplification.** The primitive check walked shared references again at every use. A 124-byte gzip pickle that references one list 2^24 times took 7.5 seconds to check. Each further level doubled that time.
- **Shared extents.** The directory can list one extent under many names. Each name was hashed, and with `--extract` each was written to disk. So the work and the extracted bytes were bounded by the number of entries times the extent size, not by the input size.

**Fix.** The class `Limits` holds per-item limits and cumulative budgets for one decode. The defaults are listed in the [decoder README](../02-decoding/README.md#resource-limits). Other changes:

- the primitive check is iterative and counts every visited value;
- the XML is parsed incrementally, counting elements as it goes;
- the HST audit applies the record limits to `stamm.dat`.

**Compatibility.** The existing signatures still work (`unpack_block(data, max_inflated)`, `read_container(raw, max_inflated)`, `decode(raw, max_inflated)`). `limits=` is optional. A legitimate project is far below every default; the observed 4.4 program download is a fraction of the 64 MiB input limit.

**Tests:**

- `test_cumulative_inflate_limit`
- `test_shared_reference_amplification_is_bounded` (a 2^60 reference chain, refused by the default limits)
- `test_cumulative_pickle_ops_limit`
- `test_record_count_and_length_limits`
- `test_shared_extent_amplification_is_bounded`
- `test_xml_element_limit`

## 3. Duplicate IDs before structural comparison (tool 04)

**Review.** `compare_objects` built `{id: row}` dictionaries, so a second 4000 row with the same ID silently replaced the first. `logic_graph` did the same for 6001 and merged the bindings of both declarations into one block. Reproduced: an export with a duplicated 6001 was still reported as `isomorphic`.

**Fix.**

- Objects are indexed by first occurrence (as the decoder does). Duplicate IDs per side are reported, and they are a finding.
- The group-address multiset now includes every row.
- A duplicated logic instance ID stops the structural comparison with verdict `undetermined`, reason `duplicate logic instance IDs (6001)`, and the IDs. The bindings of a duplicated ID cannot be attributed to one block.

**Tests:**

- `test_duplicate_object_ids_are_reported`
- `test_duplicate_logic_instance_ids_block_the_verdict`

## 4. Decoder diagnostics in the audit findings (tools 02 and 04)

**Review.** The audit called the decoder's record and QuadClient functions but discarded their `problems` list. For a PRG.DAT it only kept the header and extent checksum results. A dangling alias, duplicate IDs, malformed registers or unparsed lines produced no finding when both sides had them, or when they cancelled out in the multisets.

**Fix.**

- New `prg_decode.diagnostics(records, files)`. It returns the decoded records, the QuadClient view and every problem: unparsed lines and an unreadable QuadClient project are reported as problems too.
- The audit runs it once per source and adds the problems to `sources.<side>.problems`, marked `origin: decoder`.
- The report gives `problem_count` and `problem_kinds`.
- The findings list each kind with its count per side, next to the existing summary line.

**Tests:**

- `test_decoder_diagnostics_become_findings`
- `test_diagnostics_reports_everything` (decoder)

## 5. Order of logic formulas within a module (tool 04)

**Review.** 5012 lines were compared as a multiset per record type. Two formulas of one module in swapped order compared equal. A module evaluates its formulas in their written order, so the order is part of its behaviour. Reproduced: no finding.

**Fix.** `record_lines.5012` additionally contains `same_order`, `order_difference_count` and `order_differences`. The last lists the module, the number of formulas and the first differing position. The order is compared only for modules whose formula multiset is equal, because content differences are already reported. An order difference is a finding.

**Test:** `test_formula_order_within_module`.

## 6. Unmodelled logic fields (tool 04)

**Review.** `logic_graph` kept only fields 2 and 3 of 6001 and fields 2–6 of a 6003 link. Any further field was dropped (6001 field 4; fields after the source output of a link), so changes there were invisible. Reproduced: changing 6001 field 4 gave verdict `isomorphic` and no finding. Where a difference was found, the report gave whole lines per instance, not the fields that differ.

**Fix.**

- Every field is part of the graph: 6001 fields after the key are an attribute of the instance, and extra 6003 link fields are part of the edge.
- When the circuits differ, `field_differences` lists one entry per differing field: instance, module, record, pin, field number, both values. A record without a counterpart is one entry.
- Each entry is a separate finding line. A count line follows when the list is truncated.
- The instance key (6001 field 3) is still reported and not judged; it is marked `judged: false`.
- `same_number_binding_differences` now also includes inter-block links.

**Test:** `test_unmodelled_logic_fields_are_compared_and_listed_separately`.

## 7. QuadClient function identity (tool 04)

**Review.** Functions were compared as a multiset of (name, template), and connections as a multiset of (name, template, slot, target). Neither view could detect a change between functions with the same name and template:

- two "Lamp" functions that exchange one connection;
- two functions that exchange places in the navigation.

Reproduced: the only trace was a generic "archive member differs" for `client_project.xml`.

**Fix.** The new `quadclient.function_identity` matches functions by their whole signature:

- name and template;
- every (slot, target group address);
- every parameter;
- the navigation places, resolved to room captions or function-group titles.

Function IDs are not part of the signature because Expert/QuadConfig may renumber them. Unmatched functions are paired, first by a unique name and template, then by ID and template, and the report lists what changed. Names that occur more than once are listed under `shared_names`. The existing `functions`, `connections` and `parameters` sections are unchanged.

**Tests:**

- `test_function_identity_detects_swaps_between_same_named_functions`
- `test_function_identity_includes_navigation_place` (also checks that renumbering alone is not reported)

## 8. Navigation order (tool 04)

**Review.** `quadclient.navigation.<part>.same_order` was computed, but the findings only reported added or removed elements. A reordered menu or room list (which the user sees) was no finding.

**Fix.** A navigation part with the same elements in another order is a finding: `QuadClient navigation <part>: same elements in a different order`.

**Test:** `test_navigation_order_is_a_finding`.

## 9. Counts independent of example truncation (tool 04)

**Review.** Example lists are limited to 200 entries. Several findings counted the truncated list instead of the real total:

- objects only on one side;
- archive members that differ or exist on one side only;
- logic instances without an equivalent (summed over the truncated class list).

`same_number_binding_differences` had no count at all.

**Fix.** Every truncated list has a `*_count` field with the real total, and the findings use these fields:

- `objects.by_id.only_reference_count` / `only_export_count`;
- `archive_members.shared_different_count`, `only_reference_count`, `only_export_count`;
- `logic.unmatched_class_count`, `unmatched_instance_counts`, `same_number_binding_difference_count`, `field_difference_count`;
- `sources.<side>.problem_count`.

**Test:** `test_counts_survive_example_truncation` (runs with a limit of 1).

## 10. Tests and continuous integration

- **19 new regression tests:** 9 in the decoder (25 in total) and 10 in the audit (24 in total). They run under each tool's `--self-test`, so the Windows launchers also run them before decoding.
- `tests/run_all.py` runs the suites of tools 01, 02 and 04 in isolated interpreters, plus a smoke test of `logic_isomorphism_check.py` (exit 0 for the same circuit, 2 for a changed flag).
- `.github/workflows/tests.yml` runs `tests/run_all.py` on `ubuntu-latest` and `windows-latest` for Python 3.10–3.14, and for Python 3.8 (the documented minimum) and 3.9 on `ubuntu-22.04` and `windows-latest`, because the newest Ubuntu image has no builds of them. The workflow has read-only permissions and does not keep checkout credentials. No job reaches a device.

### Tool 01

Tool 01 was reviewed against the same themes: bounded input, no silent loss of information, no secrets in output. No change was needed. It refuses non-private addresses, accepts only allowlisted read archives, verifies signatures, and bounds response, header and member sizes. Its nine offline tests now also run in CI.

## Test results

Run in a Linux container on 2026-12-05, from the repository root:

```text
$ python tests/run_all.py
Python 3.13.18 on linux
PASS 01 extraction --self-test (exit 0, expected 0)
     Ran 9 tests in 0.004s
PASS 02 decoding --self-test (exit 0, expected 0)
     Ran 25 tests in 4.582s
PASS 04 validation --self-test (exit 0, expected 0)
     Ran 24 tests in 0.079s
PASS logic_isomorphism_check (same circuit) (exit 0, expected 0)
PASS logic_isomorphism_check (changed flag) (exit 2, expected 2)
5/5 passed
```

- **Linux:** Python 3.11, 3.12 and 3.13 gave the same result.
- **Python 3.8:** the sources parse with the 3.8 grammar, but no 3.8 interpreter was available locally.
- **GitHub Actions, first run:** every test passed on Linux and Windows for Python 3.8–3.14. The only failed job could not install Python 3.9 on `ubuntu-latest` (now Ubuntu 26.04), so 3.9 moved to `ubuntu-22.04`.

The 4.6 seconds of the decoder suite are mostly the default-limit test, which visits 10 million values before refusing.

The audit scenarios were also run against v0.1.0 of the tools (from Git). In each case v0.1.0 gave verdict `isomorphic` and no specific finding:

- duplicate instance ID;
- changed 6001 field 4;
- extra 6003 field;
- swapped formulas;
- a dangling alias on both sides;
- reordered navigation;
- a connection swapped between same-named functions.

v0.1.0 also copied an 8220 password into the audit report and into `--redact` output. v0.2.0 detects each of these cases and keeps the password out.

## Limitations

- v0.2.0 has been verified on synthetic fixtures only. The real-data verification in the step READMEs applies to v0.1.0. The new checks (formula order, decoder diagnostics, function identity, navigation order, all logic fields) can report differences that v0.1.0 did not report for the same files. Review each such finding on its merits: some may be benign artefacts of how Expert writes an export.
- `SENSITIVE_RECORDS` covers the record types whose sensitive content is documented. Unknown record types and embedded files may contain more. Redaction reduces what is in the output; it does not make it safe to publish.
- Structural equality is still not proof of runtime equivalence (see [AUDIT.md](../04-validation/AUDIT.md)).
