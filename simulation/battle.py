"""Explicit, simultaneous, deterministic battle rounds."""

from __future__ import annotations

from decimal import Decimal

from config import get_settings
from models.army import Army
from models.battle import (
    ArmySummary,
    BattleEvent,
    BattleResult,
    RoundDamage,
    RoundRecord,
    RoundUnit,
    UnitBattleState,
)
from models.spell import SpellDef
from simulation.army import army_point_cost, require_valid
from simulation.catalog import Catalog, ModifierRules, get_catalog
from simulation.damage import calculate_normal_damage
from simulation.groups import Group
from simulation.modifiers import damage_multiplier, defense_multiplier
from simulation.precision import D
from simulation.spells import (
    active_spell,
    apply_opening_spell,
    queue_magical_damage,
    spell_changes_state,
)
from simulation.targeting import (
    attack_allocations,
    flanking_active,
    has_target,
    normalize_lines,
)


def classify_victory(percentage: Decimal) -> str:
    if percentage >= 55:
        return "Decisive Victory"
    if percentage >= 20:
        return "Close Victory"
    return "Pyrrhic Victory"


def simulate_battle(
    army_a: Army,
    army_b: Army,
    max_rounds: int | None = None,
) -> BattleResult:
    catalog = get_catalog()
    if max_rounds is None:
        max_rounds = get_settings().max_battle_rounds
    if max_rounds < 1:
        raise ValueError("The maximum number of rounds must be at least 1.")

    army_a = army_a.model_copy(update={"name": "Army A"})
    army_b = army_b.model_copy(update={"name": "Army B"})
    require_valid(army_a, catalog)
    require_valid(army_b, catalog)

    rules = catalog.rules
    groups_a = _build_groups(army_a, catalog)
    groups_b = _build_groups(army_b, catalog)
    events: list[BattleEvent] = []
    if normalize_lines(groups_a):
        events.extend(_line_events("Army A", 0, prebattle=True))
    if normalize_lines(groups_b):
        events.extend(_line_events("Army B", 0, prebattle=True))

    points_a = army_point_cost(army_a, catalog)
    points_b = army_point_cost(army_b, catalog)
    events.append(
        _event(
            0,
            "battle_started",
            (
                f"The battle begins. Army A ({army_a.faction}, {points_a} points) "
                f"faces Army B ({army_b.faction}, {points_b} points)."
            ),
            data={"armyAPoints": points_a, "armyBPoints": points_b},
        )
    )

    timeline: list[RoundDamage] = []
    records: list[RoundRecord] = []
    rounds_played = 0
    winner: str | None = None
    status: str | None = None
    reason: str | None = None
    announced: set[tuple[str, str]] = set()
    starting_health_a = _army_health(groups_a)
    starting_health_b = _army_health(groups_b)

    for round_num in range(1, max_rounds + 1):
        spell_a = active_spell(army_a.spell_id, groups_a, catalog)
        spell_b = active_spell(army_b.spell_id, groups_b, catalog)
        if not _can_affect(groups_a, spell_a, groups_b, rules) and not _can_affect(
            groups_b, spell_b, groups_a, rules
        ):
            winner, status, reason = "Draw", "draw", "stalemate"
            break

        before = _signature(groups_a, groups_b)
        event_start = len(events)
        _announce(events, announced, round_num, "Army A", spell_a)
        _announce(events, announced, round_num, "Army B", spell_b)
        for payload in apply_opening_spell(groups_a, spell_a, catalog):
            events.append(_from_payload("Army A", round_num, payload))
        for payload in apply_opening_spell(groups_b, spell_b, catalog):
            events.append(_from_payload("Army B", round_num, payload))
        before_counts = _counts(groups_a, groups_b)

        pending: dict[int, Decimal] = {}
        if _cavalry_will_flank(groups_a, groups_b):
            events.append(_flank_event("Army A", round_num, groups_b))
        if _cavalry_will_flank(groups_b, groups_a):
            events.append(_flank_event("Army B", round_num, groups_a))
        _queue_attacks(
            groups_a,
            groups_b,
            spell_a,
            spell_b,
            flanking_active(groups_a, groups_b),
            rules,
            pending,
        )
        _queue_attacks(
            groups_b,
            groups_a,
            spell_b,
            spell_a,
            flanking_active(groups_b, groups_a),
            rules,
            pending,
        )
        for payload in queue_magical_damage(spell_a, groups_b, pending):
            events.append(_from_payload("Army A", round_num, payload))
        for payload in queue_magical_damage(spell_b, groups_a, pending):
            events.append(_from_payload("Army B", round_num, payload))

        _apply_pending(groups_a, pending, "Army A", spell_a, round_num, events)
        _apply_pending(groups_b, pending, "Army B", spell_b, round_num, events)
        health_before_regen = {id(group): group.total_health for group in groups_a + groups_b}
        for group in groups_a + groups_b:
            group.apply_regen(rules.regeneration)
        if normalize_lines(groups_a):
            events.extend(_line_events("Army A", round_num, prebattle=False))
        if normalize_lines(groups_b):
            events.extend(_line_events("Army B", round_num, prebattle=False))

        dealt_to_b = _queued_against(pending, groups_b)
        dealt_to_a = _queued_against(pending, groups_a)
        timeline.append(
            RoundDamage(
                round_number=round_num,
                army_a=dealt_to_b,
                army_b=dealt_to_a,
            )
        )
        records.append(
            _round_record(
                round_num,
                groups_a,
                groups_b,
                before_counts,
                health_before_regen,
                dealt_to_a,
                dealt_to_b,
                starting_health_a,
                starting_health_b,
                spell_a,
                spell_b,
                events[event_start:],
            )
        )
        rounds_played = round_num
        a_alive = any(group.alive for group in groups_a)
        b_alive = any(group.alive for group in groups_b)
        if not a_alive and not b_alive:
            winner, status, reason = "Draw", "draw", "mutual_destruction"
            break
        if not a_alive:
            winner, status, reason = "Army B", "victory", "army_a_destroyed"
            break
        if not b_alive:
            winner, status, reason = "Army A", "victory", "army_b_destroyed"
            break
        if (
            timeline[-1].army_a == 0
            and timeline[-1].army_b == 0
            and before == _signature(groups_a, groups_b)
        ):
            winner, status, reason = "Draw", "draw", "stalemate"
            break
    else:
        winner, status, reason = "Inconclusive", "inconclusive", "max_rounds"

    summary_a = _summarize("Army A", army_a, points_a, groups_a)
    summary_b = _summarize("Army B", army_b, points_b, groups_b)
    classification = None
    if status == "victory":
        owned = summary_a if winner == "Army A" else summary_b
        classification = classify_victory(owned.surviving_value_percentage)
    events.append(_event(rounds_played, "battle_ended", _ending_message(winner, status, reason, classification, rounds_played), data={
        "winner": winner,
        "status": status,
        "victoryClassification": classification,
        "terminationReason": reason,
    }))
    return BattleResult(
        winner=winner,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
        victory_classification=classification,
        rounds=rounds_played,
        termination_reason=reason or "max_rounds",
        army_a=summary_a,
        army_b=summary_b,
        events=events,
        damage_timeline=timeline,
        round_records=records,
    )


