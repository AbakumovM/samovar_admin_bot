"""What neighbouring domains may read from `users`."""

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from src.apps.users.adapters.view import PostgresUserTrafficView


async def get_traffic_summary(
    session: AsyncSession, user_uuid: str, today: date
) -> tuple[int, float] | None:
    """(bytes today, average daily bytes over 7 days) or None if nothing counted today.

    `today` is the UTC date — the same day boundary as `user_traffic_daily`.
    """
    view = PostgresUserTrafficView(session)
    totals = await view.get_traffic_on([user_uuid], today)
    if user_uuid not in totals:
        return None
    return totals[user_uuid], await view.get_avg_daily_7d(user_uuid)
