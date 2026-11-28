from datetime import UTC, datetime, timedelta
from typing import Any

from src.apps.torrent_blocker.domain.logic import (
    latest_per_user,
    parse_report,
    select_new,
    should_alert,
)
from src.apps.torrent_blocker.domain.models import TorrentReport

NOW = datetime(2026, 11, 28, 15, 40, tzinfo=UTC)
COOLDOWN = timedelta(hours=6)


def _record(report_id: float = 7.0, user_id: float = 42.0) -> dict[str, Any]:
    return {
        "id": report_id,
        "userId": user_id,
        "nodeId": 3.0,
        "user": {"username": "tg_x"},
        "node": {"uuid": "n-1", "name": "RU-CASC-1", "countryCode": "RU"},
        "report": {
            "actionReport": {
                "blocked": True,
                "ip": "1.2.3.4",
                "blockDuration": 900,
                "willUnblockAt": "2026-11-28T15:55:00.000Z",
                "userId": "42",
                "processedAt": "2026-11-28T15:40:00.000Z",
            },
            "xrayReport": {
                "network": "tcp",
                "destination": "5.6.7.8:51413",
                "ts": 1.0,
            },
        },
        "createdAt": "2026-11-28T15:40:00.000Z",
    }


def _report(report_id: int, user_uuid: str = "u-1", at: datetime = NOW) -> TorrentReport:
    return TorrentReport(
        report_id=report_id,
        remnawave_user_id=42,
        user_uuid=user_uuid,
        username="tg_x",
        node_name="RU-CASC-1",
        ip="1.2.3.4",
        destination="5.6.7.8:51413",
        network="tcp",
        reported_at=at,
    )


def test_parse_report_reads_panel_record() -> None:
    report = parse_report(_record())
    assert report.report_id == 7
    assert report.remnawave_user_id == 42
    assert report.user_uuid == "42"  # numeric panel id, as the users domain keys it
    assert report.username == "tg_x"
    assert report.node_name == "RU-CASC-1"
    assert report.ip == "1.2.3.4"
    assert report.destination == "5.6.7.8:51413"
    assert report.network == "tcp"
    assert report.reported_at == NOW
    assert report.reported_at.tzinfo is not None


def test_select_new_skips_known_and_duplicates() -> None:
    reports = [_report(1), _report(2), _report(2), _report(3)]
    assert [r.report_id for r in select_new(reports, {1})] == [2, 3]


def test_latest_per_user_keeps_newest() -> None:
    old = _report(1, at=NOW - timedelta(minutes=15))
    new = _report(2, at=NOW)
    other = _report(3, user_uuid="u-2")
    result = latest_per_user([new, old, other])
    assert result == {"u-1": new, "u-2": other}


def test_should_alert_first_time() -> None:
    assert should_alert(None, NOW, COOLDOWN) is True


def test_should_alert_within_cooldown() -> None:
    assert should_alert(NOW - timedelta(hours=5), NOW, COOLDOWN) is False


def test_should_alert_after_cooldown() -> None:
    assert should_alert(NOW - timedelta(hours=6), NOW, COOLDOWN) is True
