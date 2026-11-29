import pytest

from services import sources
from utils.misc.i18n import LANGUAGES, Translator


def test_sources_have_texts_in_all_languages():
    tr = Translator()
    for lang in LANGUAGES:
        keys = tr.keys(lang)
        for code in (*sources.SOURCES, sources.UNKNOWN):
            assert f"source.{code}" in keys, (lang, code)


def test_label_key():
    assert sources.label_key("instagram") == "source.instagram"
    assert sources.label_key(None) == "source.unknown"
    assert sources.label_key("hack") == "source.unknown"
    assert sources.is_valid("tiktok") and not sources.is_valid("unknown")


def test_sources_text_sorted_and_merged():
    pytest.importorskip("aiogram")
    pytest.importorskip("sqlalchemy")
    from handlers.admins.stats import sources_text

    t = Translator().bind("uz")
    text = sources_text(t, {"friend": 1, "instagram": 5, None: 2, "bad": 1})
    assert text.splitlines() == ["• Instagram: 5", "• Noma'lum: 3", "• Do'st / tanish: 1"]
    assert sources_text(t, {}) == t("stats.sources_empty")
