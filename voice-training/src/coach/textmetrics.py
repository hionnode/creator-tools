"""Deterministic writing measures: readability, sentence flags, style checks and the per-test metrics.

These flag and count; they never rewrite. Readability formulas only feed highlights, never a skill level
(they count syllables and sentence length and miss everything else).
"""

from __future__ import annotations

import math
import re
from collections import Counter

WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’\-./]*[A-Za-z0-9]|[A-Za-z0-9]")
SENT_SPLIT = re.compile(r"(?<=[.!?])[\"'”’)]*\s+(?=[\"'“‘(]?[A-Z0-9])|\n\s*\n")

HEDGES = ["basically", "just", "actually", "really", "very", "quite", "i think", "kind of", "sort of", "simply",
          "literally", "maybe", "perhaps", "somewhat", "honestly", "pretty much", "in order to", "due to the fact that",
          "it is important to note that", "at the end of the day"]
AI_WORDS = ["delve", "delves", "delving", "pivotal", "intricate", "showcase", "showcasing", "realm", "tapestry",
            "underscore", "underscores", "meticulous", "meticulously", "commendable", "bolster", "embark", "testament",
            "multifaceted", "noteworthy", "foster", "elevate", "unlock", "unleash", "harness", "seamless", "seamlessly",
            "game-changer", "landscape", "navigate", "navigating", "leverage", "leveraging", "paradigm", "synergy",
            "ever-evolving", "fast-paced", "in today's", "crucial", "vital", "robust", "streamline", "empower"]
HOOK_CLICHES = ["🧵", "here's why", "here is why", "game-changer", "game changer", "you won't believe", "a thread",
                "let's dive", "let’s dive", "hot take", "unpopular opinion", "nobody talks about", "no one talks about",
                "most people don't", "here's the thing", "buckle up", "mind-blowing", "secret"]
INDIAN_ENGLISH = {"prepone": "“prepone” is common in India; readers elsewhere may say “bring forward”.",
                  "updation": "“updation” is common in India; readers elsewhere may say “update”.",
                  "do the needful": "“do the needful” reads as formal Indian English to readers elsewhere.",
                  "revert back": "“revert back” (meaning reply) may confuse readers outside India.",
                  "out of station": "“out of station” is Indian English; elsewhere “out of town”.",
                  "kindly": "“kindly” can read as stiff to readers outside India."}
FUNCTION_WORDS = ("the a an and but or so if then because of to in on at for with from by as is are was were be "
                  "been it this that these those i you we they he she my your our their not no do does did can could "
                  "will would should just also only very what which who when where how there here all some any more "
                  "most one about into over after before").split()
IRREGULAR_PP = set(("built made done given taken written sent known shown seen found held kept left lost run set shut "
                    "put read led met paid said sold told thought brought bought caught taught begun broken chosen "
                    "driven eaten fallen forgotten frozen gotten hidden ridden risen spoken stolen sworn thrown woken "
                    "worn blown drawn grown flown understood hit cut spread split").split())
ADVERB_OK = set(("only early likely family reply apply supply fly ally rely daily holy italy july belly bully "
                 "jelly rally silly ugly lonely friendly lovely costly timely weekly monthly yearly hourly "
                 "assembly anomaly butterfly").split())
IMPERATIVES = ("run use click set add open type install enter select go call pass restart change copy paste "
               "delete remove create edit start stop check make put keep try").split()
CODE_TOKEN = re.compile(r"(?<![`\w])(--[a-z][\w-]*|[\w./-]+\.(?:py|js|ts|json|md|ya?ml|sh|toml|conf|env|txt)\b|"
                        r"(?:/[\w.-]+){2,})")
ACRONYM = re.compile(r"\b([A-Z][A-Z0-9]{1,6})s?\b")
ACRONYM_OK = {"I", "OK", "AM", "PM", "US", "UK", "TV", "AI", "ID", "PS", "CEO", "FAQ"}


def words(text: str) -> list[str]:
    return WORD_RE.findall(text or "")


