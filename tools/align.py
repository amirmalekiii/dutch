"""Align known sentences to speech in an audio file (silence segments + Whisper ASR + DP).

align(audio, sentences, optional=set(), noise=-35, min_sil=1.0) ->
    list (same order as sentences) of {start, end, score, asr} or None when not found.
"""
import subprocess, json, os, sys, difflib, re
import numpy as np
from segments import speech_segments, silences
from textclean import norm

MODEL = '/home/claude/models/sherpa-onnx-whisper-base'
_rec = None


def recognizer():
    global _rec
    if _rec is None:
        import sherpa_onnx
        _rec = sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=f'{MODEL}/base-encoder.int8.onnx', decoder=f'{MODEL}/base-decoder.int8.onnx',
            tokens=f'{MODEL}/base-tokens.txt', language='nl', task='transcribe', num_threads=2,
            enable_segment_timestamps=True)
    return _rec


def load(path, start, end, sr=16000):
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{start:.3f}', '-to', f'{end:.3f}', '-i', path,
                          '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(pcm, dtype=np.float32)


def asr_segments(path, start, end):
    """Text plus Whisper's own segments as (absolute start time, text)."""
    st = recognizer().create_stream()
    try:
        st.set_option('max_tokens_per_second', '30')
    except Exception:
        pass
    t0 = max(0, start - 0.05)
    st.accept_waveform(16000, load(path, t0, end + 0.05))
    recognizer().decode_stream(st)
    r = st.result
    segs = [(t0 + float(t), x.strip()) for t, x in zip(r.segment_timestamps, r.segment_texts)] if len(r.segment_texts) else []
    return r.text.strip(), segs


def asr(path, start, end):
    return asr_segments(path, start, end)[0]


LETTERS = dict(a='aa', b='bee', c='see', d='dee', e='ee', f='ef', g='gee', h='haa', i='ie', j='jee', k='kaa',
               l='el', m='em', n='en', o='oo', p='pee', q='kuu', r='er', s='es', t='tee', u='uu', v='vee',
               w='wee', x='iks', y='ij', z='zet')


def spell(s):
    # 'P-A-T-R-I-C-K' -> 'pee aa tee er ie see kaa' (how the letters sound)
    return re.sub(r'\b([A-Za-z](?:-[A-Za-z])+)\b',
                  lambda m: ' '.join(LETTERS.get(c.lower(), c) for c in m.group(1).split('-')), s)


