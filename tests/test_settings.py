import logging
from pathlib import Path

import pytest

from data.settings import ConfigError, build_settings

VALID = {
    "BOT_TOKEN": "123456789:AAH_test_token_abcdefghijklmnopqrstuv",
    "DEVELOPER_ID": "8897276236",
    "BILLZ_SECRET_TOKEN": "test-billz-key",
}


def test_valid_settings_with_defaults():
    s = build_settings(VALID)
    assert s.developer_id == 8897276236
    assert s.database_url == "sqlite+aiosqlite:///bestshop.db"  # Windows uchun standart: SQLite
    assert s.is_sqlite
    assert s.timezone_name == "Asia/Tashkent"
    assert s.log_level == logging.INFO
    assert s.log_dir == Path("logs")
    assert s.billz_base_url == "https://api-admin.billz.ai"
    assert s.billz_read_only is True  # xavfsiz standart: avval faqat o'qish
    assert s.billz_sync_seconds == 120
    assert s.billz_shop_id == ""


def test_optional_values_are_read():
    s = build_settings(
        {
            **VALID,
            "DATABASE_URL": "postgresql+asyncpg://u:p@localhost:5432/db",
            "TIMEZONE": "Europe/Moscow",
            "LOG_LEVEL": "debug",
            "LOG_DIR": "/var/log/bot",
            "BILLZ_READ_ONLY": "false",
            "BILLZ_SYNC_SECONDS": "90",
            "BILLZ_SHOP_ID": "2489E9AD-2EE2-8E00-8EC9-32D5F69181C0",
            "BILLZ_BASE_URL": "https://api-admin.billz.ai/",
        }
    )
    assert not s.is_sqlite
    assert s.timezone_name == "Europe/Moscow"
    assert s.log_level == logging.DEBUG
    assert s.billz_read_only is False
    assert s.billz_sync_seconds == 90
    assert s.billz_base_url == "https://api-admin.billz.ai"


def test_whitespace_is_trimmed():
    assert build_settings({**VALID, "DEVELOPER_ID": "  42  "}).developer_id == 42


def test_all_problems_reported_at_once():
    with pytest.raises(ConfigError) as exc:
        build_settings({})
    problems = " ".join(exc.value.problems)
    assert len(exc.value.problems) == 3
    for key in ("BOT_TOKEN", "DEVELOPER_ID", "BILLZ_SECRET_TOKEN"):
        assert key in problems


@pytest.mark.parametrize(
    "key, value, expected",
    [
        ("BOT_TOKEN", "not-a-token", "BOT_TOKEN"),
        ("DEVELOPER_ID", "abc", "DEVELOPER_ID"),
        ("DEVELOPER_ID", "-5", "DEVELOPER_ID"),
        ("DATABASE_URL", "postgresql://user:pass@localhost/db", "DATABASE_URL"),
        ("DATABASE_URL", "sqlite:///bestshop.db", "DATABASE_URL"),
        ("TIMEZONE", "Mars/Olympus", "TIMEZONE"),
        ("LOG_LEVEL", "LOUD", "LOG_LEVEL"),
        ("BILLZ_READ_ONLY", "balki", "BILLZ_READ_ONLY"),
        ("BILLZ_SYNC_SECONDS", "10", "BILLZ_SYNC_SECONDS"),
        ("BILLZ_SHOP_ID", "do'kon-1", "BILLZ_SHOP_ID"),
        ("BILLZ_BASE_URL", "http://api-admin.billz.ai", "BILLZ_BASE_URL"),
    ],
)
def test_invalid_values(key, value, expected):
    with pytest.raises(ConfigError) as exc:
        build_settings({**VALID, key: value})
    assert len(exc.value.problems) == 1
    assert expected in exc.value.problems[0]


def test_error_message_does_not_leak_secrets():
    bad = "123:short"
    with pytest.raises(ConfigError) as exc:
        build_settings({**VALID, "BOT_TOKEN": bad, "BILLZ_READ_ONLY": "x"})
    assert bad not in str(exc.value)
    assert "test-billz-key" not in str(exc.value)
