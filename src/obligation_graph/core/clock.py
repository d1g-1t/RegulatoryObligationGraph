from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo


class Clock:
    def __init__(self, timezone: str) -> None:
        self.zone = ZoneInfo(timezone)

    def now(self) -> datetime:
        return datetime.now(UTC)

    def today(self) -> date:
        return datetime.now(self.zone).date()


class FrozenClock(Clock):
    def __init__(self, timezone: str, today: date) -> None:
        super().__init__(timezone)
        self.fixed = today

    def now(self) -> datetime:
        return datetime(self.fixed.year, self.fixed.month, self.fixed.day, 9, tzinfo=self.zone).astimezone(UTC)

    def today(self) -> date:
        return self.fixed
