from datetime import time


DAY_SECONDS = 24 * 60 * 60


def seconds_since_midnight(value: time) -> int:
    return value.hour * 3600 + value.minute * 60 + value.second


def schedule_start(requested: time, earliest: int, duration_minutes: int) -> tuple[time, int]:
    """Keep the requested time when it fits, otherwise start at the next full minute."""
    start = max(seconds_since_midnight(requested), ((earliest + 59) // 60) * 60)
    end = start + duration_minutes * 60
    if end > DAY_SECONDS:
        raise ValueError("The visits and estimated travel do not fit within one day.")
    return time(start // 3600, (start % 3600) // 60, start % 60), end
