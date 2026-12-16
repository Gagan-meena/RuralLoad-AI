"""Understand one spoken (or typed) Hindi sentence for the simple app (step S5).

The browser turns speech into text (Chrome SpeechRecognition, hi-IN); this module turns the text into
form fields. Rules only, no AI model:

- Farmer: "जलसू से मुहाना मंडी 12 क्विंटल प्याज़ कल सुबह" -> pickup, drop (a mandi), item, quantity, ready time.
- Rider:  "मैं मुहाना जा रहा हूँ, 10 क्विंटल जगह है" -> from (default home), to, free space, time.

Place names in the pack are in English letters and speech comes back in Devanagari, so both are reduced
to a consonant skeleton ("जलसू" -> "jls", "Jalsoo" -> "jls") and compared with a small edit distance.
Words before "से" are the pickup / start; a word followed by "मंडी", "तक", "को", "जा" is the drop / end.
Anything not heard keeps the form's current value, and the reply says what was understood.
"""
import re
import unicodedata
from datetime import datetime, timedelta
from functools import lru_cache

from app.quote import pack

# ---------- Devanagari -> rough Latin ----------
_CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "ळ": "l",
}
_VOW = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऋ": "ri",
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ृ": "ri",
    "ं": "n", "ँ": "n", "ः": "h", "्": "", "़": "",
}


def latin(word: str) -> str:
    """Devanagari to rough Latin letters ("मुहाना" -> "muhana"); Latin input is only lower-cased."""
    out = []
    for ch in unicodedata.normalize("NFC", word):
        if ch in _CONS:
            out.append(_CONS[ch])
        elif ch in _VOW:
            out.append(_VOW[ch])
        elif ch.isascii() and ch.isalpha():
            out.append(ch.lower())
    return "".join(out)


def skeleton(word: str) -> str:
    """Doubled letters collapsed, then consonants only, aspiration dropped: "Jalsoo" / "जलसू" -> "jls",
    "Bhatton" / "भट्टों" -> "btn", "Dudu" / "दूदू" -> "dd"."""
    s = latin(word)
    s = s.replace("w", "v").replace("q", "k").replace("z", "j").replace("f", "p").replace("x", "ks").replace("c", "ch")
    s = re.sub(r"(.)\1+", r"\1", s)
    return re.sub(r"[aeiouyh]", "", s)


