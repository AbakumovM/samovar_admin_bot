from datetime import datetime, timedelta

from sqlalchemy import BigInteger, any_, bindparam, func, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.apps.torrent_blocker.adapters.orm import TorrentBlockerReportModel
from src.apps.torrent_blocker.domain.models import ReportCounts, TorrentReport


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

    async def users_since(self, since: datetime) -> int:
        m = TorrentBlockerReportModel
        result = await self._session.execute(
            select(func.count(func.distinct(m.user_uuid))).where(m.reported_at >= since)
        )
        return int(result.scalar_one())

    async def latest_per_user_since(self, since: datetime, limit: int) -> list[TorrentReport]:
        """Each user's newest report since `since`, newest users first."""
        m = TorrentBlockerReportModel
        latest = (
            select(m)
            .where(m.reported_at >= since)
            .distinct(m.user_uuid)
            .order_by(m.user_uuid, m.reported_at.desc())
            .subquery()
        )
        row = aliased(m, latest)
        result = await self._session.execute(
            select(row).order_by(row.reported_at.desc()).limit(limit)
        )
        return [
            TorrentReport(
                report_id=r.report_id,
                remnawave_user_id=r.remnawave_user_id,
                user_uuid=r.user_uuid,
                username=r.username,
                node_name=r.node_name,
                ip=r.ip,
                destination=r.destination,
                network=r.network,
                reported_at=r.reported_at,
            )
            for r in result.scalars().all()
        ]
