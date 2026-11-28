from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.db.base import Base


class TorrentBlockerReportModel(Base):
    __tablename__ = "torrent_blocker_reports"
    __table_args__ = (
        Index("ix_torrent_blocker_reports_user_reported", "user_uuid", "reported_at"),
    )

    report_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_uuid: Mapped[str] = mapped_column(String(64))
    remnawave_user_id: Mapped[int] = mapped_column(BigInteger)
    username: Mapped[str] = mapped_column(String(255))
    node_name: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str] = mapped_column(String(64))
    destination: Mapped[str] = mapped_column(String(255))
    network: Mapped[str] = mapped_column(String(16))
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TorrentBlockerAlertModel(Base):
    __tablename__ = "torrent_blocker_alerts"

    user_uuid: Mapped[str] = mapped_column(String(64), primary_key=True)
    notified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
