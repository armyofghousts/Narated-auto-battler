"""Runtime unit groups.

Phoenixes keep two internal health pools (rebirth available, rebirth consumed)
and Warhounds keep purchased and summoned pools. Targeting, the interface, and
attack count all use the combined group.
"""

from __future__ import annotations

from dataclasses import dataclass

from models.unit import UnitDef
from simulation.precision import D, ceil_units


@dataclass
class DamageResult:
    destroyed: bool
    revived: int
    health_before: object
    health_after: object


@dataclass
class Group:
    unit_id: str
    name: str
    faction: str
    types: list[str]
    cost: int
    attack: int
    defense: int
    hpu: object
    initial_count: int
    current_line: int
    kind: str
    health: object
    unused_health: object
    consumed_health: object
    purchased_health: object
    summoned_health: object
    summoned_total: int

    @classmethod
    def create(cls, unit: UnitDef, quantity: int) -> Group:
        hpu = D(unit.health)
        if "flame_rebirth" in unit.types:
            kind = "phoenix"
        elif unit.id == "chaos_warhounds":
            kind = "warhounds"
        else:
            kind = "normal"
        total = hpu * D(quantity)
        return cls(
            unit_id=unit.id,
            name=unit.name,
            faction=unit.faction,
            types=list(unit.types),
            cost=unit.cost,
            attack=unit.attack,
            defense=unit.defense,
            hpu=hpu,
            initial_count=quantity,
            current_line=unit.line,
            kind=kind,
            health=total if kind == "normal" else D(0),
            unused_health=total if kind == "phoenix" else D(0),
            consumed_health=D(0),
            purchased_health=total if kind == "warhounds" else D(0),
            summoned_health=D(0),
            summoned_total=0,
        )

    @property
    def total_health(self):
        if self.kind == "phoenix":
            return self.unused_health + self.consumed_health
        if self.kind == "warhounds":
            return self.purchased_health + self.summoned_health
        return self.health

    @property
    def alive(self) -> bool:
        return self.total_health > 0

    @property
    def current_count(self) -> int:
        return ceil_units(self.total_health, self.hpu)

    @property
    def max_health(self):
        if self.kind == "warhounds":
            return self.hpu * D(self.initial_count + self.summoned_total)
        return self.hpu * D(self.initial_count)

    @property
    def original_surviving_count(self) -> int:
        if self.kind == "warhounds":
            return min(self.initial_count, ceil_units(self.purchased_health, self.hpu))
        if not self.alive:
            return 0
        return min(self.current_count, self.initial_count)

    @property
    def summoned_living_count(self) -> int:
        if self.kind != "warhounds":
            return 0
        return max(0, self.current_count - self.original_surviving_count)

    def heal_room(self):
        if not self.alive:
            return D(0)
        if self.kind == "warhounds":
            purchased_room = max(D(0), self.hpu * D(self.initial_count) - self.purchased_health)
            summoned_room = max(D(0), self.hpu * D(self.summoned_total) - self.summoned_health)
            return purchased_room + summoned_room
        return max(D(0), self.max_health - self.total_health)

    def regen_room(self):
        if not self.alive:
            return D(0)
        return max(D(0), D(self.current_count) * self.hpu - self.total_health)

    def apply_damage(self, amount) -> DamageResult:
        amount = D(amount)
        before = self.total_health
        revived = 0
        if amount > 0 and before > 0:
            if self.kind == "phoenix":
                self.unused_health, self.consumed_health, revived = _damage_phoenix(
                    self.unused_health, self.consumed_health, self.hpu, amount
                )
            elif self.kind == "warhounds":
                self.purchased_health, self.summoned_health = _damage_warhounds(
                    self.purchased_health, self.summoned_health, amount
                )
            else:
                self.health = max(D(0), self.health - amount)
        after = self.total_health
        return DamageResult(
            destroyed=before > 0 and after <= 0,
            revived=revived,
            health_before=before,
            health_after=after,
        )

    def apply_heal(self, amount) -> int:
        """Restore health. Returns how many models were resurrected."""
        amount = D(amount)
        if not self.alive or amount <= 0:
            return 0
        before = self.current_count
        if self.kind == "phoenix":
            self.unused_health, self.consumed_health = _heal_phoenix(
                self.unused_health,
                self.consumed_health,
                self.hpu,
                self.initial_count,
                amount,
            )
        elif self.kind == "warhounds":
            self.purchased_health, self.summoned_health = _heal_warhounds(
                self.purchased_health,
                self.summoned_health,
                self.hpu,
                self.initial_count,
                self.summoned_total,
                amount,
            )
        else:
            self.health = min(self.max_health, self.health + amount)
        return max(0, self.current_count - before)

    def apply_regen(self, amount) -> None:
        amount = D(amount)
        if not self.alive or "regeneration" not in self.types or amount <= 0:
            return
        room = self.regen_room()
        gained = min(amount, room)
        if gained <= 0:
            return
        if self.kind == "phoenix":
            self.unused_health, self.consumed_health = _add_without_new_charges(
                self.unused_health, self.consumed_health, self.hpu, gained
            )
        elif self.kind == "warhounds":
            self.summoned_health += gained
        else:
            self.health += gained


