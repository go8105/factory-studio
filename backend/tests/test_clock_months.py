"""fs.common.clock 의 월 경계·전월 계산. 대시보드 전월 비교가 여기에 기댄다."""

from datetime import date

import pytest
from fs.common.clock import month_range, previous_month


def test_month_range_is_kst_and_half_open():
    start, end = month_range("2026-03")
    assert (start.date(), end.date()) == (date(2026, 3, 1), date(2026, 4, 1))
    assert start.utcoffset().total_seconds() == 9 * 3600


def test_december_rolls_into_next_year():
    _, end = month_range("2026-12")
    assert end.date() == date(2027, 1, 1)


@pytest.mark.parametrize(
    ("month", "expected"), [("2026-03", "2026-02"), ("2026-01", "2025-12")]
)
def test_previous_month_name(monkeypatch, month, expected):
    # 진행 중인 달이 아니면 전월 전체를 센다.
    monkeypatch.setenv("FS_TODAY", "2026-06-15")
    name, start, end, same_period = previous_month(month)
    assert name == expected
    assert same_period is False
    assert (end - start).days in (28, 29, 30, 31)


def test_running_month_counts_the_same_days(monkeypatch):
    """이달을 볼 때는 전월도 같은 날까지만 센다 — 22일치를 30일치와 견주지 않는다."""
    monkeypatch.setenv("FS_TODAY", "2026-06-22")
    name, start, end, same_period = previous_month("2026-06")
    assert (name, same_period) == ("2026-05", True)
    assert (start.date(), end.date()) == (date(2026, 5, 1), date(2026, 5, 22))


def test_same_period_never_runs_past_a_shorter_month(monkeypatch):
    """2월은 28일뿐이다. 3월 31일에 봐도 2월 끝을 넘지 않는다."""
    monkeypatch.setenv("FS_TODAY", "2026-03-31")
    _, start, end, _ = previous_month("2026-03")
    assert (start.date(), end.date()) == (date(2026, 2, 1), date(2026, 3, 1))
