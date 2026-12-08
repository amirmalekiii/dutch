"""Align sentences to audio for chapters; write work/align/chN_kind.json and a short report.

usage: python3 -I cut_ch.py SRC_FILES RAW_JSON OUT_DIR CH [CH ...]
"""
import sys, os, json, time, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align import align
from textclean import dialogue_units

SRC, RAW, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
raw = json.load(open(RAW))


KINDS = set(filter(None, os.environ.get('KINDS', '').split(',')))


def run(name, audio_rel, sentences, optional=(), min_sil=1.0):
    if not audio_rel or not sentences or (KINDS and name.split('_', 1)[1] not in KINDS):
        return
    out = os.path.join(OUT, name + '.json')
    if os.path.exists(out) and not os.environ.get('FORCE'):
        old = json.load(open(out))
        if old['audio'] == audio_rel and old['sentences'] == sentences:
            print(f'{name}: unchanged, skipped')
            return
    t0 = time.time()
    res, segs, texts = align(os.path.join(SRC, audio_rel), sentences, set(optional), -35, min_sil,
                             pauses='pauzes' in audio_rel)
    json.dump({'audio': audio_rel, 'sentences': sentences, 'result': res, 'segments': segs, 'asr': texts},
              open(os.path.join(OUT, name + '.json'), 'w'), ensure_ascii=False, indent=1)
    found = sum(1 for r in res if r)
    req = [i for i in range(len(sentences)) if i not in optional]
    miss = [i for i in req if not res[i]]
    low = [i for i in req if res[i] and res[i]['score'] < 0.6]
    print(f'{name}: {found}/{len(sentences)} matched, segs={len(segs)}, missing={len(miss)}, low={len(low)} ({time.time() - t0:.0f}s)')
    used = [any(r and r['start'] <= s + 0.01 and r['end'] >= e - 0.01 for r in res) for s, e in segs]
    for g, u in enumerate(used):
        if not u:
            print(f'   unused seg {g} {segs[g][1] - segs[g][0]:.1f}s: {texts[g][:70]!r}')
    for i in miss + low:
        r = res[i]
        print(f'   [{i}] {sentences[i][:60]!r} -> {(r or {}).get("asr", "")[:60]!r} {(r or {}).get("score")}')


for n in sys.argv[4:]:
    ch = raw[n]
    af = ch['audioFiles']
    units = [u for u in dialogue_units(ch['dialogue']['turns']) if re.search(r'\w', u['nl'])] if ch['dialogue'] else []
    sents = [u['nl'] for u in units]
    opt = [i for i, u in enumerate(units) if u['narration']]
    if not units:
        print(f'ch{n}: no dialogue text yet')
    elif af['dialoguePauses']:
        run(f'ch{n}_dialogue', af['dialoguePauses'][0], sents, opt, 1.0)
    else:
        run(f'ch{n}_dialogue', [a for a in af['dialogue'] if 'dialoog.mp3' in a][0], sents, opt, 0.3)
    qs = [d['q'] for d in ch['drills']]
    if af['drillsQ']:
        run(f'ch{n}_drillsQ', af['drillsQ'][0], qs, (), 1.0)
    if af['drillsQA']:
        qa = [x for d in ch['drills'] for x in (d['q'], d['a'])]
        run(f'ch{n}_drillsQA', af['drillsQA'][0], qa, (), 0.5 if int(n) < 3 else 0.3)
    if ch['listening']:
        if af['listeningPauses']:
            run(f'ch{n}_listening', af['listeningPauses'][0], ch['listening'], (), 1.0)
        elif af['listening']:
            run(f'ch{n}_listening', af['listening'][0], ch['listening'], (), 0.3)
