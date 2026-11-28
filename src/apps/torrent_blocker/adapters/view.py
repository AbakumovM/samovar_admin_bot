from datetime import datetime, timedelta

from sqlalchemy import BigInteger, any_, bindparam, func, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from src.apps.torrent_blocker.adapters.orm import (
    TorrentBlockerAlertModel,
    TorrentBlockerReportModel,
)
from src.apps.torrent_blocker.domain.models import ReportCounts


class PostgresTorrentReportView:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def known_ids(self, ids: list[int]) -> set[int]:
        if not ids:
            return set()
        # One array bind instead of an IN-list: asyncpg caps a query at 32767 params.
        id_array = bindparam("ids", ids, type_=ARRAY(BigInteger))
        result = await self._session.execute(
            select(TorrentBlockerReportModel.report_id).where(
                TorrentBlockerReportModel.report_id == any_(id_array)
            )
        )
        return {int(row) for row in result.scalars().all()}

    async def counts(self, user_uuid: str, now: datetime) -> ReportCounts:
        m = TorrentBlockerReportModel
        result = await self._session.execute(
            select(
                func.count().filter(m.reported_at >= now - timedelta(hours=24)),
                func.count(),
                func.min(m.reported_at),
            ).where(m.user_uuid == user_uuid)
        )
        last_24h, total, first_at = result.one()
        return ReportCounts(last_24h=int(last_24h), total=int(total), first_at=first_at or now)

    async def last_notified(self, user_uuid: str) -> datetime | None:
        result = await self._session.execute(
            select(TorrentBlockerAlertModel.notified_at).where(
                TorrentBlockerAlertModel.user_uuid == user_uuid
            )
        )
        return result.scalar_one_or_none()
