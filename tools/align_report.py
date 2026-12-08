"""Summarise alignment files: usage align_report.py ALIGN_DIR CH [CH ...]"""
import json, glob, sys
for n in sys.argv[2:]:
    for f in sorted(glob.glob(f'{sys.argv[1]}/ch{n}_*.json')):
        d = json.load(open(f)); res = d['result']; S = d['sentences']; segs = d['segments']
        miss = [i for i, r in enumerate(res) if not r]; low = [i for i, r in enumerate(res) if r and r['score'] < 0.6]
        used = [any(r and r['start'] <= s + 0.01 and r['end'] >= e - 0.01 for r in res) for s, e in segs]
        print(f"{f.split('/')[-1]}: {len(S) - len(miss)}/{len(S)} segs={len(segs)} low={len(low)}")
        for g, u in enumerate(used):
            if not u and g > 0: print(f"   unused seg {g} {segs[g][1] - segs[g][0]:.1f}s {d['asr'][g][:60]!r}")
        for i in miss + low: print(f"   [{i}] {S[i][:55]!r} -> {(res[i] or {}).get('asr', '')[:55]!r} {(res[i] or {}).get('score')}")
