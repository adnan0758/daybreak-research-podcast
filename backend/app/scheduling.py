from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo


def next_daily_run(daily_time: str, timezone: str, after: datetime) -> datetime:
    """Next local daily occurrence; skip the second fall-back fold, shift gaps forward.

    A nonexistent spring-forward wall time is moved to the first valid local
    minute on that date (02:30 becomes 03:00). A fall-back time runs once.
    """
    zone = ZoneInfo(timezone)
    hour, minute = map(int, daily_time.split(":"))
    after = after.astimezone(UTC)
    first_date = after.astimezone(zone).date()
    for offset in range(3):
        date = first_date + timedelta(days=offset)
        wall = datetime.combine(date, time(hour, minute))
        for shift in range(181):
            candidate_wall = wall + timedelta(minutes=shift)
            candidate = candidate_wall.replace(tzinfo=zone, fold=0)
            candidate_utc = candidate.astimezone(UTC)
            if candidate_utc.astimezone(zone).replace(tzinfo=None) == candidate_wall:
                if candidate_utc > after:
                    return candidate_utc
                break
    raise ValueError("Could not calculate the next daily schedule")
