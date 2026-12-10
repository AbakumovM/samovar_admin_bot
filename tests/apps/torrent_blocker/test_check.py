from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from src.apps.torrent_blocker.controllers.telegram import check
from src.apps.torrent_blocker.domain.logic import parse_report
from src.apps.torrent_blocker.domain.models import ReportCounts, TorrentReport

_MOD = "src.apps.torrent_blocker.controllers.telegram.check"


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
    """Reports table stand-in: `recent` is what the 24h window query returns."""

    def __init__(self, known: set[int] | None = None, users: int | None = None) -> None:
        self.known = set(known or set())
        self.saved: list[list[TorrentReport]] = []
        self.users = users
        self.limits: list[int] = []

    def recent(self) -> list[TorrentReport]:
        latest: dict[str, TorrentReport] = {}
        for batch in self.saved:
            for r in batch:
                if r.user_uuid not in latest or r.reported_at > latest[r.user_uuid].reported_at:
                    latest[r.user_uuid] = r
        return sorted(latest.values(), key=lambda r: r.reported_at, reverse=True)

    def view(self, session: object) -> MagicMock:
        view = MagicMock()

        async def known_ids(ids: list[int]) -> set[int]:
            return {i for i in ids if i in self.known}

        async def users_since(since: datetime) -> int:
            return self.users if self.users is not None else len(self.recent())

        async def latest_per_user_since(since: datetime, limit: int) -> list[TorrentReport]:
            self.limits.append(limit)
            return self.recent()[:limit]

        view.known_ids = known_ids
        view.users_since = users_since
        view.latest_per_user_since = latest_per_user_since
        view.counts = AsyncMock(
            return_value=ReportCounts(last_24h=2, total=5, first_at=datetime.now(UTC))
        )
        return view

    def gateway(self, session: object) -> MagicMock:
        gateway = MagicMock()

        async def save_reports(reports: list[TorrentReport]) -> None:
            self.saved.append(reports)
            self.known |= {r.report_id for r in reports}

        gateway.save_reports = save_reports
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
    config.torrent_alerts_page_size = page_size
    return config


async def _run(
    store: _Store,
    pages: list[list[dict[str, Any]]],
    users: dict[int, dict[str, Any] | None] | None = None,
    traffic: Any = None,
) -> check.TorrentCheckResult:
    client = _panel(pages, users if users is not None else {42: {"telegramId": 555}}, [])
    summary = traffic if callable(traffic) else AsyncMock(return_value=traffic)
    with (
        patch(f"{_MOD}.PostgresTorrentReportView", side_effect=store.view),
        patch(f"{_MOD}.PostgresTorrentReportGateway", side_effect=store.gateway),
        patch(f"{_MOD}.get_traffic_summary", summary),
    ):
        return await check.run_torrent_check(_config(), _session_factory(), client)


async def test_new_report_gives_card_with_button() -> None:
    result = await _run(_Store(), [[_record(1)]], traffic=(5 * 1024**3, 1024**3))
    assert result.users == 1
    [alert] = result.alerts
    assert alert.telegram_id == 555
    assert alert.traffic is not None and alert.traffic.today_bytes == 5 * 1024**3
    keyboard = check.make_block_keyboard(alert)
    assert keyboard is not None
    button = keyboard.inline_keyboard[0][0]
    assert button.text == "🚫 Заблокировать"
    assert button.callback_data == "torrent_block:42:555"


async def test_new_reports_are_stored() -> None:
    store = _Store(known={1})
    await _run(store, [[_record(2), _record(1)]])
    assert [[r.report_id for r in batch] for batch in store.saved] == [[2]]


async def test_already_stored_reports_still_shown() -> None:
    # No cooldown: a user caught earlier shows up on every check within 24h.
    store = _Store(known={1})
    store.saved.append([parse_report(_record(1))])
    result = await _run(store, [[_record(1)]])
    assert [a.report.report_id for a in result.alerts] == [1]


async def test_nothing_caught_gives_empty_result() -> None:
    result = await _run(_Store(), [[]])
    assert result.users == 0
    assert result.alerts == []


async def test_cards_capped_but_users_counted() -> None:
    store = _Store(users=15)
    result = await _run(store, [[_record(1)]])
    assert result.users == 15
    assert store.limits == [check.MAX_CARDS]


async def test_two_reports_same_user_one_card() -> None:
    result = await _run(_Store(), [[_record(2), _record(1)]])
    assert [a.report.report_id for a in result.alerts] == [2]


async def test_user_without_telegram_gets_card_without_button() -> None:
    result = await _run(_Store(), [[_record(1)]], users={})
    [alert] = result.alerts
    assert alert.telegram_id is None
    assert check.make_block_keyboard(alert) is None


async def test_non_numeric_telegram_id_means_no_button() -> None:
    result = await _run(_Store(), [[_record(1)]], users={42: {"telegramId": "abc"}})
    assert check.make_block_keyboard(result.alerts[0]) is None


async def test_one_user_failure_does_not_lose_other_cards() -> None:
    async def traffic(session: object, user_uuid: str, today: object) -> None:
        if user_uuid == "7":
            raise RuntimeError("db down")

    result = await _run(
        _Store(), [[_record(2, user_id=7), _record(1, user_id=42)]], traffic=traffic
    )
    assert result.users == 2
    assert [a.report.user_uuid for a in result.alerts] == ["42"]


async def test_fetch_stops_on_known_page() -> None:
    calls: list[str] = []
    client = _panel([[_record(5), _record(4)], [_record(3)]], {}, calls)

    async def known(ids: list[int]) -> set[int]:
        return {3} & set(ids)

    reports = await check.fetch_reports(client, 2, known)
    assert [r.report_id for r in reports] == [5, 4]
    assert len(calls) == 2


async def test_fetch_stops_at_max_pages() -> None:
    calls: list[str] = []
    pages = [[_record(i * 2 % 60), _record((i * 2 + 1) % 60)] for i in range(30)]
    client = _panel(pages, {}, calls)

    async def known(ids: list[int]) -> set[int]:
        return set()

    await check.fetch_reports(client, 2, known)
    assert len(calls) == 20


async def test_fetch_asks_panel_for_newest_first() -> None:
    calls: list[str] = []
    client = _panel([[_record(1)]], {}, calls)

    async def known(ids: list[int]) -> set[int]:
        return set()

    await check.fetch_reports(client, 100, known)
    params = httpx.URL(calls[0]).params
    assert params["sorting"] == '[{"id":"id","desc":true}]'
