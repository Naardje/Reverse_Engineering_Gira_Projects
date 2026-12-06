#!/usr/bin/env python3
"""Which Gira Expert version compiled a HomeServer project, and which Expert to use to rebuild it.

Evidence used (all from the decoded runtime records or an HST, nothing is sent anywhere):
  * the record layout: the number of fields of each record type changes between Expert versions; the
    layout of Expert 4.4 (build 4.4.0.150929) is known from a real PRG.DAT and from the vendor sample
    project compiled by that version (identical layouts);
  * the firmware build in an HST (VERSION.DAT, e.g. 145 for Expert 4.4);
  * the compile time (record 1005), an upper bound for the version in use.

Expert rebuilds projects of older versions, so the recommendation is the verified profile whose layout
matches, else the oldest known newer version. Only Expert 4.4 is verified (installer checksums, compile
environment, sample project); other versions are listed with their official download page and are used only
with an installer the user supplies and confirms (see expert_env.py setup --installer).

Usage: versions.py <prg_decode folder | PRG.DAT | HST>  -> JSON report on stdout
"""
import datetime
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import prg_to_hs3  # noqa: E402

# Record type -> number of fields (record code included) as compiled by Expert 4.4 (a real PRG.DAT and the vendor
# sample project; a tuple where the count depends on the content).
# 8117 has 6 or 7 fields: both occur in the vendor sample project compiled by Expert 4.4 (firmware 145).
LAYOUT_44 = {
    '1005': 2, '1040': 14, '1072': 3, '4000': 22, '4002': 3, '4005': 43, '4010': 3, '4011': 8, '4044': 5, '4047': 3, '4048': 9,
    '4049': 3, '4070': 6, '4100': 6, '4101': 7, '4110': 2, '4111': 6, '4120': 11, '4121': 4, '4122': 8, '5001': 7,
    '5002': 4, '5003': 5, '5004': 6, '5012': 10, '6001': 5, '6003': (6, 7), '6004': 4, '6005': (6, 7), '8001': 4,
    '8005': 25, '8006': 6, '8007': 9, '8012': 8, '8013': 9, '8014': 11, '8015': 3, '8016': 7, '8017': 13, '8018': 7,
    '8019': 6, '8020': (6, 7), '8021': 5, '8022': (4, 6, 7, 11), '8023': 3, '8024': 10, '8035': 5, '8036': 7,
    '8037': 12, '8038': 17, '8040': 4, '8041': 6, '8043': 4, '8044': 9, '8053': 20, '8054': 5, '8055': 4, '8059': 6,
    '8061': 24, '8062': 8, '8065': 4, '8068': 12, '8073': 17, '8074': 5, '8080': 7, '8081': 8, '8090': 26,
    '8091': 12, '8092': 23, '8093': 18, '8094': 15, '8115': 4, '8116': 4, '8117': (6, 7), '8118': 3, '8119': 9,
    '8120': 6, '8121': 4, '8122': 3, '8130': 5, '8131': 6, '8132': 9, '8160': 4, '8180': 17, '8210': 2, '8220': 8,
    '8301': 2,
}

PROFILES = {
    '4.4': {
        'build': '4.4.0.150929', 'firmware': '145', 'verified': True, 'layout': LAYOUT_44,
        'released': '2015-09-29', 'program_folder': 'HS+FS Experte 4.4',
        'download_page': 'https://partner.gira.de/service/download/index.html?aid=100',
        'zip_sha256': '92776d2148517b517f97f164c848a1f496ce33fac5221ff6c897ca735c72cb6a',
        'setup': 'gira_Experte_Setup_v4.4.0.exe',
        'setup_sha256': 'cbc5b22d341389f42de1e25178084b912ef7507042f393a702bc696b39649053',
    },
    '4.12': {
        'build': '4.12.0', 'verified': False, 'released': '2023-08-30', 'program_folder': 'HS+FS Experte 4.12',
        'download_page': 'https://download.gira.de/en',
    },
    '4.13': {
        'build': '4.13.0.250731', 'firmware': '207', 'verified': False, 'released': '2025-10-01', 'program_folder': 'HS+FS Experte 4.13',
        'download_page': 'https://www.partner.gira.com/en/service/download/index.html?id=3501',
        'release_notes': 'https://partner.gira.de/data3/ReleasenotesExperteV4.13.0-en.pdf',
    },
}


def _key(v):
    return tuple(int(x) for x in v.split('.'))


def layout_differences(records, layout):
    """[(code, fields seen, fields expected)] for record types whose field count differs from the layout."""
    seen = {}
    for line in records:
        f, _ = prg_to_hs3.prg_decode.split_record(line)
        seen.setdefault(f[0], set()).add(len(f))
    out = []
    for code, counts in sorted(seen.items(), key=lambda x: int(x[0]) if x[0].isdigit() else 0):
        want = layout.get(code)
        if want is None:
            out.append((code, sorted(counts), 'record type not compiled by this version'))
            continue
        allowed = set(want) if isinstance(want, tuple) else {want}
        if not counts <= allowed:
            out.append((code, sorted(counts), sorted(allowed)))
    return out


def detect(records, files):
    report = {'firmware': None, 'compiled': None, 'layout': {}, 'recommended': None, 'notes': []}
    raw = files.get('VERSION.DAT')
    if raw:
        report['firmware'] = raw.decode('latin-1').strip()
    stamp = next((l.split('|', 1)[1].strip('"') for l in records if l.startswith('1005|')), '')
    try:
        report['compiled'] = datetime.datetime.strptime(stamp[:8], '%Y%m%d').date().isoformat()
    except ValueError:
        pass
    for version, prof in PROFILES.items():
        if 'layout' in prof:
            report['layout'][version] = [{'record': c, 'fields': s, 'expected': e}
                                         for c, s, e in layout_differences(records, prof['layout'])]
    matching = [v for v, d in report['layout'].items() if not d]
    by_fw = [v for v, p in PROFILES.items() if report['firmware'] and p.get('firmware') == report['firmware']]
    if matching:
        report['recommended'] = sorted(matching, key=_key)[0]
    elif by_fw:
        report['recommended'] = by_fw[0]
    else:
        newer = sorted((v for v in PROFILES if _key(v) > (4, 4)), key=_key)
        report['recommended'] = newer[-1] if newer else None
        report['notes'].append('the record layout differs from every verified profile: compiled by another Expert '
                               'version; a newer version is recommended (Expert opens projects of older versions)')
    if report['compiled']:
        released = [v for v, p in PROFILES.items() if p.get('released', '9999') <= report['compiled']]
        if released:
            report['notes'].append('versions already released when the project was compiled: %s'
                                   % ', '.join(sorted(released, key=_key)))
    prof = PROFILES.get(report['recommended'] or '', {})
    if prof and not prof.get('verified'):
        report['notes'].append('Expert %s is not verified by this repository: download it yourself from %s and '
                               'pass the installer to expert_env.py setup --installer; checks and record mappings '
                               'were measured on 4.4' % (report['recommended'], prof['download_page']))
    return report


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 1
    records, files = prg_to_hs3.load_input(argv[0])
    print(json.dumps(detect(records, files), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
