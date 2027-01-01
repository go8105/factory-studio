"""수요 예측 셈 (DSN-26 F12·F15, Q2). DB를 모른다 — 숫자만 받아 숫자를 돌려준다.

세 방법을 **모두** 계산하고 최근 실적으로 되짚어(backtest) 오차가 가장 작은 것을 추천한다.
추천은 추천일 뿐이고, 사람이 방법도 값도 바꿀 수 있다(F13).

이력은 `[(YYYY-MM, 수량)]`을 **오름차순**으로 받는다. 빠진 달은 빠진 채로 둔다 — 0으로 채우면
"그 달에 하나도 안 팔렸다"가 되어 평균이 내려앉는다. 수집하지 않은 달과 안 팔린 달은 다르다.
"""

from __future__ import annotations

from decimal import Decimal
from itertools import pairwise

METHODS = ("MA", "SES", "SEASONAL")
WINDOW = 3  # 이동평균이 보는 달 수
ALPHA = Decimal("0.3")  # 지수평활 가중치
SEASON = 12  # 계절 지수에 필요한 최소 이력
BACKTEST = 6  # 오차를 재는 최근 달 수

Point = tuple[str, Decimal]


def _q(value: Decimal) -> Decimal:
    """수량 칸은 소수 셋째 자리까지다. 음수는 없다 — 예측이 음수면 '안 팔린다'는 뜻이다."""
    rounded = value.quantize(Decimal("0.001"))
    return max(rounded, Decimal(0))


