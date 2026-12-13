"""A flat price day gives one consistent price_limit pattern (PDS-099).

Totals are sums (spot or Norgespris plus grid rent), so prices that are equal
in NOK can differ in the last float bit (0.1 + 0.2 != 0.3). Ties must be
compared in micro-NOK, as the cheapest-hours scheduler does, so a flat day
with float noise is treated exactly like an exactly flat day.
"""

import pytest

from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.switch_logic import price_limit_hours

EXACT = [0.3] * 24
# Same NOK price every hour, but every other hour carries float noise.
NOISY = [0.1 + 0.2 if hour % 2 else 0.3 for hour in range(24)]


@pytest.mark.unit
def test_noisy_flat_day_has_float_noise() -> None:
    assert len(set(NOISY)) == 2


@pytest.mark.unit
def test_noisy_flat_day_gets_the_exact_flat_day_offsets() -> None:
    assert Prices.hour_offsets(NOISY) == Prices.hour_offsets(EXACT)


@pytest.mark.unit
@pytest.mark.parametrize("setpoint", [0.0, 0.25, 0.5, 0.75, 1.0])
def test_price_limit_rule_is_the_same_on_a_noisy_flat_day(setpoint: float) -> None:
    assert price_limit_hours(setpoint, NOISY) == price_limit_hours(setpoint, EXACT)


@pytest.mark.unit
@pytest.mark.parametrize("setpoint", [0.25, 0.5, 0.75])
def test_threshold_on_a_noisy_flat_day_is_the_flat_price(setpoint: float) -> None:
    prices = Prices({}, settings={})
    assert prices.get_price_of_the_offset(NOISY, setpoint) == pytest.approx(0.3)


@pytest.mark.unit
def test_distinct_prices_still_sort_by_price() -> None:
    prices = [0.300001, 0.3, 0.300002]
    assert Prices.hour_offsets(prices) == [0.5, 0.0, 1.0]


def _chart_bar_colors(prices: list[float]) -> list[list[str]]:
    return _chart_bar_colors_for(prices, {"Boiler": 0.5})


def _chart_bar_colors_for(
    prices: list[float], setpoints: dict[str, float]
) -> list[list[str]]:
    from unittest.mock import patch

    import pandas as pd

    from price_driven_switch.frontend import st_functions

    prices_df = pd.DataFrame({"Prices": prices})
    with patch.object(st_functions.st, "plotly_chart") as chart:
        st_functions.plot_prices(prices_df, setpoints, prices, show_time=False)
    fig = chart.call_args.args[0]
    return [list(trace.marker.color) for trace in fig.data if trace.type == "bar"]


@pytest.mark.unit
def test_streamlit_chart_colors_a_noisy_flat_day_like_an_exact_one() -> None:
    assert _chart_bar_colors(NOISY) == _chart_bar_colors(EXACT)


@pytest.mark.unit
def test_streamlit_chart_uses_switch_offsets_on_a_25_hour_day() -> None:
    # Offsets divide by hours - 1 (24 here), not a fixed 23, so the chart
    # colors the same hours the switch turns on on a DST autumn day.
    prices = [0.1 + hour / 100 for hour in range(25)]
    setpoint = 0.98
    (colors,) = _chart_bar_colors_for(prices, {"Boiler": setpoint})
    offsets = Prices.hour_offsets(prices)
    on = [color != "rgba(128, 128, 128, 0.3)" for color in colors]
    assert on == [offset < setpoint for offset in offsets]
    assert sum(on) == 24
