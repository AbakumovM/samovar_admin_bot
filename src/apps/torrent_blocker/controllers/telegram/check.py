import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.apps.torrent_blocker.adapters.gateway import PostgresTorrentReportGateway
from src.apps.torrent_blocker.adapters.view import PostgresTorrentReportView
from src.apps.torrent_blocker.domain.logic import parse_report, select_new
from src.apps.torrent_blocker.domain.models import TorrentAlert, TorrentReport, TrafficSummary
from src.apps.users.public import get_traffic_summary
from src.config import Config

logger = logging.getLogger(__name__)

_REPORTS_PATH = "/node-plugins/torrent-blocker"
_MAX_PAGES = 20  # cap a backlog scan
# Explicit newest-first: stopping at the first all-known page is only right in this order.
_SORT_NEWEST_FIRST = '[{"id":"id","desc":true}]'
CHECK_WINDOW = timedelta(hours=24)
MAX_CARDS = 10


@dataclass(frozen=True)
class TorrentCheckResult:
    users: int  # caught within the window, may exceed len(alerts)
    alerts: list[TorrentAlert]


async def fetch_reports(
    raw_client: httpx.AsyncClient,
    page_size: int,
    known: Callable[[list[int]], Awaitable[set[int]]],
) -> list[TorrentReport]:
    """New reports, page by page, until a page brings nothing new or pages run out."""
    reports: list[TorrentReport] = []
    for page in range(_MAX_PAGES):
        response = await raw_client.get(
            _REPORTS_PATH,
            params={"start": page * page_size, "size": page_size, "sorting": _SORT_NEWEST_FIRST},
        )
        response.raise_for_status()
        records = response.json()["response"]["records"]
        if not records:
            break
        parsed = [parse_report(r) for r in records]
        fresh = select_new(parsed, await known([r.report_id for r in parsed]))
        reports.extend(fresh)
        if not fresh or len(records) < page_size:
            break
    return reports


async def resolve_telegram_id(raw_client: httpx.AsyncClient, remnawave_id: int) -> int | None:
    try:
        response = await raw_client.get(f"/users/{remnawave_id}")
        response.raise_for_status()
        telegram_id = response.json()["response"].get("telegramId")
        return int(telegram_id) if telegram_id is not None else None
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        logger.warning("Torrent: telegramId lookup failed for user %d: %s", remnawave_id, e)
        return None


def make_block_keyboard(alert: TorrentAlert) -> InlineKeyboardMarkup | None:
    if alert.telegram_id is None:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚫 Заблокировать",
                    callback_data=(
                        f"torrent_block:{alert.report.remnawave_user_id}:{alert.telegram_id}"
                    ),
                )
            ]
        ]
    )


async def _build_alert(
    session_factory: async_sessionmaker,  # type: ignore[type-arg]
    raw_client: httpx.AsyncClient,
    report: TorrentReport,
    now: datetime,
) -> TorrentAlert:
    async with session_factory() as session:
        counts = await PostgresTorrentReportView(session).counts(report.user_uuid, now)
        summary = await get_traffic_summary(session, report.user_uuid, now.date())
    return TorrentAlert(
        report=report,
        counts=counts,
        telegram_id=await resolve_telegram_id(raw_client, report.remnawave_user_id),
        traffic=TrafficSummary(*summary) if summary is not None else None,
    )


async def run_torrent_check(
    config: Config,
    session_factory: async_sessionmaker,  # type: ignore[type-arg]
    raw_client: httpx.AsyncClient,
) -> TorrentCheckResult:
    """Store new panel reports, then one card per user caught within the window, newest first.

    Panel calls stay outside open transactions (TX-02).
    """
    now = datetime.now(UTC)

    async def known(ids: list[int]) -> set[int]:
        async with session_factory() as session:
            return await PostgresTorrentReportView(session).known_ids(ids)

    new = await fetch_reports(raw_client, config.torrent_alerts_page_size, known)
    async with session_factory() as session:
        async with session.begin():
            await PostgresTorrentReportGateway(session).save_reports(new)

    since = now - CHECK_WINDOW
    async with session_factory() as session:
        view = PostgresTorrentReportView(session)
        users = await view.users_since(since)
        latest = await view.latest_per_user_since(since, MAX_CARDS)

    alerts: list[TorrentAlert] = []
    for report in latest:
        # One user's lookup failure must not cost the other users' cards.
        try:
            alerts.append(await _build_alert(session_factory, raw_client, report, now))
        except Exception:
            logger.exception("Torrent: card for user %s failed", report.user_uuid)
    logger.info("Torrent check: %d new reports, %d users in 24h", len(new), users)
    return TorrentCheckResult(users=users, alerts=alerts)
