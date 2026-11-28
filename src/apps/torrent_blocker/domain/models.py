from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TorrentReport:
    report_id: int
    remnawave_user_id: int
    user_uuid: str
    username: str
    node_name: str
    ip: str
    destination: str
    network: str
    reported_at: datetime


@dataclass(frozen=True)
class ReportCounts:
    last_24h: int
    total: int
    first_at: datetime


@dataclass(frozen=True)
class TrafficSummary:
    today_bytes: int
    avg_daily_bytes: float


@dataclass(frozen=True)
class TorrentAlert:
    report: TorrentReport  # the user's newest report
    counts: ReportCounts
    telegram_id: int | None
    traffic: TrafficSummary | None