def sim(a, b):
    a, b = norm(spell(a)), norm(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def align(audio, sentences, optional=(), noise=-35, min_sil=1.0, max_k=3, max_l=8, max_gap=1.2, pauses=False):
    if pauses:
        max_gap = 15.0   # the publisher cuts long sentences into chunks with long repeat-pauses
    segs = speech_segments(audio, noise, min_sil)
    got = [asr_segments(audio, s, e) for s, e in segs]
    texts = [g[0] for g in got]
    wsegs = [g[1] for g in got]
    N, M = len(sentences), len(segs)
    NEG = -1e9
    dp = [[NEG] * (M + 1) for _ in range(N + 1)]
    bp = [[None] * (M + 1) for _ in range(N + 1)]
    dp[0][0] = 0.0
    for i in range(N + 1):
        for j in range(M + 1):
            cur = dp[i][j]
            if cur == NEG:
                continue
            if i < N:  # sentence not spoken
                pen = 0.05 if i in optional else 0.35
                if cur - pen > dp[i + 1][j]:
                    dp[i + 1][j], bp[i + 1][j] = cur - pen, (i, j, 'skip_s')
            if j < M:  # extra segment (title, noise)
                title = j == 0 and len(texts[0].split()) <= 4 and re.search(r'\d|stuk|dialo|hoof', texts[0].lower())
                pen = 0.05 if title else 0.3
                if cur - pen > dp[i][j + 1]:
                    dp[i][j + 1], bp[i][j + 1] = cur - pen, (i, j, 'skip_g')
            for k in range(1, max_k + 1):
                if i + k > N:
                    break
                stext = ' '.join(sentences[i:i + k])
                for l in range(1, max_l + 1):
                    if j + l > M or (l > 1 and segs[j + l - 1][0] - segs[j + l - 2][1] > max_gap):
                        break
                    gtext = ' '.join(texts[j:j + l])
                    g = sim(stext, gtext) - 0.25 - 0.04 * (k - 1 + l - 1)
                    if cur + g > dp[i + k][j + l]:
                        dp[i + k][j + l], bp[i + k][j + l] = cur + g, (i, j, 'match')
    # backtrack
    res = [None] * N
    i, j = N, M
    while (i, j) != (0, 0):
        pi, pj, kind = bp[i][j]
        if kind == 'match':
            k, l = i - pi, j - pj
            start, end = segs[pj][0], segs[j - 1][1]
            gtext = ' '.join(texts[pj:j])
            if k == 1:
                res[pi] = {'start': start, 'end': end, 'score': round(sim(sentences[pi], gtext), 2), 'asr': gtext,
                           'parts': [list(x) for x in segs[pj:j]]}
            else:
                ws = [w for q in range(pj, j) for w in wsegs[q]]
                parts = split_span(audio, start, end, sentences[pi:i], noise, ws)
                for q, (s2, e2) in enumerate(parts):
                    res[pi + q] = {'start': s2, 'end': e2, 'score': round(sim(' '.join(sentences[pi:i]), gtext), 2),
                                   'asr': gtext, 'split': True}
        i, j = pi, pj
    return res, segs, texts


def split_span(audio, start, end, sents, noise, wsegs=None):
    """Split one speech span into len(sents) parts. Prefer Whisper's segment starts whose preceding
    text matches the expected sentences; otherwise use the pauses closest to text proportions."""
    k = len(sents)
    if wsegs and len(wsegs) >= k:
        cuts, last = [], start
        for q in range(k - 1):
            want = ' '.join(sents[:q + 1])
            best, best_s = None, -1
            for m in range(1, len(wsegs)):
                t = wsegs[m][0]
                if t <= last + 0.2 or t >= end - 0.2:
                    continue
                sc = sim(want, ' '.join(w[1] for w in wsegs[:m]))
                if sc > best_s:
                    best, best_s = t, sc
            if best is None or best_s < 0.5:
                cuts = None
                break
            cuts.append(best)
            last = best
        if cuts:
            bounds = [start] + cuts + [end]
            return [(round(bounds[q], 3), round(bounds[q + 1], 3)) for q in range(k)]
    gaps = []
    for s, e in silences(audio, noise, 0.2):
        if e is not None and start < s and e < end:
            gaps.append(((s + e) / 2, e - s))
    lens = [max(1, len(norm(x)) + 5 * sum(c.isdigit() for c in x)) for x in sents]  # digits are long when spoken
    total = sum(lens)
    cuts, acc = [], 0
    for q in range(k - 1):
        acc += lens[q]
        target = start + (end - start) * acc / total
        cand = [g for g in gaps if not cuts or g[0] > cuts[-1] + 0.3]
        if cand:
            best = min(cand, key=lambda g: abs(g[0] - target) - 0.6 * g[1])
            cuts.append(best[0])
        else:
            cuts.append(target)
    bounds = [start] + cuts + [end]
    return [(round(bounds[q], 3), round(bounds[q + 1], 3)) for q in range(k)]


if __name__ == '__main__':
    job = json.load(open(sys.argv[1]))
    res, segs, texts = align(job['audio'], job['sentences'], set(job.get('optional', [])),
                             job.get('noise', -35), job.get('min_sil', 1.0))
    json.dump({'result': res, 'segments': segs, 'asr': texts}, open(sys.argv[2], 'w'), ensure_ascii=False, indent=1)