_SPECIAL_EVENTS = {
    "spell_activated",
    "magical_damage_dealt",
    "units_summoned",
    "units_resurrected",
    "cavalry_flanking_activated",
    "phoenix_revived",
    "mage_killed",
    "spell_deactivated",
}
_LINE_EVENTS = {"frontline_collapsed", "battle_lines_advanced"}


def _army_health(groups: list[Group]) -> Decimal:
    return sum((group.total_health for group in groups), D(0))


def _army_soldiers(groups: list[Group]) -> int:
    return sum(group.current_count for group in groups)


def _counts(groups_a: list[Group], groups_b: list[Group]) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = {}
    for army_name, groups in (("Army A", groups_a), ("Army B", groups_b)):
        for group in groups:
            counts[(army_name, group.unit_id)] = group.current_count
    return counts


def _round_record(
    round_num: int,
    groups_a: list[Group],
    groups_b: list[Group],
    before_counts: dict[tuple[str, str], int],
    health_before_regen: dict[int, Decimal],
    dealt_to_a: Decimal,
    dealt_to_b: Decimal,
    starting_health_a: Decimal,
    starting_health_b: Decimal,
    spell_a: SpellDef | None,
    spell_b: SpellDef | None,
    round_events: list[BattleEvent],
) -> RoundRecord:
    units = _round_units("Army A", groups_a, before_counts) + _round_units("Army B", groups_b, before_counts)
    active = [spell.name for spell in (spell_a, spell_b) if spell is not None]
    special = [event.message for event in round_events if event.type in _SPECIAL_EVENTS]
    for group in groups_a + groups_b:
        before_health = health_before_regen.get(id(group), group.total_health)
        if before_health > 0 and group.total_health > before_health:
            special.append(f"{group.name} regenerated.")
    destroyed = [event.message for event in round_events if event.type == "unit_group_destroyed"]
    line_changes = [event.message for event in round_events if event.type in _LINE_EVENTS]
    soldiers_a = _army_soldiers(groups_a)
    soldiers_b = _army_soldiers(groups_b)
    health_a = _army_health(groups_a)
    health_b = _army_health(groups_b)
    text = _round_text(
        dealt_to_a,
        dealt_to_b,
        soldiers_a,
        soldiers_b,
        health_a,
        health_b,
        units,
        active,
        special,
        destroyed,
        line_changes,
    )
    return RoundRecord(
        round_number=round_num,
        damage_dealt_a=dealt_to_b,
        damage_received_a=dealt_to_a,
        damage_dealt_b=dealt_to_a,
        damage_received_b=dealt_to_b,
        health_a=health_a,
        health_b=health_b,
        starting_health_a=starting_health_a,
        starting_health_b=starting_health_b,
        soldiers_a=soldiers_a,
        soldiers_b=soldiers_b,
        units=units,
        active_spells=active,
        special_abilities=special,
        destroyed_groups=destroyed,
        line_changes=line_changes,
        text=text,
    )


