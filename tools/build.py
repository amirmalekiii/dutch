"""Assemble the encrypted offline app into DIST.

usage: python3 -I build.py SRC_FILES WORK_DIR CONTENT_DIR APP_DIR DIST CH [CH ...]
WORK_DIR has raw.json, clips/ (+index.json) and secret.json {password, salt, iterations}.
"""
import sys, os, re, json, hashlib, hmac, shutil, subprocess, importlib.util, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textclean import dialogue_units, norm
from lexicon import build as build_lexicon
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

SRC, WORK, CONTENT, APP, DIST = sys.argv[1:6]
CHAPTERS = [int(c) for c in sys.argv[6:]]
APP_VERSION = '1.1.0'
TITLES = {1: ('In de cursus Nederlands', 'In the Dutch course'), 2: ('In de kantine', 'In the canteen'),
          3: ('In het café', 'In the café'), 4: ('Op straat', 'In the street'), 5: ('Op de markt', 'At the market'),
          6: ('In een restaurant', 'In a restaurant'), 7: ('In een kledingwinkel', 'In a clothes shop'),
          8: ('Bij een bezichtiging', 'At a house viewing'), 9: ('Bij de huisarts', 'At the GP'),
          10: ('Bij de fietsenmaker', 'At the bike shop'), 11: ('Op een verjaardag', 'At a birthday party'),
          12: ('In een hotel', 'In a hotel'), 13: ('In de sportschool', 'At the gym'),
          14: ('In een cultureel centrum', 'In a cultural centre'), 15: ('Op het werk', 'At work'), 16: ('Thuis', 'At home')}


def load_module(path):
    spec = importlib.util.spec_from_file_location(os.path.basename(path)[:-3], path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


raw = json.load(open(os.path.join(WORK, 'raw.json')))
clips = json.load(open(os.path.join(WORK, 'clips', 'index.json')))
TR, NOTES, LEX_EXTRA, GRAMMAR = {}, {}, [], []
for f in sorted(os.listdir(CONTENT)):
    if f.endswith('.py'):
        m = load_module(os.path.join(CONTENT, f))
        TR.update(getattr(m, 'TR', {}))
        NOTES.update(getattr(m, 'NOTES', {}))
        LEX_EXTRA += getattr(m, 'LEX_EXTRA', [])
        GRAMMAR += [g for g in getattr(m, 'GRAMMAR', []) if g['ch'] in CHAPTERS]

secret = json.load(open(os.path.join(WORK, 'secret.json')))
kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=64, salt=bytes.fromhex(secret['salt']), iterations=secret['iterations'])
km = kdf.derive(secret['password'].encode())
ENC_KEY, IV_KEY = km[:32], km[32:]   # first 32 bytes == the 256-bit key WebCrypto derives
aes = AESGCM(ENC_KEY)


def enc(plain):
    iv = hmac.new(IV_KEY, plain, hashlib.sha256).digest()[:12]   # deterministic -> unchanged files keep their name
    return iv + aes.encrypt(iv, plain, None)


if os.path.exists(DIST):
    shutil.rmtree(DIST)
os.makedirs(os.path.join(DIST, 'a'))
os.makedirs(os.path.join(DIST, 'c'))
files = []


def put(folder, plain):
    blob = enc(plain)
    name = f'{folder}/{hashlib.sha256(blob).hexdigest()[:20]}.bin'
    p = os.path.join(DIST, name)
    if not os.path.exists(p):
        open(p, 'wb').write(blob)
        files.append(name)
    return name


errors = []
audio = {}          # logical id -> encrypted file


def clip_audio(key):
    c = clips.get(key)
    if not c:
        return None
    aid = c['id']
    if aid not in audio:
        audio[aid] = put('a', open(os.path.join(WORK, 'clips', aid + '.mp3'), 'rb').read())
    return aid


def word_audio(path):
    """Re-encode a book word clip to small mono MP3 (cached) and register it."""
    aid = 'w' + hashlib.sha1(path.encode()).hexdigest()[:10]
    if aid not in audio:
        out = os.path.join(WORK, 'wordclips', aid + '.mp3')
        if not os.path.exists(out):
            os.makedirs(os.path.dirname(out), exist_ok=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', os.path.join(SRC, path), '-af',
                            'silenceremove=start_periods=1:start_threshold=-45dB,areverse,'
                            'silenceremove=start_periods=1:start_threshold=-45dB,areverse,apad=pad_dur=0.15',
                            '-ac', '1', '-ar', '24000', '-b:a', '48k', out], check=True)
        audio[aid] = put('a', open(out, 'rb').read())
    return aid


# ---------------------------------------------------------------- sentences
S = {}             # id -> sentence
review_of = {}     # normalised text -> first sentence id (shared review card)


def add_sentence(sid, nl, ch, kind, sp=None, narration=False, aud=None):
    en = TR.get(nl)
    if en is None and not narration:
        errors.append(f'no translation: {nl!r}')
    s = {'nl': nl, 'en': en or '', 'ch': ch, 'k': kind}
    if sp:
        s['sp'] = sp
    if narration:
        s['n'] = 1
    if aud:
        s['a'] = aud
    if nl in NOTES:
        s['note'] = NOTES[nl]
    if not narration:
        key = norm(nl)
        if key in review_of:
            s['r'] = review_of[key]          # same sentence elsewhere: share its review card
            if aud and 'a' not in S[review_of[key]]:
                S[review_of[key]]['a'] = aud
        else:
            review_of[key] = sid
    S[sid] = s
    return sid