def _mean(values: list[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / Decimal(len(values))


def predict(method: str, history: list[Point], target_month: str) -> Decimal | None:
    """`target_month`의 수요 예측. 이력이 모자라 셈이 서지 않으면 None.

    이동평균·지수평활은 **평평하다** — 어느 달을 묻든 같은 값이다. 계절 지수만 달을 본다.
    """
    if not history:
        return None
    values = [qty for _, qty in history]
    if method == "MA":
        return _q(_mean(values[-WINDOW:]))
    if method == "SES":
        level = values[0]
        for value in values[1:]:
            level = ALPHA * value + (1 - ALPHA) * level
        return _q(level)
    if method == "SEASONAL":
        # 수준은 **최근 1년**에서, 계절 무늬는 **이력 전체**에서 가져온다 — 그래야 해마다 커지는
        # 품목도 올해 크기로 예측된다(두 곳을 같은 12개월에서 뽑으면 그 달 평균과 같아진다).
        if len(history) < SEASON:
            return None
        level = _mean(values[-SEASON:])
        overall = _mean(values)
        same = [qty for month, qty in history if month[5:7] == target_month[5:7]]
        if overall == 0 or not same:
            return None
        return _q(level * (_mean(same) / overall))
    raise ValueError(method)


def backtest(
    method: str, history: list[Point], months: int = BACKTEST
) -> Decimal | None:
    """최근 `months`달을 **그 달 앞의 이력만으로** 맞혀 보고 MAPE(%)를 낸다.

    실적이 0인 달은 건너뛴다 — 0으로 나눌 수 없고, 비율 오차로 말할 수도 없다.
    맞대 볼 달이 하나도 없으면 None이다. **0%가 아니다** — 틀리지 않은 것과 재 보지 않은 것은 다르다.
    """
    errors: list[Decimal] = []
    for index in range(max(1, len(history) - months), len(history)):
        month, actual = history[index]
        if actual == 0:
            continue
        guess = predict(method, history[:index], month)
        if guess is None:
            continue
        errors.append(abs(guess - actual) / actual)
    if not errors:
        return None
    return (_mean(errors) * 100).quantize(Decimal("0.0001"))


def choose(history: list[Point]) -> tuple[str, Decimal | None]:
    """오차가 가장 작은 방법. 잴 수 없으면 이동평균으로 시작한다(가장 적은 이력으로 선다)."""
    scored = [(method, backtest(method, history)) for method in METHODS]
    measured = [(m, e) for m, e in scored if e is not None]
    if not measured:
        return "MA", None
    return min(measured, key=lambda pair: pair[1])


def months_after(base_month: str, count: int) -> list[str]:
    """기준 월 **다음 달부터** count개. 기준 월은 실적이 다 모인 마지막 달이라 예측하지 않는다."""
    year, month = int(base_month[:4]), int(base_month[5:7])
    out = []
    for _ in range(count):
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        out.append(f"{year:04d}-{month:02d}")
    return out


# ---- 재고 정책 셈 (DSN-26 F31, Q5) ----

MIN_POINTS = 2  # 표준편차를 말하려면 적어도 두 달이 있어야 한다
MONTH_DAYS = Decimal(30)  # 리드타임(일)을 월 단위 수요에 맞출 때 쓰는 한 달
# 서비스 수준 → 표준정규 z. DB가 0.80~0.995로 막으므로 그 바깥은 양끝으로 잘린다.
# 표에 없는 값은 이웃 둘 사이에서 곧게 잇는다.
Z_TABLE: tuple[tuple[Decimal, Decimal], ...] = (
    (Decimal("0.800"), Decimal("0.842")),
    (Decimal("0.850"), Decimal("1.036")),
    (Decimal("0.900"), Decimal("1.282")),
    (Decimal("0.950"), Decimal("1.645")),
    (Decimal("0.975"), Decimal("1.960")),
    (Decimal("0.990"), Decimal("2.326")),
    (Decimal("0.995"), Decimal("2.576")),
)


def z_for(service_level: Decimal) -> Decimal:
    """서비스 수준의 z. 표 사이는 곧게 잇는다 — 셋째 자리까지."""
    if service_level <= Z_TABLE[0][0]:
        return Z_TABLE[0][1]
    for (low, z_low), (high, z_high) in pairwise(Z_TABLE):
        if service_level <= high:
            share = (service_level - low) / (high - low)
            return (z_low + share * (z_high - z_low)).quantize(Decimal("0.001"))
    return Z_TABLE[-1][1]


def stdev(values: list[Decimal]) -> Decimal | None:
    """표본 표준편차. 두 달이 안 되면 **0이 아니라 None** — 변동을 재 보지 않은 것이다."""
    if len(values) < MIN_POINTS:
        return None
    mean = _mean(values)
    variance = sum(((v - mean) ** 2 for v in values), Decimal(0)) / Decimal(
        len(values) - 1
    )
    return variance.sqrt()


def policy(
    values: list[Decimal], lead_time_days: int, service_level: Decimal
) -> tuple[Decimal, Decimal, Decimal, Decimal] | None:
    """`(월평균, 표준편차, 안전재고, 재주문점)`. 변동을 잴 수 없으면 None.

    안전재고 = z × 월 수요 표준편차 × √(리드타임 ÷ 30),
    재주문점 = 월평균 수요 × 리드타임 ÷ 30 + 안전재고 (Q5).
    """
    deviation = stdev(values)
    if deviation is None:
        return None
    average = _mean(values)
    months = Decimal(lead_time_days) / MONTH_DAYS
    safety = _q(z_for(service_level) * deviation * months.sqrt())
    return (
        average.quantize(Decimal("0.001")),
        _q(deviation),
        safety,
        _q(average * months + safety),
    )


# ---- 공급처 종합 점수 (DSN-26 F33, Q6) ----

DELIVERY_WEIGHT = Decimal(50)
LEAD_WEIGHT = Decimal(20)
QUALITY_WEIGHT = Decimal(30)
# QMS 등급 → 그 항목에서 받는 몫. A 30점·B 20점·C 10점·D 0점과 같다.
QUALITY_POINTS = {
    "A": Decimal(1),
    "B": Decimal(2) / Decimal(3),
    "C": Decimal(1) / Decimal(3),
    "D": Decimal(0),
}
GRADE_CUTS = ((Decimal(90), "A"), (Decimal(80), "B"), (Decimal(70), "C"))


def supplier_score(
    on_time_rate: Decimal, lead_ratio: Decimal | None, quality_grade: str | None
) -> tuple[Decimal, str]:
    """`(종합 점수 0~100, 등급)`. 납기 50 · 리드타임 20 · 품질 30.

    **잴 수 없는 항목은 0점이 아니라 빼고**, 남은 항목으로 100점을 다시 나눈다 — QMS를 꺼 둔
    공급처가 품질 0점으로 D가 되면 안 된다. 계약 리드타임을 등록하지 않았을 때도 같다.
    """
    parts = [(DELIVERY_WEIGHT, on_time_rate)]
    if lead_ratio is not None:
        parts.append((LEAD_WEIGHT, lead_ratio))
    if quality_grade is not None:
        parts.append((QUALITY_WEIGHT, QUALITY_POINTS[quality_grade]))
    weight = sum((w for w, _ in parts), Decimal(0))
    score = (sum((w * v for w, v in parts), Decimal(0)) / weight * 100).quantize(
        Decimal("0.1")
    )
    for cut, grade in GRADE_CUTS:
        if score >= cut:
            return score, grade
    return score, "D"
