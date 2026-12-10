from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.apps.torrent_blocker.adapters.orm import TorrentBlockerReportModel
from src.apps.torrent_blocker.domain.models import TorrentReport


class PostgresTorrentReportGateway:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save_reports(self, reports: list[TorrentReport]) -> None:
        if not reports:
            return
        rows = [
            {
                "report_id": r.report_id,
                "user_uuid": r.user_uuid,
                "remnawave_user_id": r.remnawave_user_id,
                "username": r.username,
                "node_name": r.node_name,
                "ip": r.ip,
                "destination": r.destination,
                "network": r.network,
                "reported_at": r.reported_at,
            }
            for r in reports
        ]
        stmt = pg_insert(TorrentBlockerReportModel).values(rows)
        await self._session.execute(stmt.on_conflict_do_nothing(index_elements=["report_id"]))
