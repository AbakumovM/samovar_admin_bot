from typing import Protocol

from src.apps.torrent_blocker.domain.models import TorrentReport


class TorrentReportGateway(Protocol):
    async def save_reports(self, reports: list[TorrentReport]) -> None: ...
