from decimal import Decimal

from models.army import Army, ArmyUnit
from models.battle import UnitBattleState
from simulation.battle import BattleResult, simulate_battle
from simulation.catalog import get_catalog
from simulation.groups import Group

D = Decimal


def army(faction: str, units: list[tuple[str, int]], spell: str | None = None, budget: int = 100000) -> Army:
    return Army(
        faction=faction,
        units=[ArmyUnit(unit_id=unit_id, quantity=quantity) for unit_id, quantity in units],
        spell_id=spell,
        budget=budget,
    )


def fight(
    army_a: Army,
    army_b: Army,
    rounds: int | None = 1,
) -> BattleResult:
    return simulate_battle(army_a, army_b, max_rounds=rounds)


def state(result: BattleResult, side: str, unit_id: str) -> UnitBattleState:
    summary = result.army_a if side == "A" else result.army_b
    return next(unit for unit in summary.units if unit.unit_id == unit_id)


def group(unit_id: str, quantity: int) -> Group:
    unit = get_catalog().unit(unit_id)
    assert unit is not None
    return Group.create(unit, quantity)
