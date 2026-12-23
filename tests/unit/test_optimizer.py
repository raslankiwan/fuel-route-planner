from dataclasses import dataclass

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from routing.services.errors import NoFeasiblePlan
from routing.services.optimizer import plan_fuel


@dataclass(frozen=True)
class S:
    mile: float
    price: float


def cost(plan):
    return round(plan.total_cost, 6)


def test_short_trip_empty_tank_buys_exactly_enough():
    plan = plan_fuel([S(0, 3.0)], total_miles=300)
    assert len(plan.purchases) == 1
    assert plan.purchases[0].gallons == pytest.approx(30)
    assert plan.total_cost == pytest.approx(90)
    assert plan.fuel_at_arrival_miles == pytest.approx(0)


def test_buys_only_enough_to_reach_a_cheaper_station():
    plan = plan_fuel([S(0, 4.0), S(100, 3.0)], total_miles=400)
    first, second = plan.purchases
    assert first.miles_bought == pytest.approx(100)
    assert second.miles_bought == pytest.approx(300)
    assert plan.total_cost == pytest.approx(10 * 4.0 + 30 * 3.0)


def test_fills_up_when_nothing_cheaper_is_in_range():
    plan = plan_fuel([S(0, 3.0), S(450, 3.5), S(800, 3.6)], total_miles=1000)
    assert plan.purchases[0].miles_bought == pytest.approx(500)  # full tank at the cheapest
    assert plan.total_gallons == pytest.approx(100)


def test_equal_prices_use_the_fewest_stops():
    stations = [S(m, 3.0) for m in range(0, 1001, 50)]
    plan = plan_fuel(stations, total_miles=1200, stop_cost=1)
    assert len(plan.purchases) == 3
    assert plan.total_gallons == pytest.approx(120)


def test_expensive_first_station_small_first_purchase():
    plan = plan_fuel([S(5, 5.0), S(200, 2.5)], total_miles=600, initial_fuel_miles=5)
    assert plan.purchases[0].miles_bought == pytest.approx(195)
    assert plan.purchases[1].price == 2.5


def test_gap_longer_than_range_is_infeasible():
    with pytest.raises(NoFeasiblePlan) as exc:
        plan_fuel([S(0, 3.0), S(300, 3.0)], total_miles=1000)
    assert exc.value.extra["mile"] == 300.0


def test_no_stations_at_all():
    with pytest.raises(NoFeasiblePlan) as exc:
        plan_fuel([], total_miles=100)
    assert "no stations" in exc.value.message


def test_stations_outside_the_route_are_ignored():
    plan = plan_fuel([S(-5, 1.0), S(0, 3.0), S(900, 1.0)], total_miles=200)
    assert [p.price for p in plan.purchases] == [3.0]


# --- current fuel level -------------------------------------------------------


def test_full_tank_short_trip_needs_no_fuel():
    plan = plan_fuel([S(10, 3.0)], total_miles=400, initial_fuel_miles=500)
    assert plan.purchases == []
    assert plan.total_cost == 0
    assert plan.fuel_at_arrival_miles == pytest.approx(100)


def test_some_fuel_skips_expensive_nearby_station():
    plan = plan_fuel([S(5, 5.0), S(140, 3.0)], total_miles=600, initial_fuel_miles=150)
    assert [p.price for p in plan.purchases] == [3.0]
    assert plan.purchases[0].fuel_on_arrival_miles == pytest.approx(10)
    assert plan.purchases[0].miles_bought == pytest.approx(450)


def test_empty_tank_and_no_station_at_start_is_infeasible():
    with pytest.raises(NoFeasiblePlan) as exc:
        plan_fuel([S(50, 3.0)], total_miles=400, initial_fuel_miles=0)
    assert exc.value.extra["mile"] == 0.0
    assert "mile 50.0" in exc.value.message


def test_first_station_beyond_current_fuel_is_infeasible():
    with pytest.raises(NoFeasiblePlan):
        plan_fuel([S(300, 3.0)], total_miles=800, initial_fuel_miles=250)


