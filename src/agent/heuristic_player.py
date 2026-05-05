"""
heuristic_player.py — A smarter-than-random heuristic player.

Uses type effectiveness, base power, and simple switching logic to make
decisions without any LLM calls. Useful as a baseline and for free testing.
"""

from __future__ import annotations

from poke_env.player import Player
from poke_env.battle import AbstractBattle
from poke_env.player.battle_order import BattleOrder
from poke_env.battle.move import Move
from poke_env.battle.pokemon import Pokemon


# Type effectiveness chart (attacker type → defender types it's super effective against)
TYPE_CHART = {
    "NORMAL": [],
    "FIRE": ["GRASS", "ICE", "BUG", "STEEL"],
    "WATER": ["FIRE", "GROUND", "ROCK"],
    "ELECTRIC": ["WATER", "FLYING"],
    "GRASS": ["WATER", "GROUND", "ROCK"],
    "ICE": ["GRASS", "GROUND", "FLYING", "DRAGON"],
    "FIGHTING": ["NORMAL", "ICE", "ROCK", "DARK", "STEEL"],
    "POISON": ["GRASS", "FAIRY"],
    "GROUND": ["FIRE", "ELECTRIC", "POISON", "ROCK", "STEEL"],
    "FLYING": ["GRASS", "FIGHTING", "BUG"],
    "PSYCHIC": ["FIGHTING", "POISON"],
    "BUG": ["GRASS", "PSYCHIC", "DARK"],
    "ROCK": ["FIRE", "ICE", "FLYING", "BUG"],
    "GHOST": ["PSYCHIC", "GHOST"],
    "DRAGON": ["DRAGON"],
    "DARK": ["PSYCHIC", "GHOST"],
    "STEEL": ["ICE", "ROCK", "FAIRY"],
    "FAIRY": ["FIGHTING", "DRAGON", "DARK"],
}

TYPE_IMMUNITIES = {
    "NORMAL": ["GHOST"],
    "GROUND": ["FLYING"],
    "ELECTRIC": ["GROUND"],
    "FIGHTING": ["GHOST"],
    "POISON": ["STEEL"],
    "PSYCHIC": ["DARK"],
    "GHOST": ["NORMAL"],
    "DRAGON": ["FAIRY"],
}

TYPE_RESISTANCES = {
    "FIRE": ["FIRE", "GRASS", "ICE", "BUG", "STEEL", "FAIRY"],
    "WATER": ["FIRE", "WATER", "ICE", "STEEL"],
    "ELECTRIC": ["ELECTRIC", "FLYING", "STEEL"],
    "GRASS": ["WATER", "ELECTRIC", "GRASS", "GROUND"],
    "ICE": ["ICE"],
    "FIGHTING": ["BUG", "ROCK", "DARK"],
    "POISON": ["GRASS", "FIGHTING", "POISON", "BUG", "FAIRY"],
    "GROUND": ["POISON", "ROCK"],
    "FLYING": ["GRASS", "FIGHTING", "BUG"],
    "PSYCHIC": ["FIGHTING", "PSYCHIC"],
    "BUG": ["GRASS", "FIGHTING", "GROUND"],
    "ROCK": ["NORMAL", "FIRE", "POISON", "FLYING"],
    "GHOST": ["POISON", "BUG"],
    "DRAGON": ["FIRE", "WATER", "ELECTRIC", "GRASS"],
    "DARK": ["GHOST", "DARK"],
    "STEEL": ["NORMAL", "GRASS", "ICE", "FLYING", "PSYCHIC", "BUG", "ROCK", "DRAGON", "STEEL", "FAIRY"],
    "FAIRY": ["FIGHTING", "BUG", "DARK"],
    "NORMAL": [],
}


def _type_effectiveness(move_type: str, defender_types: list[str]) -> float:
    """Calculate type effectiveness multiplier."""
    multiplier = 1.0
    move_type = move_type.upper()
    for dtype in defender_types:
        dtype = dtype.upper()
        # Check immunity
        if move_type in TYPE_IMMUNITIES and dtype in TYPE_IMMUNITIES[move_type]:
            return 0.0
        # Check super effective
        if move_type in TYPE_CHART and dtype in TYPE_CHART[move_type]:
            multiplier *= 2.0
        # Check resistance
        elif dtype in TYPE_RESISTANCES and move_type in TYPE_RESISTANCES[dtype]:
            multiplier *= 0.5
    return multiplier


def _estimate_damage(move: Move, attacker: Pokemon, defender: Pokemon) -> float:
    """Rough damage estimate based on base power and type effectiveness."""
    if move.base_power == 0:
        return 0.0

    power = move.base_power

    # STAB bonus
    if move.type and any(
        t is not None and t.name.upper() == move.type.name.upper()
        for t in attacker.types
    ):
        power *= 1.5

    # Type effectiveness
    defender_types = [t.name.upper() for t in defender.types if t is not None]
    effectiveness = _type_effectiveness(move.type.name.upper(), defender_types)
    power *= effectiveness

    # Accuracy adjustment
    if move.accuracy and isinstance(move.accuracy, (int, float)):
        power *= move.accuracy / 100.0

    return power


class HeuristicPlayer(Player):
    """
    A rule-based player that picks the highest-damage move and switches
    intelligently based on type matchups.
    """

    def choose_move(self, battle: AbstractBattle) -> BattleOrder:
        # If forced to switch, pick the best switch-in
        if battle.force_switch and battle.available_switches:
            return self.create_order(self._best_switch(battle))

        opponent = battle.opponent_active_pokemon

        # Evaluate available moves by estimated damage
        if battle.available_moves and opponent:
            best_move = None
            best_damage = -1.0

            for move in battle.available_moves:
                damage = _estimate_damage(
                    move, battle.active_pokemon, opponent
                )
                if damage > best_damage:
                    best_damage = damage
                    best_move = move

            # Consider switching if we're at a big type disadvantage
            if (
                battle.available_switches
                and not battle.trapped
                and best_damage < 40  # Low damage = bad matchup
                and battle.active_pokemon.current_hp_fraction > 0.3
            ):
                switch = self._best_switch(battle)
                if switch is not None:
                    return self.create_order(switch)

            if best_move is not None:
                return self.create_order(best_move)

        # Fallback
        return self.choose_random_move(battle)

    def _best_switch(self, battle: AbstractBattle) -> Pokemon | None:
        """Pick the best switch-in based on type resistance to the opponent."""
        opponent = battle.opponent_active_pokemon
        if not opponent or not battle.available_switches:
            return battle.available_switches[0] if battle.available_switches else None

        opp_types = [t.name.upper() for t in opponent.types if t is not None]

        best_mon = None
        best_score = -999.0

        for mon in battle.available_switches:
            score = 0.0
            mon_types = [t.name.upper() for t in mon.types if t is not None]

            # Score: how well does this mon resist the opponent's STAB?
            for opp_type in opp_types:
                eff = _type_effectiveness(opp_type, mon_types)
                if eff == 0:
                    score += 3.0  # Immunity is great
                elif eff <= 0.5:
                    score += 1.5  # Resistance is good
                elif eff >= 2.0:
                    score -= 2.0  # Weakness is bad

            # Bonus for having super effective STAB against the opponent
            for mon_type in mon_types:
                eff = _type_effectiveness(mon_type, opp_types)
                if eff >= 2.0:
                    score += 1.0

            # HP factor — prefer healthier mons
            score += mon.current_hp_fraction * 0.5

            if score > best_score:
                best_score = score
                best_mon = mon

        return best_mon
