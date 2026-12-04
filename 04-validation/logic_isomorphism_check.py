"""Check that the logic of two HomeServer record dumps is the same circuit, independent of instance numbering.

Usage: python logic_isomorphism_check.py reference_records.txt export_stamm.txt

Both inputs are pipe-separated record lines (for example `prg_decode.py --records` output and the
stamm.dat of an Expert HST export). Expert comments and trailing spaces are ignored. Records used:
  6001|instance|module|key|0              logic block instance
  6003|instance|input|x|type|value[|port] input: type 1 constant, 2 communication object, 3 output of another instance
  6004|instance|output|object             output to a communication object
  6005|instance|output|a|b|object|flag    output to an object with a send flag

Since v0.2 this is a thin wrapper around hst_audit.compare_logic. Version 0.1 had a defect: an instance
without a counterpart was left out of the mapping instead of failing the check, so a changed input
binding could still be reported as an exact isomorphism. Exit status: 0 isomorphic, 2 different or
undetermined, 1 error. Read-only.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hst_audit  # noqa: E402  (also loads prg_decode.py)


def load(path):
    text = pathlib.Path(path).read_bytes().decode('latin1')
    return hst_audit.fields_of([line for line in text.splitlines() if line[:4] in hst_audit.LOGIC])


def main(argv):
    if len(argv) != 3:
        sys.exit(__doc__)
    result = hst_audit.compare_logic(load(argv[1]), load(argv[2]))
    print(json.dumps(result, indent=1))
    print('verdict:', result['verdict'])
    return 0 if result['verdict'] == 'isomorphic' else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