def _round_units(
    army_name: str,
    groups: list[Group],
    before_counts: dict[tuple[str, str], int],
) -> list[RoundUnit]:
    rows: list[RoundUnit] = []
    for group in sorted(groups, key=lambda item: item.unit_id):
        before = before_counts.get((army_name, group.unit_id), group.current_count)
        surviving = group.current_count
        rows.append(
            RoundUnit(
                army=army_name,
                unit_id=group.unit_id,
                name=group.name,
                surviving_count=surviving,
                casualties=max(0, before - surviving),
                current_health=group.total_health,
                current_line=group.current_line if group.alive else None,
            )
        )
    return rows


def _round_text(
    dealt_to_a: Decimal,
    dealt_to_b: Decimal,
    soldiers_a: int,
    soldiers_b: int,
    health_a: Decimal,
    health_b: Decimal,
    units: list[RoundUnit],
    active: list[str],
    special: list[str],
    destroyed: list[str],
    line_changes: list[str],
) -> str:
    parts = [
        f"Army A dealt {_display(dealt_to_b)} damage and received {_display(dealt_to_a)}.",
        f"Army B dealt {_display(dealt_to_a)} damage and received {_display(dealt_to_b)}.",
        f"Army A has {soldiers_a} soldiers and {_display(health_a)} health remaining.",
        f"Army B has {soldiers_b} soldiers and {_display(health_b)} health remaining.",
    ]
    for unit in units:
        line = unit.current_line if unit.current_line is not None else "none"
        parts.append(
            f"{unit.army} {unit.name}: {unit.surviving_count} surviving, {unit.casualties} casualties, line {line}."
        )
    if active:
        parts.append("Active spells: " + ", ".join(active) + ".")
    parts.extend(special)
    parts.extend(destroyed)
    parts.extend(line_changes)
    return " ".join(parts)


def _display(value: Decimal) -> str:
    amount = D(value)
    integral = amount.to_integral_value()
    if amount == integral:
        return str(int(integral))
    return format(amount.normalize(), "f")


