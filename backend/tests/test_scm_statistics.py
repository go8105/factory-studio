"""SCM-1d: 수요 예측 셈 (DSN-26 F12·F15, Q2). DB 없이 숫자만 본다."""

from decimal import Decimal

from fs.scm import statistics as st


def _history(pairs):
    return [(month, Decimal(qty)) for month, qty in pairs]


FLAT = _history([(f"2026-{m:02d}", 100) for m in range(1, 13)])
RISING = _history([(f"2026-{m:02d}", 100 + 10 * m) for m in range(1, 13)])


def test_a_moving_average_sees_only_the_last_three():
    history = _history([("2026-10", 10), ("2026-11", 20), ("2026-12", 300)])
    assert st.predict("MA", history, "2027-01") == Decimal("110.000")
    # 네 번째 달이 더 있어도 보지 않는다.
    older = _history([("2026-09", 999)]) + history
    assert st.predict("MA", older, "2027-01") == Decimal("110.000")


def test_b_smoothing_leans_on_the_recent():
    """α 0.3 — 최근 값이 더 무겁지만 옛 값도 남는다. 뛴 달 하나에 끌려가지 않는다."""
    history = _history([("2026-10", 100), ("2026-11", 100), ("2026-12", 200)])
    guess = st.predict("SES", history, "2027-01")
    assert Decimal(100) < guess < Decimal(200)
    assert guess == Decimal("130.000")


def test_c_seasonal_needs_a_year():
    short = FLAT[:11]
    assert st.predict("SEASONAL", short, "2027-01") is None
    assert st.predict("SEASONAL", FLAT, "2027-01") == Decimal("100.000")


def test_d_seasonal_keeps_this_year_size():
    """해마다 커지는 품목은 **올해 크기**로 예측한다 — 계절 무늬만 과거에서 가져온다."""
    two_years = _history(
        [(f"2026-{m:02d}", 100) for m in range(1, 13)]
        + [(f"2027-{m:02d}", 200) for m in range(1, 13)]
    )
    # 무늬가 평평하면 최근 1년 수준(200)이 그대로 나온다. 두 해 평균(150)이 아니다.
    assert st.predict("SEASONAL", two_years, "2028-01") == Decimal("200.000")


def test_e_a_flat_item_has_no_error():
    """늘 같은 양이면 어느 방법이든 맞는다 — MAPE 0%."""
    assert st.backtest("MA", FLAT) == Decimal("0.0000")
    assert st.backtest("SES", FLAT) == Decimal("0.0000")


def test_f_error_is_none_not_zero_when_nothing_to_compare():
    """재 보지 않은 것과 틀리지 않은 것은 다르다."""
    assert st.backtest("MA", []) is None
    # 실적이 0뿐이면 비율 오차로 말할 수 없다.
    zeros = _history([(f"2026-{m:02d}", 0) for m in range(1, 7)])
    assert st.backtest("MA", zeros) is None
    # 이력이 짧으면 계절 지수는 아예 서지 않는다.
    assert st.backtest("SEASONAL", FLAT[:6]) is None


def test_g_choose_takes_the_smallest_error():
    method, error = st.choose(RISING)
    assert method in st.METHODS
    assert error == min(
        e for e in (st.backtest(m, RISING) for m in st.METHODS) if e is not None
    )
    # 꾸준히 오르는 품목에서는 **지수평활이 더 뒤처진다** — α 0.3이라 옛 수준을 오래 들고 있고,
    # 3개월 평균은 두 달치만 뒤처진다. 그래서 여기서는 이동평균이 추천된다.
    assert st.backtest("SES", RISING) > st.backtest("MA", RISING)
    assert method == "MA"


def test_h_choose_falls_back_to_moving_average():
    """잴 수 없으면 가장 적은 이력으로 서는 방법으로 시작한다."""
    assert st.choose([]) == ("MA", None)
    assert st.choose(_history([("2026-12", 50)])) == ("MA", None)


def test_i_months_after_skips_the_base_month():
    """기준 월은 실적이 다 모인 마지막 달이다 — 예측하지 않는다."""
    assert st.months_after("2026-11", 3) == ["2026-12", "2027-01", "2027-02"]
    assert st.months_after("2026-12", 1) == ["2027-01"]


def test_j_a_forecast_is_never_negative():
    """내려가는 품목을 멀리 밀어도 '마이너스로 팔린다'는 말은 없다."""
    falling = _history([("2026-10", 30), ("2026-11", 10), ("2026-12", 0)])
    assert st.predict("MA", falling, "2027-01") >= 0
    assert st.predict("SES", falling, "2027-01") >= 0


# ---- SCM-1e 재고 정책·공급처 점수 ----


def test_k_z_follows_the_service_level():
    """서비스 수준이 높을수록 z가 커진다. 표 사이는 곧게 잇는다."""
    assert st.z_for(Decimal("0.95")) == Decimal("1.645")
    assert st.z_for(Decimal("0.80")) == Decimal("0.842")
    assert st.z_for(Decimal("0.995")) == Decimal("2.576")
    middle = st.z_for(Decimal("0.925"))
    assert Decimal("1.282") < middle < Decimal("1.645")


def test_l_standard_deviation_needs_two_months():
    """한 달로는 변동을 말할 수 없다 — **0이 아니라 None**이다."""
    assert st.stdev([Decimal(100)]) is None
    assert st.stdev([]) is None
    assert st.stdev([Decimal(100), Decimal(100)]) == 0


def test_m_policy_follows_the_formula():
    """안전재고 = z × 표준편차 × √(리드타임/30), 재주문점 = 월평균 × 리드타임/30 + 안전재고."""
    values = [Decimal(100), Decimal(120), Decimal(80), Decimal(100)]
    average, deviation, safety, reorder = st.policy(values, 30, Decimal("0.95"))
    assert average == Decimal("100.000")
    # 리드타임이 딱 한 달이면 √1 = 1이라 안전재고는 z × 표준편차 그대로다.
    assert safety == (Decimal("1.645") * deviation).quantize(Decimal("0.001"))
    assert reorder == (average + safety).quantize(Decimal("0.001"))
    assert reorder >= safety, "DB CHECK가 재주문점 >= 안전재고를 요구한다"


def test_n_policy_skips_an_item_without_variation_history():
    assert st.policy([Decimal(100)], 30, Decimal("0.95")) is None


def test_o_a_missing_part_is_dropped_not_zeroed():
    """QMS를 꺼 둔 공급처가 품질 0점으로 D가 되면 안 된다."""
    full = st.supplier_score(Decimal(1), Decimal(1), "A")
    assert full == (Decimal("100.0"), "A")
    # 납기·리드타임이 만점인데 품질을 모르면 100점이다 — 0점을 보태는 것이 아니다.
    assert st.supplier_score(Decimal(1), Decimal(1), None) == (Decimal("100.0"), "A")
    assert st.supplier_score(Decimal(1), None, None) == (Decimal("100.0"), "A")
    # 품질이 D면 30점을 잃어 70점이다.
    assert st.supplier_score(Decimal(1), Decimal(1), "D") == (Decimal("70.0"), "C")


def test_p_grades_follow_the_score():
    assert st.supplier_score(Decimal("0.5"), Decimal(1), "D")[1] == "D"
    assert st.supplier_score(Decimal("0.8"), Decimal(1), "B")[1] == "B"