def _damage_phoenix(unused, consumed, hpu, damage):
    """Apply damage to phoenixes that still have rebirth, then carry excess.

    A slain phoenix with a charge returns at full health in the consumed pool.
    Damage beyond that killing blow continues, so rebirth cannot discard it.
    """
    revived = 0
    unused = D(unused)
    consumed = D(consumed)
    damage = D(damage)
    if unused > 0:
        old_count = ceil_units(unused, hpu)
        if damage < unused:
            unused -= damage
            damage = D(0)
            deaths = old_count - ceil_units(unused, hpu)
            if deaths > 0:
                consumed += D(deaths) * hpu
                revived += deaths
        else:
            damage -= unused
            unused = D(0)
            consumed += D(old_count) * hpu
            revived += old_count
    if damage > 0 and consumed > 0:
        consumed -= damage
        if consumed < 0:
            consumed = D(0)
    return unused, consumed, revived


def _heal_phoenix(unused, consumed, hpu, initial_count, amount):
    """Heal wounds, then resurrect into the consumed-rebirth pool only."""
    unused = D(unused)
    consumed = D(consumed)
    amount = D(amount)
    if unused + consumed <= 0 or amount <= 0:
        return unused, consumed
    if unused > 0:
        cap = D(ceil_units(unused, hpu)) * hpu
        take = min(amount, max(D(0), cap - unused))
        unused += take
        amount -= take
    if amount > 0 and consumed > 0:
        cap = D(ceil_units(consumed, hpu)) * hpu
        take = min(amount, max(D(0), cap - consumed))
        consumed += take
        amount -= take
    if amount <= 0:
        return unused, consumed
    total = unused + consumed
    slots = initial_count - ceil_units(total, hpu)
    health_room = D(initial_count) * hpu - total
    if slots > 0 and health_room > 0:
        consumed += min(amount, health_room, D(slots) * hpu)
    return unused, consumed


def _add_without_new_charges(unused, consumed, hpu, amount):
    unused = D(unused)
    consumed = D(consumed)
    amount = D(amount)
    if unused > 0:
        cap = D(ceil_units(unused, hpu)) * hpu
        take = min(amount, max(D(0), cap - unused))
        unused += take
        amount -= take
    consumed += amount
    return unused, consumed


def _damage_warhounds(purchased, summoned, damage):
    """Summoned hounds absorb damage before purchased hounds."""
    purchased = D(purchased)
    summoned = D(summoned)
    damage = D(damage)
    if summoned >= damage:
        summoned -= damage
    else:
        damage -= summoned
        summoned = D(0)
        purchased = max(D(0), purchased - damage)
    return purchased, summoned


def _heal_warhounds(purchased, summoned, hpu, purchased_initial, summoned_total, amount):
    purchased = D(purchased)
    summoned = D(summoned)
    amount = D(amount)
    if purchased + summoned <= 0 or amount <= 0:
        return purchased, summoned
    purchased_cap = D(purchased_initial) * hpu
    take = min(amount, max(D(0), purchased_cap - purchased))
    purchased += take
    amount -= take
    summoned_cap = D(summoned_total) * hpu
    if amount > 0:
        summoned += min(amount, max(D(0), summoned_cap - summoned))
    return purchased, summoned
