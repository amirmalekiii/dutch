import re, unicodedata


def clean_sentence(s):
    s = re.sub(r'\s+', ' ', s).strip()
    s = re.sub(r'^-\s+', '', s)
    return s


def split_list_items(s):
    # "Het huiswerk voor les 2 is: - Herhaal ..." -> ["Het huiswerk voor les 2 is:", "Herhaal ..."]
    parts = re.split(r'(?<=:)\s+-\s+', s)
    return [clean_sentence(p) for p in parts if p.strip()]


# "De buurman van Susy: Wie ben jij?" -> stage note + spoken sentence
STAGE_PREFIX = {'De buurman van Susy:'}


def dialogue_units(turns):
    """Flatten parsed dialogue turns into ordered units: {sp, nl, narration}."""
    units = []
    for t in turns:
        if not t['sp']:
            txt = clean_sentence(t['text'])
            stage = txt.startswith('(') and txt.endswith(')')
            units.append({'sp': None, 'nl': txt, 'narration': True, 'stage': stage})
            continue
        for s in t['sentences']:
            for pre in STAGE_PREFIX:
                if s.startswith(pre + ' '):
                    units.append({'sp': None, 'nl': pre, 'narration': True, 'stage': True})
                    s = s[len(pre) + 1:]
            for p in split_list_items(s):
                units.append({'sp': t['sp'], 'nl': p, 'narration': False, 'stage': False})
    return units


def norm(s):
    s = unicodedata.normalize('NFKD', s.lower())
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = s.replace('’', "'")
    s = re.sub(r"[^a-z0-9' ]+", ' ', s)
    return re.sub(r'\s+', ' ', s).strip()
