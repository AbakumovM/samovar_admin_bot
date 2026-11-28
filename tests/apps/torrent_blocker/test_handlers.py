from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.types import InlineKeyboardMarkup, Message

from src.apps.torrent_blocker.controllers.telegram.handlers import (
    callback_torrent_block,
    callback_torrent_noop,
)

_MOD = "src.apps.torrent_blocker.controllers.telegram.handlers"
# dishka's @inject strips FromDishka-annotated params — call the original function.
_callback_torrent_block = callback_torrent_block.__dishka_orig_func__  # type: ignore[attr-defined]


def _make_callback(data: str) -> MagicMock:
    callback = MagicMock()
    callback.data = data
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    callback.message.reply_markup = MagicMock()
    callback.message.edit_reply_markup = AsyncMock()
    return callback


async def test_torrent_block_success() -> None:
    callback = _make_callback("torrent_block:42:555")
    raw_client = MagicMock()
    samovarbot_client = MagicMock()

    with (
        patch(f"{_MOD}.block_user", AsyncMock(return_value=True)) as block_mock,
        patch(f"{_MOD}.drop_user_connections", AsyncMock(return_value=True)) as drop_mock,
    ):
        await _callback_torrent_block(callback, raw_client, samovarbot_client)

    block_mock.assert_awaited_once_with(
        samovarbot_client, 555, "torrent: manual block (remnawave_id=42)"
    )
    drop_mock.assert_awaited_once_with(raw_client, 42)
    keyboard: InlineKeyboardMarkup = callback.message.edit_reply_markup.await_args.kwargs[
        "reply_markup"
    ]
    assert keyboard.inline_keyboard[0][0].text == "✅ Заблокирован"
    assert keyboard.inline_keyboard[0][0].callback_data == "torrent_noop"
    callback.answer.assert_awaited_once_with("🚫 Пользователь заблокирован")


async def test_torrent_block_failure() -> None:
    callback = _make_callback("torrent_block:42:555")

    with (
        patch(f"{_MOD}.block_user", AsyncMock(return_value=False)),
        patch(f"{_MOD}.drop_user_connections", AsyncMock()) as drop_mock,
    ):
        await _callback_torrent_block(callback, MagicMock(), MagicMock())

    drop_mock.assert_not_awaited()
    callback.message.edit_reply_markup.assert_not_awaited()
    callback.answer.assert_awaited_once_with("⚠️ Не удалось заблокировать", show_alert=True)


async def test_torrent_noop() -> None:
    callback = _make_callback("torrent_noop")

    await callback_torrent_noop(callback)

    callback.answer.assert_awaited_once_with("Уже заблокирован ✅")
