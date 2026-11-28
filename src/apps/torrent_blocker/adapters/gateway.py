from datetime import datetime

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.apps.torrent_blocker.adapters.orm import (
    TorrentBlockerAlertModel,
    TorrentBlockerReportModel,
)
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

    async def mark_notified(self, user_uuid: str, at: datetime) -> None:
        stmt = pg_insert(TorrentBlockerAlertModel).values(user_uuid=user_uuid, notified_at=at)
        stmt = stmt.on_conflict_do_update(index_elements=["user_uuid"], set_={"notified_at": at})
        await self._session.execute(stmt)
