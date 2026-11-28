"""Tests for the parts that don't need a GPU, a microphone or Windows."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from hotkey import MOD_NOREPEAT, parse_hotkey  # noqa: E402
from interpreter import FRAME_SAMPLES, SAMPLE_RATE, Segmenter, clean_transcript  # noqa: E402

QUIET = np.zeros(FRAME_SAMPLES, np.int16)
LOUD = (np.sin(np.arange(FRAME_SAMPLES) / 3) * 8000).astype(np.int16)


def run(frames):
    seg = Segmenter(lambda f: np.abs(f).mean() > 1000)  # fake VAD: loud = speech
    return [a for f in frames if (a := seg.push(f)) is not None]


# ── sentence detection ──
def test_sentence_ends_after_silence():
    out = run([QUIET] * 20 + [LOUD] * 50 + [QUIET] * 30)
    assert len(out) == 1
    assert 1.5 <= len(out[0]) / SAMPLE_RATE <= 3.0
    assert out[0].dtype == np.float32 and np.abs(out[0]).max() <= 1.0


def test_short_noise_is_ignored():
    assert run([QUIET] * 20 + [LOUD] * 5 + [QUIET] * 40) == []


def test_long_speech_is_cut_at_max_length():
    out = run([LOUD] * 1000)
    assert len(out) >= 2
    assert len(out[0]) / SAMPLE_RATE == pytest.approx(config.MAX_SEGMENT_SECONDS, abs=0.1)


# ── whisper output cleaning ──
@pytest.mark.parametrize("text", [" ترجمة نانسي قنقر ", "...", "؟", "  "])
def test_hallucinations_and_noise_removed(text):
    assert clean_transcript(text) == ""


def test_real_sentence_kept():
    assert clean_transcript("كيفك يا زلمة؟") == "كيفك يا زلمة"


# ── hotkey ──
def test_default_hotkey():
    assert parse_hotkey("ctrl+alt+b") == (MOD_NOREPEAT | 0x2 | 0x1, ord("B"))


def test_function_keys_and_spaces():
    assert parse_hotkey(" Shift + F9 ") == (MOD_NOREPEAT | 0x4, 0x78)


@pytest.mark.parametrize("bad", ["", "ctrl+", "hyper+b", "ctrl+enter"])
def test_bad_hotkeys_are_rejected(bad):
    with pytest.raises(ValueError):
        parse_hotkey(bad)


# ── languages ──
from languages import mark_order, pair_label, pick_language, resolve_pair, strip_tashkeel, system_prompt  # noqa: E402


def test_forced_language_wins():
    assert pick_language("fa", [("fa", 0.6), ("ar", 0.3)], forced="he") == "he"


def test_auto_keeps_a_supported_guess():
    assert pick_language("en", [("en", 0.9)]) == "en"


def test_arabic_heard_as_persian_falls_back_to_arabic():
    assert pick_language("fa", [("fa", 0.55), ("ar", 0.30), ("he", 0.05), ("ur", 0.04)]) == "ar"


def test_nothing_supported_returns_none():
    assert pick_language("ja", [("ja", 0.9), ("zh", 0.1)]) is None


def test_tashkeel_is_stripped_for_display_only():
    assert strip_tashkeel("وَيْنْ صِرْتْ؟") == "وين صرت؟"


def test_arabic_target_asks_for_diacritics_and_dialect():
    p = system_prompt("he", "ar", "palestinian")
    assert "tashkeel" in p and "Palestinian" in p and "Hebrew" in p


def test_msa_style():
    assert "Modern Standard Arabic" in system_prompt("en", "ar", "msa")


def test_hebrew_target_has_no_diacritics_request():
    assert "tashkeel" not in system_prompt("ar", "he")


def test_pair_labels():
    assert pair_label("ar", "he") == "Arabic to Hebrew"
    assert pair_label("auto", "en") == "To English"


def test_mark_reads_in_the_direction_of_the_target():
    assert mark_order("ar", "he") == ("א", "ع")   # into Hebrew: from the right
    assert mark_order("he", "en") == ("א", "A")   # into English: from the left
    assert mark_order("en", "ar") == ("ع", "A")


@pytest.mark.parametrize("speak,hear,side,value,expected", [
    ("ar", "he", "hear", "en", ("ar", "en")),       # plain change
    ("ar", "he", "hear", "ar", ("he", "ar")),       # same as speak: swap
    ("ar", "he", "speak", "he", ("he", "ar")),      # same as hear: swap
    ("auto", "he", "speak", "he", ("he", "ar")),    # from auto, pick another target
    ("auto", "he", "hear", "en", ("auto", "en")),
])
def test_resolve_pair(speak, hear, side, value, expected):
    assert resolve_pair(speak, hear, side, value) == expected


# ── mixing into the call ──
import collections  # noqa: E402

from interpreter import resample, take  # noqa: E402


def test_resample_keeps_duration():
    x = np.ones(16000, np.float32)          # 1 s at 16 kHz
    assert len(resample(x, 16000, 22050)) == 22050


def test_take_pads_and_splits_chunks():
    q = collections.deque([np.ones(3, np.float32), np.full(4, 2, np.float32)])
    assert take(q, 5).tolist() == [1, 1, 1, 2, 2]
    assert take(q, 5).tolist() == [2, 2, 0, 0, 0]   # the rest, then silence
    assert not q


# ── Windows encoding (the cp1252 crash from the first real run) ──
def test_voice_config_becomes_readable_as_cp1252(tmp_path):
    import json

    from download_models import make_ascii
    cfg = {"espeak": {"voice": "he"}, "phoneme_id_map": {"ɐ": [50], "ʃ": [96], "ⱱ": [129]}}
    p = tmp_path / "voice.onnx.json"
    p.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(UnicodeDecodeError):           # what piper-onnx hit on Windows
        p.read_text(encoding="cp1252")
    make_ascii(str(p))
    assert json.loads(p.read_text(encoding="cp1252")) == cfg


# ── echo ──
from languages import target_script_share  # noqa: E402


def test_echo_signature_is_detected():
    assert target_script_share("أنا قצת ايف, تודה شשל", "he") > 0.3        # the real echo from the log


def test_code_switching_is_not_echo():
    assert target_script_share("مرحبا يا غادي شو الأخبار", "he") == 0
    assert target_script_share("بدي أروح على ה-meeting بكرا", "he") < 0.3   # a borrowed word is fine
    assert target_script_share("بدي اعمل תור عند الدكتور", "he") < 0.3


def test_translator_retries_when_it_copies_context(monkeypatch):
    import interpreter
    t = interpreter.Translator()
    t.pair = ("ar", "he")
    t.history.append(("مرحبا", "אני קצת עייף, תודה ששאלת."))
    answers = iter(["אני קצת עייף, תודה ששאלת.", "בסדר גמור"])
    monkeypatch.setattr(t, "_ask", lambda text, prompt: next(answers))
    assert t.translate("كل شي تمام", "ar", "he") == "בסדר גמור"


def test_context_is_background_not_chat_turns():
    import interpreter
    t = interpreter.Translator()
    t.pair = ("ar", "he")
    t.history.append(("مرحبا", "שלום"))
    msgs = t._messages("لا مش واضح")
    last = msgs[-1]["content"]
    assert "background only" in last and "مرحبا" in last and "<text>لا مش واضح</text>" in last
    assert "שלום" not in str(msgs[-1])      # old translations are never shown as answers
    assert msgs[1]["content"] == "תסביר לי בבקשה"   # worked example: a request gets translated


def test_reply_detection_and_retry(monkeypatch):
    import interpreter
    assert interpreter._looks_like_a_reply("لا مش واضح", "מה אתה רוצה שאסביר?")
    assert not interpreter._looks_like_a_reply("كيفك؟", "מה שלומך?")
    t = interpreter.Translator()
    t.pair = ("ar", "he")
    t.history.append(("مرحبا", "שלום"))
    answers = iter(["מה אתה רוצה שאסביר?", "לא, זה לא ברור"])
    monkeypatch.setattr(t, "_ask", lambda text, prompt: next(answers))
    assert t.translate("لا مش واضح", "ar", "he") == "לא, זה לא ברור"
