from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.types import InlineKeyboardMarkup, Message

from src.apps.torrent_blocker.controllers.telegram.check import TorrentCheckResult
from src.apps.torrent_blocker.controllers.telegram.handlers import (
    callback_torrent_block,
    callback_torrent_noop,
    cmd_torrents,
)
from src.apps.torrent_blocker.domain.models import ReportCounts, TorrentAlert, TorrentReport

_MOD = "src.apps.torrent_blocker.controllers.telegram.handlers"
# dishka's @inject strips FromDishka-annotated params — call the original function.
_callback_torrent_block = callback_torrent_block.__dishka_orig_func__  # type: ignore[attr-defined]
_cmd_torrents = cmd_torrents.__dishka_orig_func__  # type: ignore[attr-defined]
NOW = datetime(2026, 11, 28, 15, 40, tzinfo=UTC)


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


async def _run_cmd(result: object) -> MagicMock:
    message = MagicMock()
    status = MagicMock()
    status.edit_text = AsyncMock()
    message.answer = AsyncMock(return_value=status)
    with patch(f"{_MOD}.run_torrent_check", AsyncMock(side_effect=[result])):
        await _cmd_torrents(message, MagicMock(), MagicMock(), MagicMock())
    return message


def _alert(telegram_id: int | None) -> TorrentAlert:
    report = TorrentReport(
        report_id=1,
        remnawave_user_id=42,
        user_uuid="42",
        username="tg_x",
        node_name="RU-CASC-1",
        ip="1.2.3.4",
        destination="5.6.7.8:51413",
        network="tcp",
        reported_at=NOW,
    )
    counts = ReportCounts(last_24h=1, total=1, first_at=NOW)
    return TorrentAlert(report=report, counts=counts, telegram_id=telegram_id, traffic=None)


async def test_torrents_nothing_found() -> None:
    message = await _run_cmd(TorrentCheckResult(users=0, alerts=[]))
    status = message.answer.return_value
    status.edit_text.assert_awaited_once_with("✅ За последние 24 ч торрентов не было.")
    message.answer.assert_awaited_once_with("⏳ Проверяю…")


async def test_torrents_sends_header_and_cards() -> None:
    message = await _run_cmd(TorrentCheckResult(users=2, alerts=[_alert(555), _alert(None)]))
    message.answer.return_value.edit_text.assert_awaited_once_with("🧲 За 24 ч торренты качали: 2")
    cards = message.answer.await_args_list[1:]
    assert len(cards) == 2
    assert cards[0].kwargs["reply_markup"].inline_keyboard[0][0].callback_data == (
        "torrent_block:42:555"
    )
    assert cards[1].kwargs["reply_markup"] is None


async def test_torrents_header_mentions_cap() -> None:
    message = await _run_cmd(TorrentCheckResult(users=15, alerts=[]))
    message.answer.return_value.edit_text.assert_awaited_once_with(
        "🧲 За 24 ч торренты качали: 15\nПоказаны 10 самых свежих."
    )


async def test_torrents_error_is_shown() -> None:
    message = await _run_cmd(RuntimeError("panel <down>"))
    message.answer.return_value.edit_text.assert_awaited_once_with(
        "❌ Ошибка проверки: panel &lt;down&gt;"
    )
