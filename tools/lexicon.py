"""Tap-a-word lexicon: book word lists + word audio + extra glosses; tokenises sentences.

build(raw, chapters, extra) -> Lexicon with .entries (list) and .tokens(sentence) -> [[text, entry_idx|None], ...]
"""
import re, os
from textclean import norm

ARTICLES = ('de ', 'het ', "'t ")
# words may contain an apostrophe (zo’n, wc’s, ’s avonds) but a closing quote after a word is not part of it
WORD = re.compile(r"(?:[’'][A-Za-zÀ-ÿ]+|[A-Za-zÀ-ÿ]+)(?:[’'][A-Za-zÀ-ÿ]+)*(?:-[A-Za-zÀ-ÿ]+)*|\d+(?:[.,:-]\d+)*")


def strip_article(s):
    for a in ARTICLES:
        if s.startswith(a):
            return s[len(a):]
    return s


class Lexicon:
    def __init__(self):
        self.entries = []      # {d, en, lemma, ch, audio}
        self.words = {}        # single-word key -> entry idx
        self.phrases = {}      # multi-word normalised key -> entry idx

    def add(self, display, en, ch, lemma=None, keys=None):
        idx = len(self.entries)
        self.entries.append({'d': display, 'en': en, 'ch': ch, **({'lemma': lemma} if lemma else {})})
        for k in keys or []:
            k = norm(k)
            if not k:
                continue
            target = self.phrases if ' ' in k else self.words
            target.setdefault(k, idx)
        return idx

    def add_book_entry(self, nl, en, ch):
        disp = nl.strip()
        base = re.sub(r'\s*\((?:hier|ook)?[^)]*\)\s*', ' ', disp).strip()
        lemma = None
        m = re.match(r'^(.+?)\s*\(([a-zà-ÿ]+(?: [a-zà-ÿ]+)?)\)$', disp)
        keys = []
        if m and m.group(2) not in ('in', 'op', 'met', 'van', 'naar', 'aan', 'voor', 'over', 'bij', 'uit', 'te'):
            lemma = m.group(2)
            keys.append(lemma)
        if disp.startswith('(') and ')' in disp:   # (tot) later
            keys.append(re.sub(r'[()]', '', disp))
        for alt in re.split(r'\s*/\s*', base):
            alt = alt.strip()
            if alt:
                keys += [alt, strip_article(alt)]
        if '...' in base or '…' in base:            # waar ... vandaan
            keys.append(re.sub(r'\s*(\.\.\.|…)\s*', ' ', base))
        return self.add(disp, en, ch, lemma, keys)

    def tokens(self, sentence):
        """Split into [text, entry] parts; multi-word expressions win over single words."""
        toks = [(m.start(), m.end(), m.group()) for m in WORD.finditer(sentence)]
        hit = [None] * len(toks)
        low = [norm(t[2]) for t in toks]
        for n in range(6, 1, -1):  # phrases of n words
            for i in range(len(toks) - n + 1):
                if any(h is not None for h in hit[i:i + n]):
                    continue
                key = ' '.join(low[i:i + n])
                if key in self.phrases:
                    for q in range(i, i + n):
                        hit[q] = self.phrases[key]
        for i, w in enumerate(low):
            if hit[i] is None:
                hit[i] = self.words.get(w, self.phrases.get(w))   # hyphenated words normalise to two parts
        out, pos = [], 0
        for (s, e, t), h in zip(toks, hit):
            if s > pos:
                out.append([sentence[pos:s], None])
            out.append([t, h if h is not None else -1])
            pos = e
        if pos < len(sentence):
            out.append([sentence[pos:], None])
        return out


def word_audio_key(text):
    t = text.replace(' / ', ' ').strip()
    return norm(strip_article(t))


def build(raw, chapters, extra):
    lex = Lexicon()
    for n in chapters:
        for v in raw[str(n)]['vocab']:
            lex.add_book_entry(v['nl'], v['en'], n)
    for display, en, keys in extra:
        lex.add(display, en, 0, None, keys)
    for v in raw.get('allVocab', []):          # whole-book list as a fallback for any word
        lex.add_book_entry(v['nl'], v['en'], min(v['chs']))
    # word audio: attach to the entry whose key matches the file name
    for n in chapters:
        for w in raw[str(n)]['wordAudio']:
            k = word_audio_key(w['text'])
            idx = lex.phrases.get(k) if ' ' in k else lex.words.get(k)
            if idx is not None and 'audio' not in lex.entries[idx]:
                lex.entries[idx]['audio'] = w['path']
    return lex
