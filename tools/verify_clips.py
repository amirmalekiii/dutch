"""ASR-check every clip against its expected sentence. usage: verify_clips.py RAW_JSON CLIPS_DIR [CH ...]"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align import asr, sim
from segments import duration
from textclean import dialogue_units
import re
raw = json.load(open(sys.argv[1])); CL = sys.argv[2]
ix = json.load(open(os.path.join(CL, 'index.json')))
bad = 0
ONLY = set(sys.argv[3:])
for key, v in sorted(ix.items()):
    ch, kind, i = key.split('/'); i = int(i); c = raw[ch]
    if ONLY and ch not in ONLY:
        continue
    if kind == 'dialogue':
        units = [u for u in dialogue_units(c['dialogue']['turns']) if re.search(r'\w', u['nl'])]
        exp = units[i]['nl']
    elif kind == 'q': exp = c['drills'][i]['q']
    elif kind == 'a': exp = c['drills'][i]['a']
    else: exp = c['listening'][i]
    p = os.path.join(CL, v['id'] + '.mp3')
    got = asr(p, 0, duration(p))
    s = sim(exp, got)
    if s < 0.6:
        bad += 1
        print(f'{key:16} {s:.2f} exp={exp[:50]!r} got={got[:50]!r}')
print('checked', len(ix), 'low:', bad)