def sentences(text: str) -> list[str]:
    parts = [s.strip() for s in SENT_SPLIT.split((text or "").strip())]
    return [p for p in parts if p]


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) character offsets of each sentence in `text`."""
    spans, pos = [], 0
    for s in sentences(text):
        i = text.find(s, pos)
        if i < 0:
            continue
        spans.append((i, i + len(s)))
        pos = i + len(s)
    return spans


def syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 1 if any(c.isdigit() for c in word) else 0
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def fk_grade(text: str) -> float:
    ws, ss = words(text), sentences(text)
    if not ws or not ss:
        return 0.0
    syl = sum(syllables(w) for w in ws)
    return round(0.39 * len(ws) / len(ss) + 11.8 * syl / len(ws) - 15.59, 1)


def _find_all(pattern: str, text: str, flags=re.I) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), m.group(0)) for m in re.finditer(pattern, text, flags)]


def passives(text: str) -> list[tuple[int, int, str]]:
    out = []
    for m in re.finditer(r"\b(am|is|are|was|were|be|been|being)\s+(?:\w+ly\s+)?(\w+)\b", text, re.I):
        pp = m.group(2).lower()
        if (pp.endswith("ed") and len(pp) > 3) or pp in IRREGULAR_PP:
            out.append((m.start(), m.end(), m.group(0)))
    return out


def adverbs(text: str) -> list[tuple[int, int, str]]:
    return [(s, e, w) for s, e, w in _find_all(r"\b[a-z]{3,}ly\b", text) if w.lower() not in ADVERB_OK and w.lower() not in HEDGES]


def hedges(text: str) -> list[tuple[int, int, str]]:
    out = []
    for h in HEDGES:
        out += _find_all(r"\b" + re.escape(h) + r"\b", text)
    return sorted(out)


def lexicon_hits(text: str, lex: list[str]) -> list[str]:
    low = (text or "").lower()
    return [w for w in lex if re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", low)]


def emoji_count(text: str) -> int:
    return sum(1 for c in text or "" if ord(c) >= 0x1F300 or 0x2600 <= ord(c) <= 0x27BF)


# ---------------------------------------------------------------- practice checks (the editor's highlights)

def _flag(kind: str, s: int, e: int, text: str, note: str, severity: str = "violation", rule: str = "") -> dict:
    return {"kind": kind, "start": s, "end": e, "quote": text[s:e], "note": note, "severity": severity, "rule": rule}


def clarity_flags(text: str) -> dict:
    flags = []
    for s, e in sentence_spans(text):
        sent = text[s:e]
        n = len(words(sent))
        g = fk_grade(sent)
        if n >= 20 and g >= 14:
            flags.append(_flag("very_hard", s, e, text, f"{n} words, grade {g:.0f}. Where would you pause saying it "
                                                        "out loud? That's a place to split."))
        elif n >= 14 and g >= 10:
            flags.append(_flag("hard", s, e, text, f"{n} words, grade {g:.0f}. Is there a second idea in here?"))
    for s, e, w in passives(text):
        flags.append(_flag("passive", s, e, text, "Passive voice. Who does this? Sometimes passive is right "
                                                    "(“the request is retried”)."))
    for s, e, w in adverbs(text):
        flags.append(_flag("adverb", s, e, text, "Adverb. Does the sentence lose anything without it?"))
    for s, e, w in hedges(text):
        flags.append(_flag("hedge", s, e, text, "Hedge or padding. Is it doing work?"))
    ws = words(text)
    counts = Counter(f["kind"] for f in flags)
    return {"flags": sorted(flags, key=lambda f: f["start"]),
            "summary": {"grade": fk_grade(text), "words": len(ws), "sentences": len(sentences(text)),
                        "hard": counts["hard"], "very_hard": counts["very_hard"], "passive": counts["passive"],
                        "adverb": counts["adverb"], "hedge": counts["hedge"],
                        "reading_min": max(1, round(len(ws) / 238))}}


def correctness_flags(text: str) -> dict:
    flags = []
    for s, e, w in _find_all(r"\b(\w+)\s+\1\b", text):
        if w.split()[0].lower() not in ("that", "had", "is"):
            flags.append(_flag("repeat", s, e, text, "Repeated word.", rule="repeated-word"))
    for s, e, w in _find_all(r"\bits\s+(?:a|an|the|not|important|been|going|clear|true|worth|time|easy|hard)\b", text):
        flags.append(_flag("its", s, s + 3, text, "“its” is possessive. Did you mean “it's” (it is)?", rule="its-its"))
    for s, e, w in _find_all(r"\bit's\s+(?:own|own\b)", text):
        flags.append(_flag("its", s, s + 4, text, "“it's” means “it is”. Possessive is “its”.", rule="its-its"))
    for s, e, w in _find_all(r"\b(could|should|would|must) of\b", text):
        flags.append(_flag("of", s, e, text, "“of” here should be “have”.", rule="modal-of"))
    for s, e, w in _find_all(r"\b(more|less|better|worse|faster|slower|rather|other) then\b", text):
        flags.append(_flag("then", s, e, text, "Comparisons take “than”.", rule="than-then"))
    for s, e, w in _find_all(r"\ba\s+(?=[aeio]\w)", text, 0):
        flags.append(_flag("article", s, e - 1, text, "“a” before a vowel sound. “an”?", rule="a-an"))
    for s, e, w in _find_all(r"\balot\b", text):
        flags.append(_flag("alot", s, e, text, "“a lot” is two words.", rule="a-lot"))
    for s, e, w in _find_all(r"(?<=[.!?]\s)[a-z]", text, 0):
        flags.append(_flag("capital", s, e, text, "Sentence starts lowercase.", rule="capital"))
    for s, e, w in _find_all(r"(?<!\w)i(?!\w)(?!\.)", text, 0):
        flags.append(_flag("i", s, e, text, "“I” is always capital.", rule="capital-i"))
    for k, note in INDIAN_ENGLISH.items():
        for s, e, w in _find_all(r"\b" + re.escape(k) + r"\b", text):
            flags.append(_flag("audience", s, e, text, note + " Not an error: a note about your readers.",
                               severity="note", rule="audience"))
    return {"flags": sorted(flags, key=lambda f: f["start"]), "summary": {"issues": sum(f["severity"] == "violation" for f in flags)}}


def technical_flags(text: str) -> dict:
    """A deterministic subset of Google's technical-writing guidance. Violations are clear breaks; nits are hidden by
    default in the UI."""
    flags = []
    seen = set()
    for m in ACRONYM.finditer(text):
        a = m.group(1)
        if a in ACRONYM_OK or a in seen or a.isdigit():
            continue
        seen.add(a)
        after, before = text[m.end():m.end() + 3], text[max(0, m.start() - 1):m.start()]
        if after.startswith(" (") or before == "(":
            continue
        n = len(re.findall(r"\b" + re.escape(a) + r"s?\b", text))
        flags.append(_flag("acronym", m.start(), m.end(), text,
                           f"{a} is never spelled out ({n}×). Will your readers know it?",
                           rule="Define acronyms on first use"))
    for m in CODE_TOKEN.finditer(text):
        flags.append(_flag("code", m.start(), m.end(), text, "Commands, flags, paths and file names go in code font "
                                                              "(backticks), so nobody copies a curly dash.",
                           rule="Put code in code font"))
    for s, e in sentence_spans(text):
        sent = text[s:e]
        first = (words(sent) or [""])[0].lower()
        if first in IMPERATIVES and re.search(r"\b(if|when|unless)\b", sent, re.I):
            i = re.search(r"\b(if|when|unless)\b", sent, re.I).start()
            if i > 12:
                flags.append(_flag("condition", s, e, text, "The condition comes after the instruction. Readers act "
                                                            "before they see when to.", rule="Put the condition first"))
        n = len(words(sent))
        if n > 26:
            flags.append(_flag("long", s, e, text, f"{n} words. Technical sentences read best under about 26.",
                               severity="nit", rule="Prefer short sentences"))
    for s, e, w in _find_all(r"\bwill\s+(?:be\s+)?\w+", text):
        flags.append(_flag("future", s, e, text, "Future tense. Docs usually describe what happens now.",
                           severity="nit", rule="Use present tense"))
    for s, e, w in passives(text):
        flags.append(_flag("passive", s, e, text, "Passive voice: who acts?", severity="nit", rule="Use active voice"))
    return {"flags": sorted(flags, key=lambda f: f["start"]),
            "summary": {"violations": sum(f["severity"] == "violation" for f in flags),
                        "nits": sum(f["severity"] == "nit" for f in flags)}}


# ---------------------------------------------------------------- per-test metrics

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("’", "'").replace("“", '"').replace("”", '"')).strip().lower()


def contains(hay: str, needle: str) -> bool:
    return _norm(needle) in _norm(hay)


def kendall_tau(order: list[int]) -> float:
    """Kendall's tau between `order` (the user's sequence of true indices) and the identity order."""
    n = len(order)
    if n < 2:
        return 1.0
    conc = disc = 0
    for i in range(n):
        for j in range(i + 1, n):
            if order[i] < order[j]:
                conc += 1
            else:
                disc += 1
    return round((conc - disc) / (n * (n - 1) / 2), 2)


def base(text: str) -> dict:
    ws = words(text)
    ss = sentences(text)
    return {"words": len(ws), "sentences": len(ss), "avg_sentence": round(len(ws) / len(ss), 1) if ss else 0,
            "grade": fk_grade(text), "passive": len(passives(text)), "adverbs": len(adverbs(text)),
            "hedges": [h[2].lower() for h in hedges(text)], "ai_words": lexicon_hits(text, AI_WORDS)}


def w1(form: dict, text: str) -> dict:
    orig = base(form["passage"])
    m = base(text)
    fixed = []
    for err in form["errors"]:
        gone = not contains(text, err["wrong"])
        right = contains(text, err["right"])
        fixed.append({"kind": err["kind"], "wrong": err["wrong"], "right": err["right"],
                      "status": "fixed" if gone and right else ("removed" if gone else "missed")})
    m.update({"original_words": orig["words"], "cut_pct": round(100 * (1 - m["words"] / max(1, orig["words"]))),
              "errors": fixed, "errors_fixed": sum(f["status"] == "fixed" for f in fixed),
              "hedges_removed": max(0, len(orig["hedges"]) - len(m["hedges"])),
              "new_issues": correctness_flags(text)["summary"]["issues"]})
    return m


def w2(form: dict, text: str) -> dict:
    m = base(text)
    low = _norm(text)
    terms = []
    for t in form.get("terms", []):
        i = low.find(t.lower())
        if i >= 0:
            window = low[i:i + len(t) + 80]
            defined = bool(re.search(r"\b(means|is when|is a|is the|, which|— |- |: |like a|think of)\b", window))
            terms.append({"term": t, "used": True, "explained_near_first_use": defined})
    m.update({"terms": terms, "example": bool(re.search(r"\b(for example|e\.g\.|imagine|say you|like when|picture|"
                                                        r"think of|such as)\b", low)),
              "over_limit": m["words"] > 150})
    return m


def w3(form: dict, answer: dict) -> dict:
    order = answer.get("order") or []
    tldr = answer.get("tldr") or ""
    m = base(tldr)
    m.update({"order": order, "tau": kendall_tau(order) if len(order) == len(form["paragraphs"]) else None,
              "exact": order == list(range(len(form["paragraphs"]))), "over_limit": m["words"] > 40})
    return m


def w4(form: dict, text: str) -> dict:
    m = base(text)
    ss = sentences(text)
    first2 = " ".join(ss[:2]).lower()
    names = [o["name"].lower() for o in form["options"]]
    m.update({"bluf": any(n in first2 for n in names) and bool(re.search(r"\b(recommend|suggest|propose|go with|"
                                                                           r"pick|choose|should)\b", first2)),
              "ask": bool(re.search(r"\?|\b(can you|could you|please|next step|let's|let me know|ok to|okay to|"
                                    r"sign off|approve)\b", text.lower())),
              "over_limit": m["words"] > 200})
    return m


def w5(form: dict, answer: dict) -> dict:
    hooks = [h or "" for h in (answer.get("hooks") or [])][:3]
    per = []
    for h in hooks:
        per.append({"chars": len(h), "over": len(h) > 280, "cliches": lexicon_hits(h, HOOK_CLICHES),
                    "hashtags": len(re.findall(r"#\w+", h)), "emoji": emoji_count(h),
                    "number": bool(re.search(r"\d", h)), "ai_words": lexicon_hits(h, AI_WORDS)})
    return {"hooks": per, "words": sum(len(words(h)) for h in hooks)}


def w6(form: dict, text: str, baseline: dict | None) -> dict:
    m = base(text)
    fold = text[:210]
    m.update({"fold": fold, "fold_lines": fold.count("\n") + 1, "over_limit": m["words"] > 180,
              "ai_rate_per_100": round(100 * len(m["ai_words"]) / max(1, m["words"]), 2),
              "style": style_distance(text, baseline)})
    return m


def style_profile(text: str) -> dict:
    ws = [w.lower() for w in words(text)]
    c = Counter(w for w in ws if w in FUNCTION_WORDS)
    total = max(1, len(ws))
    lens = [len(words(s)) for s in sentences(text)] or [0]
    mean = sum(lens) / len(lens)
    sd = math.sqrt(sum((x - mean) ** 2 for x in lens) / len(lens))
    return {"fw": {w: c[w] / total for w in FUNCTION_WORDS}, "sent_mean": round(mean, 1), "sent_sd": round(sd, 1),
            "words": len(ws)}


def style_distance(text: str, baseline: dict | None) -> dict:
    """Distance of `text` from the user's own baseline (their earlier typed writing). Provisional under ~1,000
    baseline words: stylometry needs text."""
    if not baseline or baseline.get("words", 0) < 50:
        return {"provisional": True, "baseline_words": (baseline or {}).get("words", 0), "distance": None}
    p = style_profile(text)
    a, b = p["fw"], baseline["fw"]
    dot = sum(a[w] * b[w] for w in FUNCTION_WORDS)
    na, nb = math.sqrt(sum(v * v for v in a.values())), math.sqrt(sum(v * v for v in b.values()))
    cos = dot / (na * nb) if na and nb else 0
    return {"provisional": baseline["words"] < 1000, "baseline_words": baseline["words"],
            "distance": round(1 - cos, 3), "sent_mean": p["sent_mean"], "baseline_sent_mean": baseline["sent_mean"],
            "sent_sd": p["sent_sd"], "baseline_sent_sd": baseline["sent_sd"]}
