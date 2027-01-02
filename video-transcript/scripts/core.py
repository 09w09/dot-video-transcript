"""Shared transcript values. Times are integer milliseconds or absent."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation


class Failure(Exception):
    """An error that can be reported to the caller without a traceback."""


def milliseconds(seconds):
    try:
        value = Decimal(str(seconds))
        if not value.is_finite() or not 0 <= value < 100_000_000:
            raise ValueError("时间超出范围")
        return int((value * 1000).to_integral_value(rounding=ROUND_HALF_UP))
    except InvalidOperation as exc:
        raise ValueError("无效时间") from exc


def timestamp(ms):
    if type(ms) is not int or ms < 0:
        raise ValueError("需要非负整数毫秒")
    seconds, fraction = divmod(ms, 1000)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{fraction:03d}"


@dataclass(frozen=True)
class Cue:
    id: int
    start: int | None
    end: int | None
    text: str

    def __post_init__(self):
        for value in (self.start, self.end):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("需要非负整数毫秒")
        if self.end is not None and (self.start is None or self.end < self.start):
            raise ValueError("时间区间无效")

    @property
    def timed(self):
        return self.start is not None and self.end is not None

    @property
    def label(self):
        if self.start is None:
            return f"第 {self.id} 段"
        if self.end is None:
            return timestamp(self.start)
        return f"{timestamp(self.start)} --> {timestamp(self.end)}"
