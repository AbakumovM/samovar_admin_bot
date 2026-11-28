from datetime import UTC, datetime

import pytest

from src.apps.torrent_blocker.domain.formatting import _times, format_alert
from src.apps.torrent_blocker.domain.models import (
    ReportCounts,
    TorrentAlert,
    TorrentReport,
    TrafficSummary,
)

NOW = datetime(2026, 11, 28, 15, 40, tzinfo=UTC)
_GB = 1024**3


def _alert(
    username: str = "tg_x",
    telegram_id: int | None = 555,
    traffic: TrafficSummary | None = None,
) -> TorrentAlert:
    report = TorrentReport(
        report_id=7,
        remnawave_user_id=42,
        user_uuid="u-1",
        username=username,
        node_name="RU-CASC-1",
        ip="1.2.3.4",
        destination="5.6.7.8:51413",
        network="tcp",
        reported_at=NOW,
    )
    return TorrentAlert(
        report=report,
        counts=ReportCounts(last_24h=3, total=7, first_at=NOW),
        telegram_id=telegram_id,
        traffic=traffic,
    )


def test_format_alert_full() -> None:
    traffic = TrafficSummary(today_bytes=int(48.2 * _GB), avg_daily_bytes=6.1 * _GB)
    lines = format_alert(_alert(traffic=traffic)).split("\n")
    assert lines == [
        "🧲 Торрент: tg_x",
        "Telegram: 555",
        'Нода: RU-CASC-1 · IP <a href="https://ipinfo.io/1.2.3.4">1.2.3.4</a>',
        "Куда: 5.6.7.8:51413 tcp",
        "Поймали: 3 раза за 24 ч, всего 7 (первый раз 28.11 18:40 МСК)",
        "Трафик: сегодня 48.2 GB (с 03:00 МСК), обычно ~6.1 GB/день",
    ]


def test_format_alert_without_telegram_and_traffic() -> None:
    text = format_alert(_alert(telegram_id=None, traffic=None))
    assert "Telegram:" not in text
    assert "Трафик:" not in text


def test_format_alert_escapes_username() -> None:
    assert "🧲 Торрент: a&lt;b&amp;c" in format_alert(_alert(username="a<b&c"))


@pytest.mark.parametrize(
    ("n", "expected"),
    [(1, "1 раз"), (3, "3 раза"), (7, "7 раз"), (12, "12 раз"), (21, "21 раз"), (22, "22 раза")],
)
def test_times(n: int, expected: str) -> None:
    assert _times(n) == expected
