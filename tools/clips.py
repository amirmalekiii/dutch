"""Cut aligned sentences into small MP3 clips.

usage: python3 -I clips.py SRC_FILES ALIGN_DIR OUT_DIR CH [CH ...]
writes OUT_DIR/<id>.mp3 and OUT_DIR/index.json: {"<ch>/<kind>/<i>": {"id", "dur"}}
kinds: dialogue (unit index), q (drill question n-1), a (drill answer n-1), listening (sentence index)
"""
import sys, os, json, subprocess
from concurrent.futures import ThreadPoolExecutor

SRC, AL, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
idx_path = os.path.join(OUT, 'index.json')
index = json.load(open(idx_path)) if os.path.exists(idx_path) else {}
jobs = []


def plan(ch, kind, prefix, name, pick=lambda i: i, keep=lambda i: True):
    p = os.path.join(AL, f'ch{ch}_{name}.json')
    if not os.path.exists(p):
        return
    d = json.load(open(p))
    for key in [x for x in index if x.startswith(f'{ch}/{kind}/')]:
        del index[key]   # drop stale entries from an earlier cut
    src = os.path.join(SRC, d['audio'])
    res = d['result']
    spans = [(r['start'], r['end']) if r and not r.get('audio') else None for r in res]
    for i, r in enumerate(res):
        if not r or not keep(i):
            continue
        if r.get('audio'):   # sentence taken from another recording (manual fix)
            cid = f'{prefix}{ch:02d}{pick(i):03d}'
            start, end = max(0, r['start'] - 0.12), r['end'] + 0.2
            jobs.append((os.path.join(SRC, r['audio']), start, end, os.path.join(OUT, cid + '.mp3')))
            index[f'{ch}/{kind}/{pick(i)}'] = {'id': cid, 'dur': round(end - start, 2)}
            continue
        prev_end = max([s[1] for s in spans[:i] if s] or [0])
        nxt = [s[0] for s in spans[i + 1:] if s]
        next_start = min(nxt) if nxt else r['end'] + 1
        pad_in, pad_out = (0.03, 0.05) if r.get('split') else (0.12, 0.2)
        start = max(r['start'] - pad_in, (prev_end + r['start']) / 2 if prev_end > r['start'] - pad_in else 0)
        end = min(r['end'] + pad_out, (r['end'] + next_start) / 2 if next_start < r['end'] + pad_out else 1e9)
        k = pick(i)
        cid = f'{prefix}{ch:02d}{k:03d}'
        parts = r.get('parts') or []
        if len(parts) > 1 and any(parts[q + 1][0] - parts[q][1] > 1.2 for q in range(len(parts) - 1)):
            # chunked long sentence (pause version): join the speech parts with short gaps
            pspans = [(max(0, a - 0.08), b + 0.12) for a, b in parts]
            jobs.append((src, pspans, None, os.path.join(OUT, cid + '.mp3')))
            index[f'{ch}/{kind}/{k}'] = {'id': cid, 'dur': round(sum(b - a for a, b in pspans) + 0.35 * (len(pspans) - 1), 2)}
            continue
        jobs.append((src, max(0, start), end, os.path.join(OUT, cid + '.mp3')))
        index[f'{ch}/{kind}/{k}'] = {'id': cid, 'dur': round(end - start, 2)}


def cut(job):
    src, start, end, out = job
    if end is None:   # list of spans to join
        n = len(start)
        flt = ';'.join(f'[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,'
                       f'afade=t=out:st={max(0, b - a - 0.05):.3f}:d=0.05,apad=pad_dur=0.35[p{q}]' for q, (a, b) in enumerate(start))
        flt += ';' + ''.join(f'[p{q}]' for q in range(n)) + f'concat=n={n}:v=0:a=1[out]'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-filter_complex', flt, '-map', '[out]',
                        '-ac', '1', '-ar', '24000', '-b:a', '48k', out], check=True)
        return
    dur = end - start
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{start:.3f}', '-to', f'{end:.3f}', '-i', src,
                    '-af', f'afade=t=in:d=0.02,afade=t=out:st={max(0, dur - 0.05):.3f}:d=0.05',
                    '-ac', '1', '-ar', '24000', '-b:a', '48k', out], check=True)


for ch in [int(c) for c in sys.argv[4:]]:
    plan(ch, 'dialogue', 'd', 'dialogue')
    plan(ch, 'q', 'q', 'drillsQ')
    plan(ch, 'a', 'a', 'drillsQA', pick=lambda i: i // 2, keep=lambda i: i % 2 == 1)
    plan(ch, 'listening', 'l', 'listening')

with ThreadPoolExecutor(4) as ex:
    list(ex.map(cut, jobs))
json.dump(index, open(idx_path, 'w'), indent=0)
size = sum(os.path.getsize(j[3]) for j in jobs)
print(f'{len(jobs)} clips, {size / 1e6:.1f} MB, {sum(v["dur"] for v in index.values()):.0f}s audio')
