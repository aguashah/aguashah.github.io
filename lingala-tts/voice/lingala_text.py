"""Lingala text normalization for TTS.

Pipeline (see ``normalize``):
  1. Unicode NFC, unify quotes/dashes, lowercase
  2. (Bible sources only) strip verse numbers and scripture references
  3. Symbols and currencies -> words; numbers -> Lingala words
  4. French loanwords -> consistent Lingala respelling (lexicon first, then rules)
  5. Tone diacritics: keep acute (high tone); map circumflex/caron (falling/rising)
     to acute, because the base VITS vocabulary only has the acute
  6. Drop characters outside the model vocabulary, collapse whitespace

Everything here is deterministic and pure-Python so it can run in CI, on device
(ported) and inside training notebooks. Number words and loanword respellings are
marked "needs native review" in the README: they follow common Kinshasa usage
but have not yet been checked by a native speaker.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Vocabulary of the Coqui `tts_models/lin/openbible/vits` checkpoint.
# Anything outside this set is either mapped or dropped.
# --------------------------------------------------------------------------
MODEL_LETTERS = set("abcdefghijklmnoprstuvwxyzàáãèéìíòóõùúāăĩńŋũūƒƙǹɓɔɖɗɛɣʋ̀́̃ṣẹẽọ")
MODEL_PUNCT = set("!'(),-.:;?—…")
MODEL_CHARS = MODEL_LETTERS | MODEL_PUNCT | {" "}

ACUTE = "́"
GRAVE = "̀"
CIRCUMFLEX = "̂"
CARON = "̌"
TONE_MARKS = {ACUTE, GRAVE, CIRCUMFLEX, CARON}

# --------------------------------------------------------------------------
# Numbers (common Kinshasa counting forms; agreement prefixes not applied)
# --------------------------------------------------------------------------
UNITS = {
    1: "moko",
    2: "mibale",
    3: "misato",
    4: "minei",
    5: "mitano",
    6: "motoba",
    7: "nsambo",
    8: "mwambe",
    9: "libwa",
}
ZERO = "zelo"
DIGIT_WORDS = {0: ZERO, **UNITS}


def number_to_words(n: int) -> str:
    """Convert a non-negative integer to Lingala words.

    >>> number_to_words(23)
    'ntuku mibale na misato'
    """
    if n < 0:
        raise ValueError("negative numbers are not supported")
    if n == 0:
        return ZERO
    if n < 10:
        return UNITS[n]
    if n < 100:
        tens, rest = divmod(n, 10)
        head = "zomi" if tens == 1 else f"ntuku {UNITS[tens]}"
        return head if rest == 0 else f"{head} na {UNITS[rest]}"
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        head = f"nkama {UNITS[hundreds]}"
        return head if rest == 0 else f"{head} na {number_to_words(rest)}"
    if n < 1_000_000:
        thousands, rest = divmod(n, 1000)
        head = f"nkoto {number_to_words(thousands)}"
        return head if rest == 0 else f"{head} na {number_to_words(rest)}"
    if n < 1_000_000_000:
        millions, rest = divmod(n, 1_000_000)
        head = f"milio {number_to_words(millions)}"
        return head if rest == 0 else f"{head} na {number_to_words(rest)}"
    return digits_to_words(str(n))


def digits_to_words(s: str) -> str:
    """Read a digit string digit by digit (phone numbers, codes)."""
    return " ".join(DIGIT_WORDS[int(c)] for c in s if c.isdigit())


# --------------------------------------------------------------------------
# Scripture references (Lingala book names as used in common Bible editions)
# --------------------------------------------------------------------------
BIBLE_BOOKS = [
    "genese",
    "ebandeli",
    "kobima",
    "levitike",
    "mitango",
    "deteronome",
    "yosua",
    "basambisi",
    "ruta",
    "samwele",
    "mikonzi",
    "ntango",
    "ezela",
    "nehemia",
    "estere",
    "yobo",
    "nzembo",
    "masese",
    "mosakoli",
    "loyembo",
    "yisaya",
    "yilimia",
    "bileli",
    "ezekiele",
    "danyele",
    "hosea",
    "yoele",
    "amosi",
    "obadia",
    "yona",
    "mika",
    "nahumi",
    "habakuki",
    "sofonia",
    "hagai",
    "zekaria",
    "malaki",
    "matai",
    "malako",
    "luka",
    "yoane",
    "misala",
    "baloma",
    "bakolinti",
    "bagalatia",
    "baefeso",
    "bafilipi",
    "bakolose",
    "batesaloniki",
    "timote",
    "tito",
    "filemona",
    "baebele",
    "yakobo",
    "petelo",
    "yuda",
    "emoniseli",
]
_BOOK_RE = "|".join(sorted(BIBLE_BOOKS, key=len, reverse=True))
_REF_RE = re.compile(
    rf"\(?\b(?:[1-3]\s*)?(?:{_BOOK_RE})\.?\s+\d+\s*[:.,]\s*\d+(?:\s*[-–]\s*\d+)?\)?",
    re.IGNORECASE,
)
_BARE_REF_RE = re.compile(r"\(?\b\d+\s*:\s*\d+(?:\s*[-–]\s*\d+)?\)?")
_LEADING_VERSE_RE = re.compile(r"^\s*\d+[a-z]?\s+(?=\D)")
_INLINE_VERSE_RE = re.compile(r"(?<=[.;:!?])\s+\d+\s+(?=[^\d\s])")


def strip_bible_refs(text: str) -> str:
    """Remove verse numbers and scripture references from Bible text."""
    text = _REF_RE.sub(" ", text)
    text = _BARE_REF_RE.sub(" ", text)
    text = _LEADING_VERSE_RE.sub("", text)
    text = _INLINE_VERSE_RE.sub(" ", text)
    return text


# --------------------------------------------------------------------------
# French loanwords
# --------------------------------------------------------------------------
# Curated lexicon: French spelling -> Lingala respelling (needs native review).
# Only respellings, never translations: the speaker says the loanword, the
# model just needs a stable spelling in its own grapheme inventory.
LOANWORDS: dict[str, str] = {
    "merci": "mɛrsi",
    "bonjour": "bonzur",
    "bonsoir": "bonswar",
    "pardon": "pardo",
    "bureau": "biro",
    "école": "ekolo",
    "ecole": "ekolo",
    "voiture": "vwatir",
    "téléphone": "telefone",
    "telephone": "telefone",
    "docteur": "doktɛr",
    "hôpital": "lopitalo",
    "hopital": "lopitalo",
    "pharmacie": "farmasi",
    "marché": "marse",
    "boutique": "butike",
    "taxi": "taksi",
    "bus": "bisi",
    "argent": "arzan",
    "franc": "falanga",
    "francs": "falanga",
    "dollar": "dolare",
    "dollars": "dolare",
    "euro": "ero",
    "euros": "ero",
    "minute": "miniti",
    "minutes": "miniti",
    "heure": "ngonga",
    "semaine": "poso",
    "lundi": "lendi",
    "mardi": "mardi",
    "mercredi": "mɛrkredi",
    "jeudi": "zodi",
    "vendredi": "vandredi",
    "samedi": "samdi",
    "dimanche": "dimans",
    "chef": "sɛfu",
    "papa": "papa",
    "maman": "mama",
    "cousin": "kuzɛ",
    "cousine": "kuzin",
    "oncle": "nokó",
    "tante": "tata mwasi",
    "président": "prezida",
    "president": "prezida",
    "machine": "masini",
    "lampe": "lampa",
    "table": "mesa",
    "chaise": "kiti",
    "assiette": "sani",
    "football": "futbol",
    "musique": "mizike",
    "chanson": "nzembo",
    "ok": "oke",
    "okay": "oke",
    "wifi": "wifi",
    "internet": "internɛt",
    "whatsapp": "watsap",
    "facebook": "fesbuk",
}

# Grapheme rules for unknown French-looking words, applied in order.
_FRENCH_RULES: list[tuple[str, str]] = [
    (r"eaux?$", "o"),
    (r"eau", "o"),
    (r"aux?$", "o"),
    (r"au", "o"),
    (r"oi", "wa"),
    (r"ou", "u"),
    (r"qu", "k"),
    (r"q", "k"),
    (r"ç", "s"),
    (r"ch", "s"),
    (r"c(?=[eiyéèêɛ])", "s"),
    (r"c", "k"),
    (r"ph", "f"),
    (r"gn", "ny"),
    (r"x", "ks"),
    (r"ê", "ɛ"),
    (r"è", "ɛ"),
    (r"ë", "e"),
    (r"é", "e"),
    (r"[âà]", "a"),
    (r"[îï]", "i"),
    (r"ô", "o"),
    (r"[ûü]", "u"),
    (r"ain|ein|in$", "ɛ"),
    (r"(?<=[^aeiouɛɔ])e$", ""),
    (r"(?<=[^aeiouɛɔ])es$", ""),
    (r"(?<=[aeiouɛɔ])s$", ""),
    (r"(?<=[aeiouɛɔ])t$", ""),
]
# Patterns that never occur in standard Lingala orthography.
_FRENCH_MARKERS = re.compile(r"(eau|ou|oi|qu|q|ç|ê|è|ë|ô|û|ü|î|ï|ph|gn|x)")
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def looks_french(word: str) -> bool:
    w = unicodedata.normalize("NFC", word.lower())
    return bool(_FRENCH_MARKERS.search(w))


def respell_french(word: str) -> str:
    out = word.lower()
    for pat, rep in _FRENCH_RULES:
        out = re.sub(pat, rep, out)
    return out or word


# --------------------------------------------------------------------------
# Symbols, currencies, units
# --------------------------------------------------------------------------
_SYMBOLS = [
    (re.compile(r"(\d)\s*%"), r"\1 pursa"),
    (re.compile(r"\$\s*(\d[\d\s.,]*)"), r"\1 dolare"),
    (re.compile(r"(\d)\s*\$"), r"\1 dolare"),
    (re.compile(r"(\d[\d\s.,]*)\s*(?:fc|cdf)\b", re.IGNORECASE), r"\1 falanga"),
    (re.compile(r"€\s*(\d[\d\s.,]*)"), r"\1 ero"),
    (re.compile(r"(\d)\s*€"), r"\1 ero"),
    (re.compile(r"(\d)\s*kg\b", re.IGNORECASE), r"\1 kilo"),
    (re.compile(r"(\d)\s*km\b", re.IGNORECASE), r"\1 kilometele"),
    (re.compile(r"&"), " mpe "),
    (re.compile(r"\+"), " na "),
]

_TIME_RE = re.compile(r"\b(\d{1,2})\s*[h:]\s*(\d{2})\b")
_DECIMAL_HALF_RE = re.compile(r"\b(\d+)[.,]5\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d ]{6,}\d)(?!\d)")
_THOUSANDS_RE = re.compile(r"\b(\d{1,3}(?:[ .]\d{3})+)\b")
_INT_RE = re.compile(r"\d+")


def _time_to_words(m: re.Match) -> str:
    h, mnt = int(m.group(1)), int(m.group(2))
    if mnt == 0:
        return f"ngonga {number_to_words(h)}"
    if mnt == 30:
        return f"ngonga {number_to_words(h)} na ndambo"
    return f"ngonga {number_to_words(h)} na miniti {number_to_words(mnt)}"


def expand_numbers(text: str) -> str:
    text = _TIME_RE.sub(_time_to_words, text)
    text = re.sub(r"\bngonga\s+ngonga\b", "ngonga", text)
    text = _PHONE_RE.sub(lambda m: " " + digits_to_words(m.group(0)) + " ", text)
    text = _THOUSANDS_RE.sub(lambda m: re.sub(r"[ .]", "", m.group(1)), text)
    text = _DECIMAL_HALF_RE.sub(lambda m: f"{number_to_words(int(m.group(1)))} na ndambo", text)

    def _int(m: re.Match) -> str:
        s = m.group(0)
        if len(s) > 1 and s.startswith("0"):
            return digits_to_words(s)
        return number_to_words(int(s))

    return _INT_RE.sub(_int, text)


# --------------------------------------------------------------------------
# Tones
# --------------------------------------------------------------------------
def normalize_tones(text: str, mode: str = "keep") -> str:
    """Normalize tone diacritics.

    mode="keep": acute stays; circumflex (falling) and caron (rising) become
                 acute, because the base vocabulary has no other tone mark.
    mode="strip": remove all tone marks (for ASR comparison).
    """
    decomposed = unicodedata.normalize("NFD", text)
    out = []
    for ch in decomposed:
        if ch in TONE_MARKS:
            if mode == "strip":
                continue
            out.append(ACUTE if ch in (CIRCUMFLEX, CARON, ACUTE) else ch)
        else:
            out.append(ch)
    return unicodedata.normalize("NFC", "".join(out))


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------
_QUOTES = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "ʼ": "'",
        "`": "'",
        "´": "'",
        "“": '"',
        "”": '"',
        "«": '"',
        "»": '"',
        "–": "-",
        "−": "-",
        "Ɛ": "ɛ",
        "Ɔ": "ɔ",  # uppercase open vowels
    }
)


@dataclass
class NormalizerConfig:
    tone_mode: str = "keep"  # keep | strip
    loanwords: str = "respell"  # respell | keep
    strip_bible: bool = False
    extra_lexicon: dict[str, str] = field(default_factory=dict)


def _apply_loanwords(text: str, cfg: NormalizerConfig) -> str:
    lex = {**LOANWORDS, **cfg.extra_lexicon}

    def repl(m: re.Match) -> str:
        w = m.group(0)
        key = unicodedata.normalize("NFC", w.lower())
        if key in lex:
            return lex[key]
        if cfg.loanwords == "respell" and looks_french(key):
            return respell_french(key)
        return w

    return _WORD_RE.sub(repl, text)


def normalize(text: str, cfg: NormalizerConfig | None = None, *, source: str | None = None) -> str:
    """Normalize Lingala text for TTS training and inference.

    ``source="bible"`` turns on verse/reference stripping.
    """
    cfg = cfg or NormalizerConfig()
    t = unicodedata.normalize("NFC", text).translate(_QUOTES)
    t = t.lower()
    if cfg.strip_bible or source == "bible":
        t = strip_bible_refs(t)
    for pat, rep in _SYMBOLS:
        t = pat.sub(rep, t)
    t = expand_numbers(t)
    t = t.replace('"', " ")
    t = re.sub(r"[\[\]{}<>*_#/\\|~^=@]", " ", t)
    t = _apply_loanwords(t, cfg)
    t = normalize_tones(t, cfg.tone_mode)
    t = unicodedata.normalize("NFC", t)
    t = "".join(ch for ch in t if _char_ok(ch))
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([,.;:!?])\1+", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip(" -")
    return t


def _char_ok(ch: str) -> bool:
    if ch in MODEL_CHARS:
        return True
    # precomposed char whose decomposition is fully in-vocab (e.g. ɛ + acute)
    dec = unicodedata.normalize("NFD", ch)
    return len(dec) > 1 and all(c in MODEL_CHARS for c in dec)


def normalize_for_asr(text: str) -> str:
    """Comparison form for CER: no tones, no punctuation, single spaces."""
    t = normalize(text, NormalizerConfig(tone_mode="strip"))
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def has_tone_marks(text: str) -> bool:
    return any(c in TONE_MARKS for c in unicodedata.normalize("NFD", text))