def _build_groups(army: Army, catalog: Catalog) -> list[Group]:
    groups: list[Group] = []
    for entry in army.units:
        if entry.quantity <= 0:
            continue
        unit = catalog.unit(entry.unit_id)
        if unit is None:
            raise RuntimeError(f"Unknown unit id '{entry.unit_id}'.")
        groups.append(Group.create(unit, entry.quantity))
    return groups


def _can_affect(groups: list[Group], spell: SpellDef | None, enemy: list[Group], rules: ModifierRules) -> bool:
    del rules
    if not any(group.alive for group in groups) or not any(group.alive for group in enemy):
        return False
    if spell_changes_state(spell, groups):
        return True
    for group in groups:
        if group.alive and "regeneration" in group.types and group.regen_room() > 0:
            return True
        if has_target(group, enemy):
            return True
    return False


def _queue_attacks(
    attackers: list[Group],
    defenders: list[Group],
    attacker_spell: SpellDef | None,
    defender_spell: SpellDef | None,
    flanking: bool,
    rules: ModifierRules,
    pending: dict[int, Decimal],
) -> None:
    defense_scale = defense_multiplier(attacker_spell)
    for attacker in sorted(attackers, key=lambda group: group.unit_id):
        for fraction, targets in attack_allocations(attacker, defenders, flanking, rules.flank_share):
            living = [target for target in targets if target.alive and target.total_health > 0]
            total_health = sum((target.total_health for target in living), D(0))
            if total_health <= 0:
                continue
            for target in living:
                share = fraction * (target.total_health / total_health)
                multiplier = damage_multiplier(
                    attacker, target, attackers, attacker_spell, defender_spell, rules
                )
                damage = calculate_normal_damage(
                    attacker.attack,
                    D(target.defense) * defense_scale,
                    attacker.current_count,
                    share,
                    multiplier,
                    rules.minimum_base,
                )
                if damage > 0:
                    pending[id(target)] = pending.get(id(target), D(0)) + damage


def _apply_pending(
    groups: list[Group],
    pending: dict[int, Decimal],
    army_name: str,
    spell: SpellDef | None,
    round_num: int,
    events: list[BattleEvent],
) -> None:
    for group in sorted(groups, key=lambda item: item.unit_id):
        amount = pending.get(id(group), D(0))
        if amount <= 0 or not group.alive:
            continue
        result = group.apply_damage(amount)
        if result.revived:
            noun = "unit is" if result.revived == 1 else "units are"
            events.append(
                _event(
                    round_num,
                    "phoenix_revived",
                    f"{result.revived} {group.name} {noun} reborn.",
                    army=army_name,
                    unit_id=group.unit_id,
                    data={"count": result.revived},
                )
            )
        if result.destroyed:
            events.append(
                _event(
                    round_num,
                    "unit_group_destroyed",
                    f"The {group.name} group was destroyed.",
                    army=army_name,
                    unit_id=group.unit_id,
                )
            )
            if "mage" in group.types:
                events.append(
                    _event(
                        round_num,
                        "mage_killed",
                        f"The {group.name} was killed.",
                        army=army_name,
                        unit_id=group.unit_id,
                    )
                )
                if spell is not None:
                    events.append(
                        _event(
                            round_num,
                            "spell_deactivated",
                            f"{spell.name} will not be cast again.",
                            army=army_name,
                            data={"spellId": spell.id},
                        )
                    )


def _announce(
    events: list[BattleEvent],
    announced: set[tuple[str, str]],
    round_num: int,
    army_name: str,
    spell: SpellDef | None,
) -> None:
    if spell is None or (army_name, spell.id) in announced:
        return
    announced.add((army_name, spell.id))
    events.append(
        _event(
            round_num,
            "spell_activated",
            f"{army_name} activates {spell.name}.",
            army=army_name,
            data={"spellId": spell.id, "spellName": spell.name},
        )
    )


def _cavalry_will_flank(own: list[Group], enemy: list[Group]) -> bool:
    if not flanking_active(own, enemy):
        return False
    return any(
        group.alive and "cavalry" in group.types and group.current_line == 1 and group.attack > 0
        for group in own
    )


