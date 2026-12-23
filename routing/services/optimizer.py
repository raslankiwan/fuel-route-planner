"""Cheapest refuelling plan along a fixed route, with an optional fixed cost per stop.

Model: the route is a line from mile 0 to `total_miles`. Stations sit at known mile
markers with a price per gallon. The tank holds `max_range_miles` of fuel; fuel already
in the tank at the start is free (sunk cost). Objective:

    fuel cost + stop_cost x (number of stops)

`stop_cost` stands for the driver's time at each stop. Without it the cheapest plan
often makes tiny top-ups (a gallon or less) to save fractions of a cent.

Algorithm (Khuller, Malekian & Mestre, "To fill or not to fill", 2007): for a fixed
sequence of stops, the cheapest way to buy fuel is, at each stop u with next stop v:
  * if v is not more expensive, buy just enough to reach v;
  * otherwise fill the tank.
So the fuel on arrival at any stop is 0, or "full tank minus the distance from an earlier
stop", or "starting fuel minus the distance from the start". A dynamic program over
(station, fuel on arrival) with those values is exact, and stays small because only
stations within one tank of each other are connected. `tests/unit/test_optimizer.py`
checks it against an exhaustive solver on random instances.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from .errors import NoFeasiblePlan

EPS = 1e-9


class StationLike(Protocol):
    mile: float
    price: float


@dataclass(frozen=True)
class Purchase:
    station: Any
    mile: float
    price: float
    miles_bought: float
    fuel_on_arrival_miles: float
    mpg: float

    @property
    def gallons(self) -> float:
        return self.miles_bought / self.mpg

    @property
    def cost(self) -> float:
        return self.gallons * self.price


@dataclass
class FuelPlan:
    total_miles: float
    initial_fuel_miles: float
    fuel_at_arrival_miles: float
    max_range_miles: float
    mpg: float
    stop_cost: float = 0.0
    purchases: list[Purchase] = field(default_factory=list)

    @property
    def total_gallons(self) -> float:
        return sum(p.gallons for p in self.purchases)

    @property
    def total_cost(self) -> float:
        """Money spent on fuel."""
        return sum(p.cost for p in self.purchases)

    @property
    def objective(self) -> float:
        """What the optimizer minimises: fuel cost plus the cost of the stops."""
        return self.total_cost + self.stop_cost * len(self.purchases)


@dataclass
class _Label:
    """Best known way to arrive at station `node` with `fuel` miles in the tank."""

    cost: float
    fuel: float
    node: int
    prev: Optional["_Label"]
    bought_at_prev: float  # miles of fuel bought at prev.node before driving here


def _pareto(labels: dict[float, _Label]) -> list[_Label]:
    """Drop states that have less fuel and no lower cost than another state."""
    kept, best_cost = [], float("inf")
    for lab in sorted(labels.values(), key=lambda lab: -lab.fuel):
        if lab.cost < best_cost - EPS:
            kept.append(lab)
            best_cost = lab.cost
    return kept


def plan_fuel(
    stations: Sequence[StationLike],
    total_miles: float,
    initial_fuel_miles: float = 0.0,
    max_range_miles: float = 500.0,
    mpg: float = 10.0,
    stop_cost: float = 0.0,
) -> FuelPlan:
    if total_miles < 0:
        raise ValueError("total_miles must be >= 0")
    if max_range_miles <= 0 or mpg <= 0:
        raise ValueError("max_range_miles and mpg must be > 0")
    if not 0 <= initial_fuel_miles <= max_range_miles + EPS:
        raise ValueError("initial_fuel_miles must be between 0 and max_range_miles")
    if stop_cost < 0:
        raise ValueError("stop_cost must be >= 0")

    R, D = max_range_miles, total_miles
    plan = FuelPlan(D, initial_fuel_miles, 0.0, R, mpg, stop_cost)
    if initial_fuel_miles >= D - EPS:
        plan.fuel_at_arrival_miles = initial_fuel_miles - D
        return plan

    stops = sorted(
        (s for s in stations if -EPS <= s.mile <= D + EPS), key=lambda s: (s.mile, s.price)
    )
    miles = [max(0.0, float(s.mile)) for s in stops]
    price = [float(s.price) for s in stops]
    n = len(stops)
    labels: list[dict[float, _Label]] = [{} for _ in range(n)]

    def relax(v: int, fuel: float, cost: float, prev: _Label | None, bought: float) -> None:
        key = round(fuel, 6)
        current = labels[v].get(key)
        if current is None or cost < current.cost - EPS:
            labels[v][key] = _Label(cost, fuel, v, prev, bought)

    # Leave the start (nothing to buy there) for any station the starting fuel reaches.
    for v in range(n):
        if miles[v] > initial_fuel_miles + EPS:
            break
        relax(v, initial_fuel_miles - miles[v], 0.0, None, 0.0)

    best: tuple[float, _Label, float, float] | None = None  # (cost, label, bought, left)
    reached = -1
    for u in range(n):
        if not labels[u]:
            continue
        reached = u
        for lab in _pareto(labels[u]):
            g, base = lab.fuel, lab.cost + stop_cost
            to_finish = D - miles[u]
            if to_finish <= R + EPS:
                bought = max(0.0, to_finish - g)
                cost = base + bought * price[u] / mpg
                if best is None or cost < best[0] - EPS:
                    best = (cost, lab, bought, g + bought - to_finish)
            for v in range(u + 1, n):
                d = miles[v] - miles[u]
                if d > R + EPS:
                    break
                if price[v] <= price[u]:
                    bought = max(0.0, d - g)  # just enough to reach the cheaper station
                else:
                    bought = R - g  # fill up: everything after this is more expensive
                relax(v, g + bought - d, base + bought * price[u] / mpg, lab, bought)

    if best is None:
        if reached < 0:
            nxt = f" at mile {miles[0]:.1f}." if n else "; no stations on this route."
            raise NoFeasiblePlan("Not enough fuel to reach the first fuel station" + nxt, mile=0.0)
        raise NoFeasiblePlan(
            f"No fuel station within {R:.0f} miles after mile {miles[reached]:.1f}.",
            mile=round(miles[reached], 1),
        )

    # Walk back from the finish to list the purchases in order.
    _, lab, bought, left = best
    chain: list[tuple[_Label, float]] = [(lab, bought)]
    while lab.prev is not None:
        chain.append((lab.prev, lab.bought_at_prev))
        lab = lab.prev
    for lab, bought in reversed(chain):
        if bought > EPS:
            s = stops[lab.node]
            plan.purchases.append(
                Purchase(s, miles[lab.node], price[lab.node], bought, lab.fuel, mpg)
            )
    plan.fuel_at_arrival_miles = max(0.0, left)
    return plan
