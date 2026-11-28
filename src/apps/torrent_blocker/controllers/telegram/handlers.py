import logging

import httpx
from aiogram import Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dishka.integrations.aiogram import FromDishka, inject

from src.infrastructure.remnawave.connections import drop_user_connections
from src.infrastructure.samovarbot.client import SamovarbotClient, block_user

logger = logging.getLogger(__name__)

router = Router()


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