chapters = []
for n in CHAPTERS:
    c = raw[str(n)]
    units = [u for u in dialogue_units(c['dialogue']['turns']) if re.search(r'\w', u['nl'])]
    dlg = []
    for i, u in enumerate(units):
        sid = f'c{n}d{i}'
        add_sentence(sid, u['nl'], n, 'd', u['sp'], u['narration'], clip_audio(f'{n}/dialogue/{i}'))
        dlg.append(sid)
    drills = []
    for i, d in enumerate(c['drills']):
        q = add_sentence(f'c{n}q{i}', d['q'], n, 'q', aud=clip_audio(f'{n}/q/{i}'))
        a = add_sentence(f'c{n}a{i}', d['a'], n, 'a', aud=clip_audio(f'{n}/a/{i}'))
        drills.append([q, a])
    lsp = c.get('listeningSp') or [None] * len(c['listening'])
    lis = [add_sentence(f'c{n}l{i}', t, n, 'l', sp=lsp[i], aud=clip_audio(f'{n}/listening/{i}')) for i, t in enumerate(c['listening'])]
    speakers = []
    for sid in dlg:
        for sp in (S[sid].get('sp') or '').split(' en '):   # "Susy en Andres" -> both
            if sp and sp not in speakers:
                speakers.append(sp)
    chapters.append({'n': n, 'title': TITLES[n][0], 'en': TITLES[n][1], 'dialogueTitle': c['dialogue']['title'],
                     'dialogue': dlg, 'speakers': speakers, 'drills': drills, 'listening': lis,
                     'grammar': [g['id'] for g in GRAMMAR if g['ch'] == n]})

# ---------------------------------------------------------------- lexicon + tokens
lex = build_lexicon(raw, CHAPTERS, LEX_EXTRA)
for s in S.values():
    s['t'] = lex.tokens(s['nl'])
used = sorted({t[1] for s in S.values() for t in s['t'] if t[1] is not None and t[1] >= 0})
remap = {old: new for new, old in enumerate(used)}
L = []
for old in used:
    e = dict(lex.entries[old])
    if 'audio' in e:
        e['a'] = word_audio(e.pop('audio'))
    e.pop('ch', None)
    L.append(e)
for s in S.values():
    s['t'] = [[t, remap[e]] if e is not None and e >= 0 else ([t, -1] if e == -1 else [t]) for t, e in s['t']]

# ---------------------------------------------------------------- grammar
by_text = {norm(s['nl']): sid for sid, s in S.items() if 'a' in s}
G = []
for g in GRAMMAR:
    gg = {k: g[k] for k in ('id', 'ch', 'title', 'body')}
    gg['examples'] = []
    for t in g['examples']:
        sid = review_of.get(norm(t))
        if sid:
            gg['examples'].append(sid)
        else:
            errors.append(f'grammar example not found: {t!r}')
    gg['ex'] = []
    for i, x in enumerate(g['ex']):
        x = dict(x, id=f"{g['id']}-{i}")
        ans = x['opts'][x['a']] if x['type'] == 'choice' else x['a'][0]
        full = x['q'].replace('___', ans) if x['type'] == 'choice' else ans
        sid = by_text.get(norm(full))
        if sid:
            x['s'] = sid
        x['full'] = full
        gg['ex'].append(x)
    G.append(gg)

content = {'v': APP_VERSION, 'built': time.strftime('%Y-%m-%d'), 'chapters': chapters, 's': S, 'lex': L, 'g': G,
           'audio': audio}
cfile = put('c', json.dumps(content, ensure_ascii=False, separators=(',', ':')).encode())

# ---------------------------------------------------------------- static app
for f in os.listdir(APP):
    p = os.path.join(APP, f)
    if os.path.isfile(p):
        shutil.copy(p, os.path.join(DIST, f))
    elif os.path.isdir(p):
        shutil.copytree(p, os.path.join(DIST, f))
meta = {'v': APP_VERSION, 'content': cfile, 'salt': secret['salt'], 'iter': secret['iterations']}
json.dump(meta, open(os.path.join(DIST, 'meta.json'), 'w'))
static = sorted(os.path.relpath(os.path.join(r, f), DIST).replace(os.sep, '/')
                for r, _, fs in os.walk(DIST) for f in fs if not f.startswith('sw.js'))
cache_id = hashlib.sha256(json.dumps(static).encode() + b''.join(open(os.path.join(DIST, f), 'rb').read()
                                                                 for f in static if not f.startswith(('a/', 'c/')))).hexdigest()[:10]
sw = open(os.path.join(APP, 'sw.template.js')).read() if os.path.exists(os.path.join(APP, 'sw.template.js')) else None
os.remove(os.path.join(DIST, 'sw.template.js'))
static = [f for f in static if f != 'sw.template.js']
open(os.path.join(DIST, 'sw.js'), 'w').write(
    sw.replace('__VERSION__', f'{APP_VERSION}-{cache_id}').replace('__FILES__', json.dumps(['./'] + static)))

total = sum(os.path.getsize(os.path.join(DIST, f)) for f in static)
nrev = sum(1 for s in S.values() if 'r' not in s and 'n' not in s)
print(f'built v{APP_VERSION}-{cache_id}: {len(S)} sentences ({nrev} review cards), {len(L)} words, '
      f'{len(G)} grammar topics, {sum(len(g["ex"]) for g in G)} exercises, {len(audio)} audio, '
      f'{len(static)} files, {total / 1e6:.1f} MB')
no_audio = [sid for sid, s in S.items() if 'a' not in s and 'n' not in s and 'r' not in s]
print('sentences without audio:', len(no_audio), no_audio[:30])
if errors:
    print('ERRORS:')
    print('\n'.join(errors))
    sys.exit(1)
