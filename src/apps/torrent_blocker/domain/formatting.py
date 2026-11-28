import html
from datetime import timedelta, timezone

from src.apps.torrent_blocker.domain.models import TorrentAlert

_MSK = timezone(timedelta(hours=3))
_GB = 1024**3


def _fmt_bytes(b: float) -> str:
    gb = b / _GB
    if gb >= 1:
        return f"{gb:.1f} GB"
    return f"{b / 1024**2:.1f} MB"


def _times(n: int) -> str:
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} раза"
    return f"{n} раз"


def format_alert(alert: TorrentAlert) -> str:
    report = alert.report
    ip = html.escape(report.ip)
    first_at = alert.counts.first_at.astimezone(_MSK).strftime("%d.%m %H:%M")
    lines = [f"🧲 Торрент: {html.escape(report.username)}"]
    if alert.telegram_id is not None:
        lines.append(f"Telegram: {alert.telegram_id}")
    lines += [
        f'Нода: {html.escape(report.node_name)} · IP <a href="https://ipinfo.io/{ip}">{ip}</a>',
        f"Куда: {html.escape(report.destination)} {html.escape(report.network)}",
        f"Поймали: {_times(alert.counts.last_24h)} за 24 ч, всего {alert.counts.total} "
        f"(первый раз {first_at} МСК)",
    ]
    if alert.traffic is not None:
        lines.append(
            f"Трафик: сегодня {_fmt_bytes(alert.traffic.today_bytes)} (с 03:00 МСК), "
            f"обычно ~{_fmt_bytes(alert.traffic.avg_daily_bytes)}/день"
        )
    return "\n".join(lines)