def test_boundaries_station_exactly_at_range_and_finish_exactly_at_range():
    plan = plan_fuel([S(0, 3.0), S(500, 2.0)], total_miles=1000)
    assert [p.miles_bought for p in plan.purchases] == pytest.approx([500, 500])
    plan = plan_fuel([S(0, 3.0)], total_miles=500)
    assert plan.total_gallons == pytest.approx(50)


def test_does_not_buy_fuel_it_does_not_need():
    plan = plan_fuel([S(0, 3.0), S(300, 3.2)], total_miles=700, initial_fuel_miles=100)
    # Starts at mile 0 with 100 mi, buys up to 500 at the cheap station, tops up just enough.
    assert plan.fuel_at_arrival_miles == pytest.approx(0)
    assert plan.total_gallons == pytest.approx(60)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"total_miles": -1},
        {"total_miles": 10, "max_range_miles": 0},
        {"total_miles": 10, "mpg": 0},
        {"total_miles": 10, "initial_fuel_miles": 501},
        {"total_miles": 10, "initial_fuel_miles": -1},
    ],
)
def test_invalid_arguments(kwargs):
    with pytest.raises(ValueError):
        plan_fuel([S(0, 3.0)], **kwargs)


# --- optimality: compare with an exhaustive solver ---------------------------


def brute_force(stations, total, initial, max_range, stop_cost=0):
    """Exact minimum of fuel cost + stop_cost per stop, over integer fuel levels (mpg = 1)."""
    stops = sorted((s for s in stations if 0 <= s.mile <= total), key=lambda s: (s.mile, s.price))
    positions = [(0, None)] + [(s.mile, s.price) for s in stops] + [(total, None)]
    dp = {initial: 0.0}
    for k in range(len(positions) - 1):
        mile, price = positions[k]
        if price is not None:
            bought = {}
            for f, c in dp.items():
                for g in range(f, max_range + 1):
                    v = c + (g - f) * price + (stop_cost if g > f else 0)
                    if v < bought.get(g, float("inf")):
                        bought[g] = v
            dp = bought
        d = positions[k + 1][0] - mile
        dp = {f - d: c for f, c in dp.items() if f >= d}
        if not dp:
            return None
    return min(dp.values())


@settings(max_examples=300, deadline=None)
@given(
    data=st.data(),
    total=st.integers(min_value=1, max_value=30),
    max_range=st.integers(min_value=1, max_value=10),
    stop_cost=st.sampled_from([0, 0.5, 1, 4, 15]),
)
def test_matches_exhaustive_optimum(data, total, max_range, stop_cost):
    initial = data.draw(st.integers(min_value=0, max_value=max_range))
    stations = data.draw(
        st.lists(
            st.builds(
                S, st.integers(min_value=0, max_value=total), st.integers(min_value=1, max_value=9)
            ),
            max_size=8,
        )
    )
    best = brute_force(stations, total, initial, max_range, stop_cost)
    if best is None:
        with pytest.raises(NoFeasiblePlan):
            plan_fuel(stations, total, initial, max_range, mpg=1, stop_cost=stop_cost)
        return
    plan = plan_fuel(stations, total, initial, max_range, mpg=1, stop_cost=stop_cost)
    assert plan.objective == pytest.approx(best)
    # Fuel balance: bought + initial == used + left over.
    bought = sum(p.miles_bought for p in plan.purchases)
    assert bought + initial == pytest.approx(total + plan.fuel_at_arrival_miles)
    assert all(p.fuel_on_arrival_miles >= -1e-9 for p in plan.purchases)
    assert all(p.miles_bought <= max_range + 1e-9 for p in plan.purchases)


def test_stop_cost_removes_tiny_top_ups():
    # A slightly cheaper station 20 miles on tempts a pure-cost plan into a 2-gallon top-up.
    stations = [S(0, 3.10), S(20, 3.09), S(450, 3.20)]
    cheapest = plan_fuel(stations, total_miles=900, stop_cost=0)
    practical = plan_fuel(stations, total_miles=900, stop_cost=15)
    assert len(cheapest.purchases) == 3
    assert len(practical.purchases) == 2
    assert practical.total_cost >= cheapest.total_cost
    assert practical.objective < cheapest.total_cost + 15 * 3