def _dist(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# ---------- places ----------
_TYPES = ("village", "mandi", "collection_centre", "warehouse", "cold_storage")
ALIASES = {"jaipur": "mandi-muhana", "जयपुर": "mandi-muhana"}   # people call Muhana "Jaipur mandi"


def core_name(name: str) -> str:
    """'Notified mandi, Jalsoo (Amber)' -> 'Jalsoo'; 'Muhana Mandi (Jaipur F&V)' -> 'Muhana'."""
    n = re.sub(r"^(Notified mandi|Collection Centre or Pack House),\s*", "", name)
    n = re.sub(r"\s*\(.*\)$", "", n)
    n = re.sub(r"\s+mandi$", "", n, flags=re.I)
    return n.split("@")[0].strip()


@lru_cache(maxsize=1)
def _places() -> list[tuple[str, str, str, str]]:
    """(id, type, display name, skeleton of the core name) for every pack place the app offers."""
    out = []
    for l in pack()["locations"]:
        if l.get("type") in _TYPES:
            out.append((l["id"], l["type"], l["name"], skeleton(core_name(l["name"]))))
    return out


def match_place(words: list[str], prefer: tuple[str, ...]) -> str | None:
    """Best place for 1-2 spoken words; `prefer` orders place types (first wins a tie)."""
    for w in words:
        if w.lower() in ALIASES and "mandi" in prefer:
            return ALIASES[w.lower()]
    best = None
    for n in (3, 2, 1):                    # "Bhatton Ki Gali", "Renwal Manji" need more than one word
        if len(words) < n:
            continue
        sk = skeleton("".join(words[-n:]))
        if len(sk) < 2:
            continue
        for pid, typ, _, psk in _places():
            if typ not in prefer:
                continue
            d = _dist(sk, psk)
            short = min(len(sk), len(psk))
            limit = 0 if short <= 3 else 1 if short <= 5 else 2
            if d <= limit:
                key = (d, prefer.index(typ), abs(len(sk) - len(psk)))
                if best is None or key < best[0]:
                    best = (key, pid)
        if best:
            return best[1]
    return None


# ---------- words ----------
_NUM = {
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "छह": 6, "छः": 6, "छे": 6, "सात": 7, "आठ": 8, "नौ": 9,
    "दस": 10, "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14, "पंद्रह": 15, "पन्द्रह": 15, "सोलह": 16,
    "सत्रह": 17, "अठारह": 18, "उन्नीस": 19, "बीस": 20, "इक्कीस": 21, "बाईस": 22, "तेईस": 23, "चौबीस": 24,
    "पच्चीस": 25, "छब्बीस": 26, "सत्ताईस": 27, "अट्ठाईस": 28, "उनतीस": 29, "तीस": 30, "पैंतीस": 35,
    "चालीस": 40, "पचास": 50, "डेढ़": 1.5, "ढाई": 2.5,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
}
_QTL = {"क्विंटल", "क्विंटल", "किवंटल", "कुंटल", "कुन्टल", "क्वींटल", "quintal", "quintals", "qtl", "q"}
_TON = {"टन", "ton", "tons", "tonne"}
_ITEMS = {
    "wheat": ["गेहूं", "गेहू", "गेंहू", "wheat"], "mustard": ["सरसों", "सरसो", "mustard"],
    "bajra": ["बाजरा", "बाजरे", "bajra", "millet"], "onion": ["प्याज", "कांदा", "onion", "onions"],
    "potato": ["आलू", "potato", "potatoes"], "tomato": ["टमाटर", "tomato", "tomatoes"],
    "fertilizer": ["खाद", "यूरिया", "डीएपी", "fertilizer", "urea"], "seeds": ["बीज", "seed", "seeds"],
    "cattle_feed": ["चारा", "भूसा", "आहार", "feed"], "pesticide": ["कीटनाशक", "दवाई", "दवा", "pesticide"],
    "construction_material": ["सीमेंट", "ईंट", "बजरी", "cement", "bricks"],
}
_STOP = {
    "से", "तक", "को", "में", "है", "हैं", "हूं", "मुझे", "मैं", "मेरा", "मेरे", "भेजना", "भेजनी", "भेजो", "भेजें", "जाना",
    "जा", "रहा", "रही", "मंडी", "मण्डी", "का", "की", "के", "और", "गाड़ी", "चाहिए", "जगह", "खाली", "बजे", "आज", "कल",
    "सुबह", "दोपहर", "शाम", "रात", "पर", "लेकर", "ले", "भाई", "जी", "ka", "ki", "se", "to", "from", "mandi",
    "i", "am", "going", "send", "need", "space", "free", "my", "is", "the", "of", "kg",
}
_LINK = {"की", "का", "के", "ki", "ka", "ke"}
_TO_MARK = {"मंडी", "मण्डी", "तक", "को", "जा", "mandi", "to"}


def _norm(text: str) -> list[str]:
    t = unicodedata.normalize("NFC", text).replace("़", "").replace("ँ", "ं")
    t = re.sub(r"(\d)\s*(क्विंटल|qtl|q)\b", r"\1 \2", t)
    return [w for w in re.split(r"[\s,।.!?]+", t.lower()) if w]


def _number(w: str) -> float | None:
    if re.fullmatch(r"\d+(\.\d+)?", w):
        return float(w)
    return _NUM.get(w)


def _quantity(ws: list[str]) -> tuple[float | None, int | None]:
    for i, w in enumerate(ws):
        n = _number(w)
        if n is None:
            continue
        nxt = ws[i + 1] if i + 1 < len(ws) else ""
        if nxt in _QTL:
            return n, i
        if nxt in _TON:
            return n * 10, i
    for i, w in enumerate(ws):           # a lone number that is not a clock time is the quantity
        n = _number(w)
        nxt = ws[i + 1] if i + 1 < len(ws) else ""
        if n is not None and nxt not in ("बजे", "baje", "am", "pm"):
            return n, i
    return None, None


def _item(ws: list[str]) -> str | None:
    text = " ".join(ws)
    for key, words in _ITEMS.items():
        if any(w.lower() in text for w in words):
            return key
    return None


def _when(ws: list[str], now: datetime) -> datetime | None:
    day = 1 if ("कल" in ws or "tomorrow" in ws) else 0 if ("आज" in ws or "today" in ws) else None
    part = next((p for p in ("सुबह", "दोपहर", "शाम", "रात") if p in ws), None)
    hour = None
    for i, w in enumerate(ws[:-1]):
        if ws[i + 1] in ("बजे", "baje") and _number(w) is not None:
            hour = int(_number(w))
    if day is None and part is None and hour is None:
        return None
    if hour is None:
        hour = {"सुबह": 7, "दोपहर": 13, "शाम": 17, "रात": 20}.get(part, 7 if day else now.hour + 1)
    elif part in ("दोपहर", "शाम", "रात") and hour < 12:
        hour += 12
    d = now.date() + timedelta(days=day or 0)
    out = datetime(d.year, d.month, d.day, min(hour, 23), 0)
    if day is None and out <= now:       # "शाम 5 बजे" said after 5 pm means tomorrow
        out += timedelta(days=1)
    return out


def _place_words(ws: list[str], skip: set[int]) -> tuple[list[str], list[str]]:
    """Words naming the start (before "से") and the end (before "मंडी / तक / को / जा")."""
    def ok(j: int) -> bool:
        return j >= 0 and ws[j] not in _STOP and j not in skip and _number(ws[j]) is None

    def before(i: int) -> list[str]:
        out = []
        j = i - 1
        while len(out) < 3:
            if ok(j):
                out.insert(0, ws[j])
                j -= 1
            elif out and j >= 1 and ws[j] in _LINK and ok(j - 1):   # "भट्टों की गली": की inside a name
                out.insert(0, ws[j])
                j -= 1
            else:
                break
        return out
    frm = next((before(i) for i, w in enumerate(ws) if w in ("से", "se", "from") and before(i)), [])
    if "from" in ws:                     # English "from Jalsoo to Muhana": the word comes after
        i = ws.index("from")
        frm = [w for w in ws[i + 1:i + 3] if w not in _STOP][:1] or frm
    to = next((before(i) for i, w in enumerate(ws) if w in _TO_MARK and before(i)), [])
    if "to" in ws:
        i = ws.index("to")
        to = [w for w in ws[i + 1:i + 3] if w not in _STOP and _number(w) is None][:2] or to
    return frm, to


def _short(pid: str | None) -> str | None:
    if not pid:
        return None
    name = next((n for i, _, n, _ in _places() if i == pid), pid)
    c = core_name(name)
    return f"{c} मंडी" if pid.startswith("mandi") else c


def understand(text: str, mode: str, now: datetime, home_id: str | None = None) -> dict:
    """Fields heard in one sentence. Keys are None when not heard; `reply` is Hindi for the speaker."""
    ws = _norm(text)
    qty, qi = _quantity(ws)
    frm_w, to_w = _place_words(ws, {qi} if qi is not None else set())
    drop_types = ("mandi",) if mode == "farmer" else ("mandi", "village", "collection_centre", "warehouse", "cold_storage")
    start = match_place(frm_w, ("village", "collection_centre", "warehouse", "cold_storage", "mandi")) if frm_w else None
    end = match_place(to_w, drop_types) if to_w else None
    if end is None and mode == "farmer":  # "मुहाना" without a marker word: any mandi named in the sentence
        for i in range(len(ws)):
            if ws[i] not in _STOP and _number(ws[i]) is None and i != qi:
                hit = match_place([ws[i]], ("mandi",))
                if hit and hit != start:
                    end = hit
                    break
    at = _when(ws, now)
    out = {"text": text, "mode": mode, "quantity_qtl": qty, "when": at.strftime("%Y-%m-%dT%H:%M") if at else None,
           "from_id": start, "to_id": end, "from_name": _short(start), "to_name": _short(end), "item": None,
           "used_home": False}
    if mode == "farmer":
        out["item"] = _item(ws)
        if start is None and home_id:
            out["from_id"], out["from_name"], out["used_home"] = home_id, _short(home_id), True
    out["missing"] = [k for k, v in (("from", out["from_id"]), ("to", out["to_id"]), ("quantity", qty),
                                     *((("item", out["item"]),) if mode == "farmer" else ())) if v is None]
    out["reply"] = _reply(out, mode)
    return out


_ITEM_HI = {"wheat": "गेहूँ", "mustard": "सरसों", "bajra": "बाजरा", "onion": "प्याज़", "potato": "आलू", "tomato": "टमाटर",
            "fertilizer": "खाद", "seeds": "बीज", "cattle_feed": "पशु आहार", "pesticide": "कीटनाशक",
            "construction_material": "निर्माण सामग्री"}
_MISS_HI = {"from": "कहाँ से", "to": "कहाँ तक", "quantity": "कितने क्विंटल", "item": "क्या भेजना है"}


def _qtl(q: float) -> str:
    return f"{int(q) if q == int(q) else q} क्विंटल"


def _reply(o: dict, mode: str) -> str:
    if not any((o["from_id"] and not o["used_home"], o["to_id"], o["quantity_qtl"], o.get("item"))):
        return "समझ नहीं आया। फिर से बोलें, जैसे: जलसू से मुहाना मंडी बारह क्विंटल प्याज़।" if mode == "farmer" \
            else "समझ नहीं आया। फिर से बोलें, जैसे: मैं मुहाना मंडी जा रहा हूँ, पंद्रह क्विंटल जगह है।"
    parts = []
    if mode == "farmer":
        if o["quantity_qtl"] or o["item"]:
            parts.append(" ".join(p for p in (_qtl(o["quantity_qtl"]) if o["quantity_qtl"] else "",
                                             _ITEM_HI.get(o["item"] or "", "")) if p))
        if o["from_id"] or o["to_id"]:
            parts.append(f"{o['from_name'] or '?'} से {o['to_name'] or '?'}")
    else:
        if o["to_id"]:
            parts.append(f"{o['from_name'] + ' से ' if o['from_id'] else ''}{o['to_name']} जा रहे हैं")
        if o["quantity_qtl"]:
            parts.append(f"{_qtl(o['quantity_qtl'])} जगह")
    msg = "समझा: " + ", ".join(parts) + "।"
    miss = [m for m in o["missing"] if not (m == "from" and mode == "rider")]
    if miss:
        msg += " " + " और ".join(_MISS_HI[m] for m in miss) + " – बताइए या चुनिए।"
    return msg
