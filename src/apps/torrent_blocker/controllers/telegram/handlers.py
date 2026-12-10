import html
import logging

import httpx
from aiogram import Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dishka.integrations.aiogram import FromDishka, inject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.apps.torrent_blocker.controllers.telegram.check import (
    MAX_CARDS,
    make_block_keyboard,
    run_torrent_check,
)
from src.apps.torrent_blocker.domain.formatting import format_alert
from src.config import Config
from src.infrastructure.remnawave.connections import drop_user_connections
from src.infrastructure.samovarbot.client import SamovarbotClient, block_user

logger = logging.getLogger(__name__)

router = Router()


@router.message(Command("torrents"))
@inject
async def cmd_torrents(
    message: Message,
    config: FromDishka[Config],
    session_factory: FromDishka[async_sessionmaker[AsyncSession]],
    raw_client: FromDishka[httpx.AsyncClient],
) -> None:
    status = await message.answer("⏳ Проверяю…")
    try:
        result = await run_torrent_check(config, session_factory, raw_client)
    except Exception as e:
        logger.error("Manual torrent check failed: %r", e)
        await status.edit_text(f"❌ Ошибка проверки: {html.escape(str(e))}")
        return
    if result.users == 0:
        await status.edit_text("✅ За последние 24 ч торрентов не было.")
        return
    header = f"🧲 За 24 ч торренты качали: {result.users}"
    if result.users > MAX_CARDS:
        header += f"\nПоказаны {MAX_CARDS} самых свежих."
    await status.edit_text(header)
    for alert in result.alerts:
        await message.answer(format_alert(alert), reply_markup=make_block_keyboard(alert))


@router.callback_query(lambda c: c.data == "torrent_noop")
async def callback_torrent_noop(callback: CallbackQuery) -> None:
    await callback.answer("Уже заблокирован ✅")


@router.callback_query(lambda c: c.data is not None and c.data.startswith("torrent_block:"))
@inject
async def callback_torrent_block(
    callback: CallbackQuery,
    raw_client: FromDishka[httpx.AsyncClient],
    samovarbot_client: FromDishka[SamovarbotClient],
) -> None:
    _, remnawave_id, telegram_id = (callback.data or "").split(":")
    reason = f"torrent: manual block (remnawave_id={remnawave_id})"

    blocked = await block_user(samovarbot_client, int(telegram_id), reason)
    if not blocked:
        await callback.answer("⚠️ Не удалось заблокировать", show_alert=True)
        return
    await drop_user_connections(raw_client, int(remnawave_id))

    if isinstance(callback.message, Message) and callback.message.reply_markup is not None:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [InlineKeyboardButton(text="✅ Заблокирован", callback_data="torrent_noop")]
                    ]
                )
            )
        except Exception as e:
            logger.warning("Torrent: failed to update keyboard after block: %s", e)

    await callback.answer("🚫 Пользователь заблокирован")
