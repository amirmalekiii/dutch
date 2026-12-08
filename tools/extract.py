"""Extract dialogue, drills, intensief luisteren and vocabulary for given chapters.

usage: python3 -I extract.py SRC_FILES_DIR OUT_JSON CH [CH ...]
SRC_FILES_DIR is the 'files' folder made by the NT2 School downloader (untrusted data).
"""
import sys, os, re, json, glob, subprocess, unicodedata
import docx

SRC, OUT = sys.argv[1], sys.argv[2]
CHAPTERS = [int(c) for c in sys.argv[3:]]
OVERRIDE = os.environ.get('NIG_OVERRIDE', '')  # folder with dialogue_chNN.txt for chapters without a dialogue PDF

FOOTER = re.compile(r'Nederlands in gang ©|^\s*\d+/\d+\s*$|markeringen uitspraak')
SPEAKER = re.compile(r'^([A-Z][\w\s.\'-]{0,24}?):\s{2,}(.*)$')


def pdftext(path):
    return subprocess.run(['pdftotext', '-layout', path, '-'], capture_output=True, text=True, check=True).stdout


def chdir(n):
    d = glob.glob(os.path.join(SRC, f'{n:02d}-*'))
    return d[0] if d else None


def find(n, pattern):
    d = chdir(n)
    hits = sorted(glob.glob(os.path.join(d, '**', pattern), recursive=True)) if d else []
    return hits


ABBREV = re.compile(r'\b(mevr|dhr|bijv|enz|o\.a|ca|nr)\.$', re.I)


def split_sentences(text):
    """Split a turn into sentences; keeps '11.00 uur', '4-11-2005' etc. intact."""
    text = re.sub(r'\s+', ' ', text).strip()
    out, cur = [], ''
    i = 0
    while i < len(text):
        ch = text[i]
        cur += ch
        if ch in '.?!' and (i + 1 == len(text) or text[i + 1] == ' '):
            # gather trailing quotes/brackets
            if not ABBREV.search(cur):
                out.append(cur.strip())
                cur = ''
        i += 1
    if cur.strip():
        out.append(cur.strip())
    return out


def parse_dialogue(path):
    lines = (open(path, encoding='utf-8').read() if path.endswith('.txt') else pdftext(path)).splitlines()
    turns, header_done = [], False
    title = None
    for raw in lines:
        if not raw.strip() or FOOTER.search(raw):
            continue
        s = raw.rstrip()
        if title is None and re.match(r'^\s*\d+\.\d+\s+Dialoog', s):
            title = s.strip()
            continue
        if re.search(r'gemarkeerd\.?\s*$', s):
            continue
        m = SPEAKER.match(s.strip())
        if m:
            turns.append({'sp': m.group(1).strip(), 'text': m.group(2).strip()})
        elif re.match(r'^\s{4,}\S', raw) and turns and turns[-1]['sp']:
            turns[-1]['text'] += ' ' + s.strip()
        elif turns and turns[-1]['sp'] is None and not re.search(r'[.!?:)]$', turns[-1]['text']) and s.strip()[:1].islower():
            turns[-1]['text'] += ' ' + s.strip()  # narration wrapped over two lines
        else:
            turns.append({'sp': None, 'text': s.strip()})  # narration / scene
    for t in turns:
        t['sentences'] = split_sentences(t['text']) if t['sp'] else [t['text']]
    return {'title': title, 'turns': turns}


def parse_numbered_pairs(path):
    """Numbered question | answer rows; handles wrapped lines and long questions by column position."""
    lines = [l for l in pdftext(path).splitlines() if l.strip() and not FOOTER.search(l) and not re.match(r'^\s*Hoofdstuk\s+\d+', l)]
    cols = []
    for l in lines:
        m = re.match(r'^(\s*\d{1,2}\s+)(.+?)(\s{2,})(\S.*)$', l)
        if m:
            cols.append(len(m.group(1)) + len(m.group(2)) + len(m.group(3)))
    if not cols:
        return []
    acol = max(set(cols), key=cols.count)

    def split(l):
        k = acol
        if k < len(l) and l[k - 1] != ' ' and l[k] != ' ':
            back = max(l.rfind('? ', 0, k), l.rfind('. ', 0, k), l.rfind('! ', 0, k))
            if back >= k - 14:
                return l[:back + 1], l[back + 2:]
            while k < len(l) and l[k] != ' ':
                k += 1
        return l[:k], l[k:]

    def join(a, b):
        if a.endswith('-') and not re.match(r'^(of|en)\b', b):
            return a + b if b[:1].isupper() else a[:-1] + b   # boven- woning -> bovenwoning
        return a + ' ' + b

    items = []
    for l in lines:
        m = re.match(r'^\s*(\d{1,2})\s', l)
        left, right = split(l)
        if m:
            q = re.sub(r'^\s*\d{1,2}\s+', '', left).strip()
            items.append({'n': int(m.group(1)), 'q': q, 'a': right.strip()})
        elif items:
            if left.strip():
                items[-1]['q'] = join(items[-1]['q'], left.strip())
            if right.strip():
                items[-1]['a'] = join(items[-1]['a'], right.strip())
    return items


