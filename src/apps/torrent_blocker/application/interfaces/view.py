from datetime import datetime
from typing import Protocol

from src.apps.torrent_blocker.domain.models import ReportCounts


class TorrentReportView(Protocol):
    async def known_ids(self, ids: list[int]) -> set[int]: ...
    async def counts(self, user_uuid: str, now: datetime) -> ReportCounts: ...
    async def last_notified(self, user_uuid: str) -> datetime | None: ...
