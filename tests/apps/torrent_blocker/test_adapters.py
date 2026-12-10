from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

from sqlalchemy.dialects import postgresql

from src.apps.torrent_blocker.adapters.gateway import PostgresTorrentReportGateway
from src.apps.torrent_blocker.adapters.view import PostgresTorrentReportView
from src.apps.torrent_blocker.domain.models import TorrentReport

NOW = datetime(2026, 11, 28, 15, 40, tzinfo=UTC)


def _session() -> MagicMock:
    session = MagicMock()
    result = MagicMock()
    result.all = MagicMock(return_value=[])
    result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
    session.execute = AsyncMock(return_value=result)
    return session


def _compiled(session: MagicMock) -> postgresql.base.PGCompiler:
    stmt = session.execute.await_args.args[0]
    return stmt.compile(
        dialect=postgresql.asyncpg.dialect(), compile_kwargs={"render_postcompile": True}
    )


def _report(report_id: int) -> TorrentReport:
    return TorrentReport(
        report_id=report_id,
        remnawave_user_id=42,
        user_uuid="u-1",
        username="tg_x",
        node_name="RU-CASC-1",
        ip="1.2.3.4",
        destination="5.6.7.8:51413",
        network="tcp",
        reported_at=NOW,
    )


async def test_save_reports_on_conflict_do_nothing() -> None:
    session = _session()
    await PostgresTorrentReportGateway(session).save_reports([_report(1), _report(2)])
    assert "ON CONFLICT (report_id) DO NOTHING" in str(_compiled(session))


async def test_save_reports_empty_no_query() -> None:
    session = _session()
    await PostgresTorrentReportGateway(session).save_reports([])
    session.execute.assert_not_awaited()


async def test_known_ids_single_array_param() -> None:
    session = _session()
    await PostgresTorrentReportView(session).known_ids(list(range(40_000)))
    assert len(_compiled(session).params) == 1


async def test_known_ids_empty_no_query() -> None:
    session = _session()
    assert await PostgresTorrentReportView(session).known_ids([]) == set()
    session.execute.assert_not_awaited()


async def test_users_since_counts_distinct_users() -> None:
    session = _session()
    session.execute.return_value.scalar_one = MagicMock(return_value=3)
    assert await PostgresTorrentReportView(session).users_since(NOW) == 3
    sql = str(_compiled(session))
    assert "count(distinct(torrent_blocker_reports.user_uuid))" in sql


async def test_latest_per_user_since_distinct_on_newest_first() -> None:
    session = _session()
    assert await PostgresTorrentReportView(session).latest_per_user_since(NOW, 10) == []
    sql = str(_compiled(session))
    assert "DISTINCT ON (torrent_blocker_reports.user_uuid)" in sql
    assert "ORDER BY anon_1.reported_at DESC" in sql
    assert "LIMIT" in sql