def parse_listening(path):
    """Returns (sentences, speakers). Uses the dialogue parser when the text has 'Name:  ...' turns."""
    txt = pdftext(path)
    if len(re.findall(r'^[A-Z][\w.-]{0,20}:\s{2,}', txt, re.M)) >= 2:
        d = parse_dialogue(path)
        sents, sps = [], []
        for t in d['turns']:
            if not t['sp']:
                continue
            for x in t['sentences']:
                sents.append(x); sps.append(t['sp'])
        return sents, sps
    s = parse_plain_text(path)
    return s, [None] * len(s)


def parse_plain_text(path):
    body = []
    for raw in pdftext(path).splitlines():
        if not raw.strip() or FOOTER.search(raw) or re.match(r'^\s*Hoofdstuk\s+\d+', raw):
            continue
        body.append(raw.strip())
    return split_sentences(' '.join(body))


def parse_vocab(path):
    d = docx.Document(path)
    blocks = [p.text.strip() for p in d.paragraphs if re.match(r'^\d+\.\d+\s', p.text.strip())]
    out = []
    for ti, t in enumerate(d.tables):
        block = blocks[ti] if ti < len(blocks) else f'table {ti}'
        for r in t.rows:
            cells = [c.text.strip() for c in r.cells]
            if len(cells) >= 2 and cells[0] and cells[1]:
                out.append({'nl': re.sub(r'\s+', ' ', cells[0]), 'en': re.sub(r'\s+', ' ', cells[1]), 'block': block})
    return out


def word_audio(n):
    """Per-word / per-phrase clips on the word-list and phrase pages: name -> path."""
    d = chdir(n)
    res = []
    for p in sorted(glob.glob(os.path.join(d, '*', '*.mp3'))):
        sec = os.path.basename(os.path.dirname(p))
        name = os.path.basename(p)[:-4]
        m = re.match(r'^\d_(\d+)_(.+)$', name)  # e.g. 4_15_kennismaken
        if m:
            res.append({'path': os.path.relpath(p, SRC), 'sec': sec, 'idx': int(m.group(1)),
                        'text': m.group(2).replace('_', ' ')})
        elif re.match(r'^\d_[a-z]+(-[a-z]+)+$', name) and 'dialoog' not in name and 'woordenlijst' not in name \
                and 'taalhandeling' not in name and 'vocabulaire' not in name:
            res.append({'path': os.path.relpath(p, SRC), 'sec': sec, 'idx': 0, 'text': name[2:].replace('-', ' / ')})
    return res


data = {}
for n in CHAPTERS:
    ch = {'n': n}
    dl = [p for p in find(n, '*markeringen*.pdf') if re.search(rf'h{n}-dialoog', p)]
    ov = os.path.join(OVERRIDE, f'dialogue_ch{n:02d}.txt') if OVERRIDE else ''
    if not dl and ov and os.path.exists(ov):
        dl = [ov]
    ch['dialogue'] = parse_dialogue(dl[0]) if dl else None
    dr = find(n, '*drills*.pdf')
    ch['drills'] = parse_numbered_pairs(dr[0]) if dr else []
    il = find(n, '*intensief*.pdf')
    ch['listening'], ch['listeningSp'] = parse_listening(il[0]) if il else ([], [])
    vc = find(n, '*vocabulaire_per_blok_-_nl-eng.docx')
    ch['vocab'] = parse_vocab(vc[0]) if vc else []
    ch['wordAudio'] = word_audio(n)
    ch['audioFiles'] = {k: [os.path.relpath(p, SRC) for p in find(n, pat)] for k, pat in {
        'dialogue': '*dialoog.mp3', 'dialoguePauses': '*dialoog-pauzes.mp3',
        'drillsQ': '*drills-alleen_vragen-pauzes.mp3', 'drillsQA': '*drills-pauzes.mp3',
        'listening': '*intensief-luisteren.mp3', 'listeningPauses': '*intensief-luisteren-pauzes.mp3'}.items()}
    data[n] = ch

allv = glob.glob(os.path.join(SRC, 'bijlagen', '**', '*vocabulaire_totaal_alfabetisch_-_nl-eng.docx'), recursive=True)
if allv:
    rows = []
    for t in docx.Document(allv[0]).tables:
        for r in t.rows:
            c = [x.text.strip() for x in r.cells]
            m = re.match(r'^(.*?)\s+(\d{1,2}(?:\s*,\s*\d{1,2})*)\s*$', c[0])
            if len(c) >= 2 and m and c[1]:
                rows.append({'nl': m.group(1), 'en': re.sub(r'\s+\d{1,2}\b', '', c[1]).strip(),
                             'chs': [int(x) for x in re.findall(r'\d+', m.group(2))]})
    data['allVocab'] = rows
json.dump(data, open(OUT, 'w'), ensure_ascii=False, indent=1)
for n, ch in data.items():
    if n == 'allVocab':
        print('whole-book word list:', len(ch), 'entries')
        continue
    d = ch['dialogue']
    ns = sum(len(t['sentences']) for t in d['turns'] if t['sp']) if d else 0
    print(f"ch{n}: dialogue turns={len(d['turns']) if d else 0} sentences={ns} | drills={len(ch['drills'])} | "
          f"listening={len(ch['listening'])} | vocab={len(ch['vocab'])} | wordAudio={len(ch['wordAudio'])} | "
          f"audio={ {k: len(v) for k, v in ch['audioFiles'].items()} }")
