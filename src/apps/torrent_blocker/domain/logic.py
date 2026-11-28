from datetime import datetime, timedelta
from typing import Any

from src.apps.torrent_blocker.domain.models import TorrentReport


def parse_report(record: dict[str, Any]) -> TorrentReport:
    """One record of GET /node-plugins/torrent-blocker (panel ids come as floats).

    Panel 3.2.3 users have no uuid — the numeric id is the stable key, stored as
    `user_uuid` the same way the `users` domain does (str of the id).
    """
    report = record["report"]
    user_id = int(record["userId"])
    return TorrentReport(
        report_id=int(record["id"]),
        remnawave_user_id=user_id,
        user_uuid=str(user_id),
        username=str(record["user"]["username"]),
        node_name=str(record["node"]["name"]),
        ip=str(report["actionReport"]["ip"]),
        destination=str(report["xrayReport"]["destination"]),
        network=str(report["xrayReport"]["network"]),
        reported_at=datetime.fromisoformat(str(record["createdAt"])),
    )


def select_new(reports: list[TorrentReport], known_ids: set[int]) -> list[TorrentReport]:
    seen = set(known_ids)
    result: list[TorrentReport] = []
    for report in reports:
        if report.report_id in seen:
            continue
        seen.add(report.report_id)
        result.append(report)
    return result


def latest_per_user(reports: list[TorrentReport]) -> dict[str, TorrentReport]:
    latest: dict[str, TorrentReport] = {}
    for report in reports:
        current = latest.get(report.user_uuid)
        if current is None or report.reported_at > current.reported_at:
            latest[report.user_uuid] = report
    return latest


def should_alert(last_notified_at: datetime | None, now: datetime, cooldown: timedelta) -> bool:
    """The plugin re-bans every few minutes while a user torrents — one card per cooldown."""
    return last_notified_at is None or now - last_notified_at >= cooldown
