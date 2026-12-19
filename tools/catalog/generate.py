"""Rebuild the local TSV of *names only*. Optional, not a build dependency.

Usage: python tools/catalog/generate.py [directory of cached input files]
The pinned snapshots are MIT projects by ByMykel, see docs/CATALOG-LICENSES.txt.
"""
from pathlib import Path
import hashlib
import json
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
API = 'https://raw.githubusercontent.com/ByMykel/CSGO-API/7ed466f27f289ba36735f5460528d50884fa3338/public/api/en/'
LANG = 'https://raw.githubusercontent.com/ByMykel/counter-strike-file-tracker/78b0c003ab803af6e4bdcfaba01455796a83690f/static/'
SOURCES = {
    'lru': (LANG + 'csgo_russian.json', 'e131f80d8ba2d488173ecb9462f0832f8767419d8f1b88b8a2f5db7fc9597cd6'),
    'len': (LANG + 'csgo_english.json', '592b23516235392decb7b3fc0bd0a211673256736cee497874ec3a7ecbc7ff54'),
    'skins': (API + 'skins.json', 'e9dd10f0f7472a8322937ffc3690de6ac65e1924305dc99cca5b7f94bed15432'),
    'crates': (API + 'crates.json', '7b70e0c2a654cbc8e439655a1a184dfd363ca813145dbf8b124bed01dc4b5d88'),
    'graffiti': (API + 'graffiti.json', '485ebc57b9fa707cee1ee4adcbfe11376f168c7c057417d3d1754088bf99b1ee'),
}


def data(key):
    url, digest = SOURCES[key]
    if len(sys.argv) > 1:
        buf = (Path(sys.argv[1]) / key).read_bytes()
    else:
        with urllib.request.urlopen(url, timeout=60) as res:
            buf = res.read()
    if hashlib.sha256(buf).hexdigest() != digest:
        raise ValueError(f'Checksum failed for {key}')
    return json.loads(buf)


ru, en = [{k.lower(): v for k, v in data(f)['lang']['Tokens'].items()} for f in ('lru', 'len')]
paint = {}
for k, v in en.items():
    if k.startswith('paintkit_') and k.endswith('_tag') and k in ru:
        paint.setdefault(v, set()).add(ru[k])

names = {}
for c in reversed(data('crates')):
    name = c.get('market_hash_name')
    if name and (c['type'] == 'Case' or name.endswith(' Terminal')):
        names[name] = ru.get(c['original']['item_name'].lstrip('#').lower(), name)
for s in data('skins'):
    if not s['category']['id'].startswith('csgo_inventory_weapon_category_') or not s['pattern']:
        continue
    base = s['name']
    key = 'paintkit_' + s['pattern']['id'].lower() + '_tag'
    label = s['pattern']['name']
    if en.get(key) == label and key in ru:
        label = ru[key]
    elif len(paint.get(label, [])) == 1:
        label = next(iter(paint[label]))
    for w in s['wears']:
        names[base + ' (' + w['name'] + ')'] = f"{s['weapon']['name']} | {label} ({ru[w['id'].lower()]})"

for g in data('graffiti'):
    name = g.get('market_hash_name')
    if not name or not g.get('color_index'):
        continue
    key = g['original']['item_name'].lstrip('#').lower()
    tint = 'attrib_spraytintvalue_' + str(g['color_index'])
    if tint in ru and key in ru:
        names[name] = f"{ru['csgo_tool_spray']} | {ru[key]} ({ru[tint]})"

with (ROOT / 'ui' / 'items.tsv').open('w', encoding='utf-8', newline='\n') as f:
    for name, local in names.items():
        if any(c in name + local for c in '\t\n\r'):
            raise ValueError('Bad item')
        f.write(name + '\t' + local + '\n')
print(f'{len(names)} market variants')
