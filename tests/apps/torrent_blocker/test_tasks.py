from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from src.apps.torrent_blocker.controllers.scheduler import tasks
from src.apps.torrent_blocker.domain.models import ReportCounts, TorrentReport

_MOD = "src.apps.torrent_blocker.controllers.scheduler.tasks"


def _record(report_id: int, user_id: int = 42) -> dict[str, Any]:
    return {
        "id": float(report_id),
        "userId": float(user_id),
        "user": {"username": f"tg_{user_id}"},
        "node": {"name": "RU-CASC-1"},
        "report": {
            "actionReport": {"ip": "1.2.3.4"},
            "xrayReport": {"network": "tcp", "destination": "5.6.7.8:51413"},
        },
        "createdAt": f"2026-11-28T15:{report_id:02d}:00.000Z",
    }


def _panel(
    pages: list[list[dict[str, Any]]],
    users: dict[int, dict[str, Any] | None],
    calls: list[str],
) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path == "/api/node-plugins/torrent-blocker":
            index = int(request.url.params["start"]) // int(request.url.params["size"])
            records = pages[index] if index < len(pages) else []
            return httpx.Response(200, json={"response": {"records": records, "total": 0}})
        user_id = int(request.url.path.rsplit("/", 1)[1])
        user = users.get(user_id)
        if user is None:
            return httpx.Response(404, json={"message": "not found"})
        return httpx.Response(200, json={"response": user})

    return httpx.AsyncClient(base_url="http://panel/api", transport=httpx.MockTransport(handler))


class _Store:
    def __init__(
        self, known: set[int] | None = None, notified: dict[str, datetime] | None = None
    ) -> None:
        self.known = set(known or set())
        self.notified = dict(notified or {})
        self.saved: list[list[TorrentReport]] = []

    def view(self, session: object) -> MagicMock:
        view = MagicMock()

        async def known_ids(ids: list[int]) -> set[int]:
            return {i for i in ids if i in self.known}

        view.known_ids = known_ids
        view.last_notified = AsyncMock(side_effect=lambda uuid: self.notified.get(uuid))
        view.counts = AsyncMock(
            return_value=ReportCounts(last_24h=2, total=5, first_at=datetime.now(UTC))
        )
        return view

    def gateway(self, session: object) -> MagicMock:
        gateway = MagicMock()

        async def save_reports(reports: list[TorrentReport]) -> None:
            self.saved.append(reports)
            self.known |= {r.report_id for r in reports}

        async def mark_notified(user_uuid: str, at: datetime) -> None:
            self.notified[user_uuid] = at

        gateway.save_reports = save_reports
        gateway.mark_notified = mark_notified
        return gateway


class _Ctx:
    def __init__(self, value: object) -> None:
        self._value = value

    async def __aenter__(self) -> object:
        return self._value

    async def __aexit__(self, *exc: object) -> None:
        return None


def _session_factory() -> Callable[[], _Ctx]:
    def factory() -> _Ctx:
        session = MagicMock()
        session.begin = MagicMock(return_value=_Ctx(session))
        return _Ctx(session)

    return factory


def _config(page_size: int = 100) -> MagicMock:
    config = MagicMock()
    config.admin_ids = [1, 2]
    config.torrent_alerts_page_size = page_size
    config.torrent_alert_cooldown_hours = 6.0
    return config


async def _run(
    store: _Store,
    pages: list[list[dict[str, Any]]],
    users: dict[int, dict[str, Any] | None] | None = None,
    traffic: tuple[int, float] | None = None,
) -> tuple[MagicMock, int]:
    bot = MagicMock()
    bot.send_message = AsyncMock()
    calls: list[str] = []
    client = _panel(pages, users if users is not None else {42: {"telegramId": 555}}, calls)
    with (
        patch(f"{_MOD}.PostgresTorrentReportView", side_effect=store.view),
        patch(f"{_MOD}.PostgresTorrentReportGateway", side_effect=store.gateway),
        patch(f"{_MOD}.get_traffic_summary", AsyncMock(return_value=traffic)),
    ):
        sent = await tasks.run_torrent_check(_config(), _session_factory(), client, bot)
    return bot, sent


async def test_new_report_sends_card_with_button() -> None:
    bot, sent = await _run(_Store(), [[_record(1)]], traffic=(5 * 1024**3, 1024**3))
    assert sent == 1
    assert bot.send_message.await_count == 2  # both admins
    kwargs = bot.send_message.await_args.kwargs
    button = kwargs["reply_markup"].inline_keyboard[0][0]
    assert button.text == "🚫 Заблокировать"
    assert button.callback_data == "torrent_block:42:555"
    text = bot.send_message.await_args.args[1]
    assert "Трафик: сегодня 5.0 GB" in text


async def test_known_report_sends_nothing() -> None:
    store = _Store(known={1})
    bot, sent = await _run(store, [[_record(1)]])
    assert sent == 0
    bot.send_message.assert_not_awaited()
    assert store.saved == [[]]


