from datetime import datetime
from typing import Protocol

from src.apps.torrent_blocker.domain.models import TorrentReport


class TorrentReportGateway(Protocol):
    async def save_reports(self, reports: list[TorrentReport]) -> None: ...
    async def mark_notified(self, user_uuid: str, at: datetime) -> None: ...
