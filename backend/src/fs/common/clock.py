"""업무 기준일(KST). 게스트 복사·세대 초기화의 T로 쓴다.

FS_TODAY(YYYY-MM-DD)를 주면 그 날짜를 쓴다. 테스트·브라우저 스모크가 템플릿 기준일과 맞추려고 쓴다.
운영 .env에는 넣지 않는다(넣으면 모든 새 공간이 그 날짜 기준 데이터가 된다).
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def real_today() -> date:
    """실제 KST 날짜. 만료처럼 사람의 시간에 묶인 값은 이것을 쓴다(FS_TODAY 영향 없음)."""
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


def business_today() -> date:
    """데이터 기준일 T. FS_TODAY가 있으면 그 날짜, 없으면 실제 KST 날짜."""
    override = os.environ.get("FS_TODAY")
    if override:
        return date.fromisoformat(override)
    return real_today()


def guest_expires_at() -> datetime:
    """게스트 만료 = 실제 생성일 다음 날 00:00 KST. 데이터 기준일을 고정해도 만료는 실제 시간을 따른다."""
    return datetime.combine(
        real_today() + timedelta(days=1), time(0), ZoneInfo("Asia/Seoul")
    )


def month_range(month: str) -> tuple[datetime, datetime]:
    """그 달의 [시작, 끝) 경계. 월 경계는 한국 시각으로 자른다(사업장 기본 시간대)."""
    start = date.fromisoformat(f"{month}-01")
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    kst = ZoneInfo("Asia/Seoul")
    return (
        datetime.combine(start, time(0), kst),
        datetime.combine(end, time(0), kst),
    )


def previous_month(month: str) -> tuple[str, datetime, datetime, bool]:
    """바로 앞 달의 (월, 시작, 끝, 같은 기간인지). 1월의 앞 달은 지난해 12월이다.

    진행 중인 달을 전월 **전체**와 비교하면 늘 크게 모자라 보인다(22일까지 쌓인 값을
    30일치와 견주는 꼴). 그래서 이달을 볼 때는 전월도 **같은 날까지만** 센다.
    네 번째 값이 그 '같은 기간'인지 여부다 — 화면이 "전월"과 "전월 같은 기간"을 가른다.
    """
    year, mon = (int(part) for part in month.split("-"))
    year, mon = (year - 1, 12) if mon == 1 else (year, mon - 1)
    name = f"{year:04d}-{mon:02d}"
    start, end = month_range(name)
    today = business_today()
    if month != f"{today.year:04d}-{today.month:02d}":
        return name, start, end, False
    # 이달에 흐른 일수만큼만 전월에서 센다. 전월이 더 짧으면 전월 끝까지다.
    return name, start, min(start + timedelta(days=today.day - 1), end), True