async def test_cooldown_suppresses_second_card() -> None:
    store = _Store(notified={"42": datetime.now(UTC) - timedelta(hours=1)})
    bot, sent = await _run(store, [[_record(1)]])
    assert sent == 0
    bot.send_message.assert_not_awaited()
    assert [r.report_id for r in store.saved[0]] == [1]


async def test_user_without_telegram_gets_card_without_button() -> None:
    bot, sent = await _run(_Store(), [[_record(1)]], users={})
    assert sent == 1
    assert bot.send_message.await_args.kwargs["reply_markup"] is None
    assert "Telegram:" not in bot.send_message.await_args.args[1]


async def test_two_reports_same_user_one_card() -> None:
    store = _Store()
    bot, sent = await _run(store, [[_record(2), _record(1)]])
    assert sent == 1
    assert bot.send_message.await_count == 2
    assert "42" in store.notified


async def test_admin_send_failure_does_not_stop_others() -> None:
    store = _Store()
    bot = MagicMock()
    bot.send_message = AsyncMock(side_effect=[RuntimeError("blocked"), None])
    client = _panel([[_record(1)]], {42: {"telegramId": 555}}, [])
    with (
        patch(f"{_MOD}.PostgresTorrentReportView", side_effect=store.view),
        patch(f"{_MOD}.PostgresTorrentReportGateway", side_effect=store.gateway),
        patch(f"{_MOD}.get_traffic_summary", AsyncMock(return_value=None)),
    ):
        assert await tasks.run_torrent_check(_config(), _session_factory(), client, bot) == 1
    assert bot.send_message.await_count == 2


async def test_fetch_stops_on_known_page() -> None:
    calls: list[str] = []
    client = _panel([[_record(5), _record(4)], [_record(3)]], {}, calls)

    async def known(ids: list[int]) -> set[int]:
        return {3} & set(ids)

    reports = await tasks.fetch_reports(client, 2, known)
    assert [r.report_id for r in reports] == [5, 4]
    assert len(calls) == 2


async def test_fetch_stops_at_max_pages() -> None:
    calls: list[str] = []
    pages = [[_record(i * 2 % 60), _record((i * 2 + 1) % 60)] for i in range(30)]
    client = _panel(pages, {}, calls)

    async def known(ids: list[int]) -> set[int]:
        return set()

    await tasks.fetch_reports(client, 2, known)
    assert len(calls) == 20


async def test_scheduled_check_survives_iteration_error() -> None:
    with patch(f"{_MOD}.run_torrent_check", AsyncMock(side_effect=RuntimeError("boom"))):
        assert (
            await tasks.run_scheduled_check(MagicMock(), MagicMock(), MagicMock(), MagicMock()) == 0
        )


async def test_fetch_asks_panel_for_newest_first() -> None:
    calls: list[str] = []
    client = _panel([[_record(1)]], {}, calls)

    async def known(ids: list[int]) -> set[int]:
        return set()

    await tasks.fetch_reports(client, 100, known)
    params = httpx.URL(calls[0]).params
    assert params["sorting"] == '[{"id":"id","desc":true}]'


async def test_one_user_failure_does_not_lose_other_cards() -> None:
    store = _Store()
    bot = MagicMock()
    bot.send_message = AsyncMock()
    client = _panel(
        [[_record(2, user_id=7), _record(1, user_id=42)]], {42: {"telegramId": 555}}, []
    )

    async def traffic(session: object, user_uuid: str, today: object) -> None:
        if user_uuid == "7":
            raise RuntimeError("db down")

    with (
        patch(f"{_MOD}.PostgresTorrentReportView", side_effect=store.view),
        patch(f"{_MOD}.PostgresTorrentReportGateway", side_effect=store.gateway),
        patch(f"{_MOD}.get_traffic_summary", side_effect=traffic),
    ):
        assert await tasks.run_torrent_check(_config(), _session_factory(), client, bot) == 1
    assert "42" in store.notified
    assert "7" not in store.notified


async def test_non_numeric_telegram_id_means_no_button() -> None:
    bot, sent = await _run(_Store(), [[_record(1)]], users={42: {"telegramId": "abc"}})
    assert sent == 1
    assert bot.send_message.await_args.kwargs["reply_markup"] is None


async def test_no_cooldown_when_no_admin_got_the_card() -> None:
    store = _Store()
    bot = MagicMock()
    bot.send_message = AsyncMock(side_effect=RuntimeError("telegram down"))
    client = _panel([[_record(1)]], {42: {"telegramId": 555}}, [])
    with (
        patch(f"{_MOD}.PostgresTorrentReportView", side_effect=store.view),
        patch(f"{_MOD}.PostgresTorrentReportGateway", side_effect=store.gateway),
        patch(f"{_MOD}.get_traffic_summary", AsyncMock(return_value=None)),
    ):
        assert await tasks.run_torrent_check(_config(), _session_factory(), client, bot) == 0
    assert "42" not in store.notified