def _flank_event(army_name: str, round_num: int, enemy: list[Group]) -> BattleEvent:
    line_two = any(group.alive and group.current_line == 2 for group in enemy)
    if line_two:
        message = f"{army_name} cavalry flanking is active and splits attacks between enemy lines 1 and 2."
    else:
        message = f"{army_name} cavalry flanking is active. Enemy line 2 is empty, so the attacks stay on line 1."
    return _event(
        round_num,
        "cavalry_flanking_activated",
        message,
        army=army_name,
        data={"line2Empty": not line_two},
    )


def _line_events(army_name: str, round_num: int, prebattle: bool) -> list[BattleEvent]:
    if prebattle:
        collapsed = f"{army_name} had an empty front line before the battle."
        advanced = f"{army_name} closed its empty front line before the first round."
    else:
        collapsed = f"{army_name}'s front line collapsed."
        advanced = f"{army_name}'s surviving units advanced."
    return [
        _event(round_num, "frontline_collapsed", collapsed, army=army_name),
        _event(round_num, "battle_lines_advanced", advanced, army=army_name),
    ]


def _queued_against(pending: dict[int, Decimal], groups: list[Group]) -> Decimal:
    return sum((pending.get(id(group), D(0)) for group in groups), D(0))


def _signature(groups_a: list[Group], groups_b: list[Group]) -> tuple:
    def pack(groups: list[Group]) -> tuple:
        rows = []
        for group in sorted(groups, key=lambda item: item.unit_id):
            rows.append(
                (
                    group.unit_id,
                    format(D(group.total_health).normalize(), "f"),
                    format(D(group.unused_health).normalize(), "f"),
                    format(D(group.consumed_health).normalize(), "f"),
                    format(D(group.purchased_health).normalize(), "f"),
                    format(D(group.summoned_health).normalize(), "f"),
                    group.summoned_total,
                    group.current_line,
                )
            )
        return tuple(rows)

    return (pack(groups_a), pack(groups_b))


def _summarize(name: str, army: Army, initial_points: int, groups: list[Group]) -> ArmySummary:
    units: list[UnitBattleState] = []
    surviving_points = 0
    for group in sorted(groups, key=lambda item: (item.current_line, item.unit_id)):
        original = group.original_surviving_count
        surviving_points += original * group.cost
        units.append(
            UnitBattleState(
                unit_id=group.unit_id,
                name=group.name,
                initial_count=group.initial_count,
                surviving_count=group.current_count,
                surviving_original_count=original,
                summoned_count=group.summoned_living_count,
                casualties=max(0, group.initial_count - original),
                current_health=group.total_health,
                max_health=group.max_health,
                current_line=group.current_line if group.alive else None,
            )
        )
    if initial_points <= 0:
        percentage = D(0)
    else:
        percentage = (D(surviving_points) / D(initial_points)) * D(100)
    return ArmySummary(
        name=name,
        faction=army.faction,
        spell_id=army.spell_id,
        initial_points=initial_points,
        surviving_original_points=surviving_points,
        surviving_value_percentage=percentage,
        units=units,
    )


def _ending_message(
    winner: str | None,
    status: str | None,
    reason: str | None,
    classification: str | None,
    rounds_played: int,
) -> str:
    if status == "victory":
        return f"The battle ends. {winner} achieved a {classification}."
    if reason == "mutual_destruction":
        return "The battle ends in a draw. Both armies were destroyed."
    if reason == "stalemate":
        return "The battle ends in a draw. Neither army could cause damage or change the battle state."
    return f"The battle ends as inconclusive after {rounds_played} rounds."


def _from_payload(army_name: str, round_num: int, payload: dict) -> BattleEvent:
    return _event(
        round_num,
        payload["type"],
        payload["message"],
        army=army_name,
        unit_id=payload.get("unitId"),
        data=payload.get("data") or {},
    )


def _event(
    round_number: int,
    event_type: str,
    message: str,
    army: str | None = None,
    unit_id: str | None = None,
    data: dict | None = None,
) -> BattleEvent:
    return BattleEvent(
        round_number=round_number,
        type=event_type,
        army=army,
        unit_id=unit_id,
        message=message,
        data=data or {},
    )
