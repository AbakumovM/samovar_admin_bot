from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession

from src.apps.torrent_blocker.adapters.gateway import PostgresTorrentReportGateway
from src.apps.torrent_blocker.adapters.view import PostgresTorrentReportView
from src.apps.torrent_blocker.application.interfaces.gateway import TorrentReportGateway
from src.apps.torrent_blocker.application.interfaces.view import TorrentReportView


class TorrentBlockerAdaptersProvider(Provider):
    scope = Scope.REQUEST

    @provide
    async def torrent_report_gateway(self, session: AsyncSession) -> TorrentReportGateway:
        return PostgresTorrentReportGateway(session=session)

    @provide
    async def torrent_report_view(self, session: AsyncSession) -> TorrentReportView:
        return PostgresTorrentReportView(session=session)
