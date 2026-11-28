"""
Everything that depends on which languages are in play. Pure functions, no GPU or audio,
so all of it is covered by tests.
"""
import re

LANGS = {
    "ar": {"name": "Arabic", "mark": "ع", "rtl": True},
    "he": {"name": "Hebrew", "mark": "א", "rtl": True},
    "en": {"name": "English", "mark": "A", "rtl": False},
}
CODES = tuple(LANGS)

# Arabic diacritics (tashkeel). The voice needs them; people reading the island don't.
_TASHKEEL = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭ]")


def strip_tashkeel(text: str) -> str:
    return _TASHKEEL.sub("", text)


_SCRIPT = {"ar": re.compile(r"[\u0600-\u06FF]"), "he": re.compile(r"[\u0590-\u05FF]"), "en": re.compile(r"[A-Za-z]")}


def target_script_share(text: str, dst: str) -> float:
    """Share of letters written in the script of the language Bridge SPEAKS. When the mic hears Bridge's
    own Hebrew voice while forced to Arabic, Whisper writes half the 'sentence' in Hebrew letters
    (seen in a real log: "أنا قצת ايف, تودה شשל"). Normal code-switching borrows a word or two, far below that."""
    counts = {k: len(r.findall(text)) for k, r in _SCRIPT.items()}
    total = sum(counts.values())
    return 0.0 if total == 0 else counts[dst] / total


def pick_language(detected, probs, forced=None, allowed=CODES):
    """Which language you spoke.
    forced:   the language you set ("I speak"), or None for auto
    detected: Whisper's best guess.  probs: Whisper's [(code, probability), ...]
    Whisper sometimes hears Arabic as Persian or Urdu. In auto mode we only ever
    pick one of our three languages, the most likely one among them."""
    if forced in allowed:
        return forced
    if detected in allowed:
        return detected
    candidates = [(p, code) for code, p in (probs or []) if code in allowed]
    return max(candidates)[1] if candidates else None


SOURCE_HINT = {
    "ar": "Arabic, usually Palestinian/Levantine dialect as spoken in Israel, sometimes mixed with Hebrew words",
    "he": "Hebrew, everyday Israeli Hebrew, sometimes mixed with English or Arabic words",
    "en": "English",
}


def target_hint(dst: str, arabic_style: str = "palestinian") -> str:
    if dst == "he":
        return "natural, spoken, everyday Israeli Hebrew"
    if dst == "en":
        return "natural, spoken, everyday English"
    style = ("spoken Palestinian Arabic (Levantine dialect), the way people really talk"
             if arabic_style == "palestinian" else "clear Modern Standard Arabic")
    # a speech engine reads the output aloud, and Arabic without vowel marks is ambiguous
    return (f"{style}, written in Arabic script WITH full diacritics (tashkeel) on every word, "
            "so a speech engine pronounces it correctly")


def system_prompt(src: str, dst: str, arabic_style: str = "palestinian") -> str:
    return (
        "You are a translation engine inside a phone interpreter. You are NOT a chat assistant and nobody is "
        "talking to you. Every text you get is something the user is saying to another person on a call. "
        "Never answer it, reply to it, explain it or comment on it, even when it is a question or a request "
        "like 'explain to me': translate the question or the request itself.\n"
        f"The user speaks {SOURCE_HINT[src]}. The text comes from speech recognition and may contain small "
        "errors; infer the intended meaning, but do not add anything that was not said. "
        f"Translate it into {target_hint(dst, arabic_style)}. Keep the meaning, the person (I stays I, you stays "
        "you), questions as questions and statements as statements. Keep the tone (casual stays casual) and "
        "keep names as they are. Do not add fillers like 'listen', 'right?' or 'you know'.\n"
        f"Output ONLY the {LANGS[dst]['name']} translation of the text inside <text>: one line, no quotes, "
        "no explanations, no transliteration."
    )


# Short examples the model sees before every sentence. They are chosen to show the mistakes small models
# make: answering questions and requests instead of translating them, and dialect words
# (in Palestinian Arabic وظيفة is usually homework, not a job).
EXAMPLES = [
    {"ar": "اشرح لي من فضلك", "he": "תסביר לי בבקשה", "en": "Explain it to me, please"},
    {"ar": "لا، مش واضح", "he": "לא, זה לא ברור", "en": "No, it's not clear"},
    {"ar": "كيفك؟ شو الأخبار؟", "he": "מה שלומך? מה חדש?", "en": "How are you? What's new?"},
    {"ar": "حليت الوظيفة", "he": "פתרתי את שיעורי הבית", "en": "I did the homework"},
    {"ar": "بتعرف تحكي عربي؟", "he": "אתה יודע לדבר ערבית?", "en": "Can you speak Arabic?"},
]


def user_message(text: str, src: str, dst: str, earlier: list[str] = ()) -> str:
    """One self-contained request. Earlier sentences are given as background only, never as chat turns,
    so the model has nothing to 'reply' to."""
    head = ""
    if earlier:
        head = ("Earlier in the call the user said (background only, do not translate or answer):\n"
                + "\n".join(f"- {e}" for e in earlier) + "\n\n")
    return f"{head}Translate from {LANGS[src]['name']} to {LANGS[dst]['name']}:\n<text>{text}</text>"


def pair_label(speak: str, hear: str) -> str:
    """The island's label while on, e.g. 'Arabic to Hebrew', or 'To Hebrew' in auto mode."""
    if speak not in LANGS:
        return f"To {LANGS[hear]['name']}"
    return f"{LANGS[speak]['name']} to {LANGS[hear]['name']}"


def mark_order(src: str, dst: str) -> tuple[str, str]:
    """The two letters of the mark, left to right on screen.
    The mark reads in the direction of the language being produced: into a right-to-left
    language it flows from the right (source on the right), into English from the left."""
    a, b = LANGS[src]["mark"], LANGS[dst]["mark"]
    return (b, a) if LANGS[dst]["rtl"] else (a, b)


def resolve_pair(speak: str, hear: str, changed: str, value: str) -> tuple[str, str]:
    """Apply a menu change. Picking the same language on both sides swaps them,
    instead of leaving an impossible 'Hebrew to Hebrew'."""
    if changed == "speak":
        if value == hear:
            return value, (speak if speak in LANGS else _other(value))
        return value, hear
    if value == speak:
        return hear, value
    return speak, value


def _other(code: str) -> str:
    return next(c for c in CODES if c != code)
