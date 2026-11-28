import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import httpx
from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.apps.torrent_blocker.adapters.gateway import PostgresTorrentReportGateway
from src.apps.torrent_blocker.adapters.view import PostgresTorrentReportView
from src.apps.torrent_blocker.domain.formatting import format_alert
from src.apps.torrent_blocker.domain.logic import (
    latest_per_user,
    parse_report,
    select_new,
    should_alert,
)
from src.apps.torrent_blocker.domain.models import TorrentAlert, TorrentReport, TrafficSummary
from src.apps.users.public import get_traffic_summary
from src.config import Config

logger = logging.getLogger(__name__)

_REPORTS_PATH = "/node-plugins/torrent-blocker"
_MAX_PAGES = 20  # cap a backlog scan
# Explicit newest-first: stopping at the first all-known page is only right in this order.
_SORT_NEWEST_FIRST = '[{"id":"id","desc":true}]'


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


def make_block_keyboard(remnawave_id: int, telegram_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚫 Заблокировать",
                    callback_data=f"torrent_block:{remnawave_id}:{telegram_id}",
                )
            ]
        ]
    )


async def _send_to_admins(
    bot: Bot, admin_ids: list[int], text: str, keyboard: InlineKeyboardMarkup | None
) -> int:
    delivered = 0
    for admin_id in admin_ids:
        try:
            await bot.send_message(admin_id, text, reply_markup=keyboard)
            delivered += 1
        except Exception as e:
            logger.error("Failed to send torrent alert to admin %s: %s", admin_id, e)
    return delivered


async def _alert_user(
    config: Config,
    session_factory: async_sessionmaker,  # type: ignore[type-arg]
    raw_client: httpx.AsyncClient,
    bot: Bot,
    user_uuid: str,
    report: TorrentReport,
    now: datetime,
) -> bool:
    """Send one user's card unless in cooldown. True if at least one admin got it."""
    async with session_factory() as session:
        view = PostgresTorrentReportView(session)
        cooldown = timedelta(hours=config.torrent_alert_cooldown_hours)
        if not should_alert(await view.last_notified(user_uuid), now, cooldown):
            return False
        counts = await view.counts(user_uuid, now)
        summary = await get_traffic_summary(session, user_uuid, now.date())

    telegram_id = await resolve_telegram_id(raw_client, report.remnawave_user_id)
    alert = TorrentAlert(
        report=report,
        counts=counts,
        telegram_id=telegram_id,
        traffic=TrafficSummary(*summary) if summary is not None else None,
    )
    keyboard = (
        make_block_keyboard(report.remnawave_user_id, telegram_id)
        if telegram_id is not None
        else None
    )
    if not await _send_to_admins(bot, config.admin_ids, format_alert(alert), keyboard):
        return False  # no cooldown: retry on this user's next report

    async with session_factory() as session:
        async with session.begin():
            await PostgresTorrentReportGateway(session).mark_notified(user_uuid, now)
    return True


async def run_torrent_check(
    config: Config,
    session_factory: async_sessionmaker,  # type: ignore[type-arg]
    raw_client: httpx.AsyncClient,
    bot: Bot,
) -> int:
    """One pass: store new panel reports, send one card per user outside the cooldown.

    Panel and Telegram calls stay outside open transactions (TX-02).
    """
    now = datetime.now(UTC)

    async def known(ids: list[int]) -> set[int]:
        async with session_factory() as session:
            return await PostgresTorrentReportView(session).known_ids(ids)

    new = await fetch_reports(raw_client, config.torrent_alerts_page_size, known)
    async with session_factory() as session:
        async with session.begin():
            await PostgresTorrentReportGateway(session).save_reports(new)

    sent = 0
    for user_uuid, report in latest_per_user(new).items():
        # Reports are already stored: a crash here must not cost the other users' cards.
        try:
            if await _alert_user(config, session_factory, raw_client, bot, user_uuid, report, now):
                sent += 1
        except Exception:
            logger.exception("Torrent: alert for user %s failed", user_uuid)
    if new:
        logger.info("Torrent check: %d new reports, %d cards sent", len(new), sent)
    return sent


async def run_scheduled_check(
    config: Config,
    session_factory: async_sessionmaker,  # type: ignore[type-arg]
    raw_client: httpx.AsyncClient,
    bot: Bot,
) -> int:
    try:
        return await run_torrent_check(config, session_factory, raw_client, bot)
    except Exception:
        logger.exception("Torrent check failed")
        return 0


async def torrent_alerts_task(
    config: Config,
    session_factory: async_sessionmaker,  # type: ignore[type-arg]
    raw_client: httpx.AsyncClient,
    bot: Bot,
) -> None:
    if not config.torrent_alerts_enabled:
        logger.info("Torrent alerts disabled (TORRENT_ALERTS_ENABLED=false)")
        return
    logger.info("Torrent alerts starting, interval=%ds", config.torrent_alerts_interval_seconds)
    await asyncio.sleep(25)  # Let bot start before the first pass
    while True:
        await run_scheduled_check(config, session_factory, raw_client, bot)
        await asyncio.sleep(config.torrent_alerts_interval_seconds)
