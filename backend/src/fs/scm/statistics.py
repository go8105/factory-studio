"""수요 예측 셈 (DSN-26 F12·F15, Q2). DB를 모른다 — 숫자만 받아 숫자를 돌려준다.

세 방법을 **모두** 계산하고 최근 실적으로 되짚어(backtest) 오차가 가장 작은 것을 추천한다.
추천은 추천일 뿐이고, 사람이 방법도 값도 바꿀 수 있다(F13).

이력은 `[(YYYY-MM, 수량)]`을 **오름차순**으로 받는다. 빠진 달은 빠진 채로 둔다 — 0으로 채우면
"그 달에 하나도 안 팔렸다"가 되어 평균이 내려앉는다. 수집하지 않은 달과 안 팔린 달은 다르다.
"""

from __future__ import annotations

from decimal import Decimal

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
