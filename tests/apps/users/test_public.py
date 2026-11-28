from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from src.apps.users.public import get_traffic_summary

TODAY = date(2026, 11, 28)


def _view(today: dict[str, int], avg: float) -> MagicMock:
    view = MagicMock()
    view.get_traffic_on = AsyncMock(return_value=today)
    view.get_avg_daily_7d = AsyncMock(return_value=avg)
    return view


async def test_summary_present() -> None:
    view = _view({"u-1": 5_000}, 1234.0)
    with patch("src.apps.users.public.PostgresUserTrafficView", return_value=view):
        assert await get_traffic_summary(MagicMock(), "u-1", TODAY) == (5000, 1234.0)
    view.get_traffic_on.assert_awaited_once_with(["u-1"], TODAY)


async def test_summary_absent() -> None:
    view = _view({}, 0.0)
    with patch("src.apps.users.public.PostgresUserTrafficView", return_value=view):
        assert await get_traffic_summary(MagicMock(), "u-1", TODAY) is None
