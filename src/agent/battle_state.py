"""
battle_state.py — Serialize a poke-env Battle object into a structured text
prompt suitable for LLM consumption.

The serializer extracts all decision-relevant information from the battle and
formats it as a readable, structured text block that an LLM can reason over.
"""

from __future__ import annotations

from poke_env.battle import Battle, AbstractBattle
from poke_env.battle.pokemon import Pokemon
from poke_env.battle.move import Move


def _format_hp(pokemon: Pokemon) -> str:
    """Format HP as a percentage string."""
    if pokemon.fainted:
        return "0%"
    hp = pokemon.current_hp_fraction
    return f"{hp * 100:.0f}%"


def _format_status(pokemon: Pokemon) -> str:
    """Format status condition."""
    if pokemon.status is None:
        return "healthy"
    return pokemon.status.name.lower()


def _format_boosts(pokemon: Pokemon) -> str:
    """Format stat boosts/drops."""
    boosts = {
        stat: val for stat, val in pokemon.boosts.items() if val != 0
    }
    if not boosts:
        return "none"
    parts = []
    for stat, val in boosts.items():
        sign = "+" if val > 0 else ""
        parts.append(f"{stat} {sign}{val}")
    return ", ".join(parts)


def _format_type(pokemon: Pokemon) -> str:
    """Format Pokémon typing."""
    types = [t.name.capitalize() for t in pokemon.types if t is not None]
    return "/".join(types) if types else "Unknown"


def _format_move(move: Move) -> str:
    """Format a single move with its key attributes."""
    parts = [
        f"{move.id.replace('-', ' ').title()}",
        f"Type: {move.type.name.capitalize() if move.type else 'Unknown'}",
        f"Category: {move.category.name.capitalize() if move.category else 'Unknown'}",
        f"Power: {move.base_power if move.base_power > 0 else 'N/A'}",
        f"Accuracy: {move.accuracy if move.accuracy else 'N/A'}",
    ]
    if move.current_pp is not None:
        parts.append(f"PP: {move.current_pp}/{move.max_pp}")
    # Priority moves
    if move.priority != 0:
        parts.append(f"Priority: {'+' if move.priority > 0 else ''}{move.priority}")
    return " | ".join(parts)


def serialize_battle(battle: AbstractBattle) -> str:
    """
    Convert a Battle object into a structured text representation.

    This is the core function that bridges poke-env's battle state and the
    LLM's prompt. It produces a human-readable summary of everything the
    agent needs to make a decision.
    """
    sections = []

    # ── Header ────────────────────────────────────────────────────
    sections.append(f"=== BATTLE STATE (Turn {battle.turn}) ===")
    sections.append(f"Format: {battle.battle_tag}")

    # ── Your active Pokémon ───────────────────────────────────────
    active = battle.active_pokemon
    if active and not isinstance(active, list):
        sections.append("")
        sections.append("--- YOUR ACTIVE POKÉMON ---")
        sections.append(f"  Name: {active.species}")
        sections.append(f"  Type: {_format_type(active)}")
        sections.append(f"  HP: {_format_hp(active)}")
        sections.append(f"  Status: {_format_status(active)}")
        sections.append(f"  Boosts: {_format_boosts(active)}")
        if active.ability:
            sections.append(f"  Ability: {active.ability}")
        if active.item:
            sections.append(f"  Item: {active.item}")
        # Include stats for damage estimation
        if active.stats:
            stats = active.stats
            stat_parts = []
            for stat_name in ["atk", "def", "spa", "spd", "spe"]:
                if stat_name in stats:
                    stat_parts.append(f"{stat_name.upper()}: {stats[stat_name]}")
            if stat_parts:
                sections.append(f"  Stats: {', '.join(stat_parts)}")

    # ── Available moves ───────────────────────────────────────────
    if battle.available_moves:
        sections.append("")
        sections.append("--- AVAILABLE MOVES ---")
        for i, move in enumerate(battle.available_moves, 1):
            sections.append(f"  {i}. {_format_move(move)}")
    else:
        sections.append("")
        sections.append("--- NO MOVES AVAILABLE (must switch) ---")

    # ── Available switches ────────────────────────────────────────
    if battle.available_switches:
        sections.append("")
        sections.append("--- AVAILABLE SWITCHES ---")
        for i, pokemon in enumerate(battle.available_switches, 1):
            sections.append(
                f"  {i}. {pokemon.species} | "
                f"Type: {_format_type(pokemon)} | "
                f"HP: {_format_hp(pokemon)} | "
                f"Status: {_format_status(pokemon)}"
            )
    else:
        sections.append("")
        sections.append("--- NO SWITCHES AVAILABLE ---")

    # ── Opponent's active Pokémon ─────────────────────────────────
    opp = battle.opponent_active_pokemon
    if opp and not isinstance(opp, list):
        sections.append("")
        sections.append("--- OPPONENT'S ACTIVE POKÉMON ---")
        sections.append(f"  Name: {opp.species}")
        sections.append(f"  Type: {_format_type(opp)}")
        sections.append(f"  HP: {_format_hp(opp)}")
        sections.append(f"  Status: {_format_status(opp)}")
        sections.append(f"  Boosts: {_format_boosts(opp)}")
        if opp.ability:
            sections.append(f"  Ability: {opp.ability}")
        if opp.item:
            sections.append(f"  Item: {opp.item}")

        # Show known opponent moves (observed in battle)
        known_moves = list(opp.moves.values())
        if known_moves:
            move_names = [m.id.replace('-', ' ').title() for m in known_moves]
            sections.append(f"  Known moves: {', '.join(move_names)}")

        # Speed comparison (crucial for decision-making)
        if active and not isinstance(active, list) and active.stats and opp.base_stats:
            our_spe = active.stats.get("spe", 0)
            # Estimate opponent speed from base stats (rough)
            opp_base_spe = opp.base_stats.get("spe", 0)
            if our_spe > 0 and opp_base_spe > 0:
                if our_spe > opp_base_spe * 1.2:
                    sections.append("  Speed: You are likely FASTER")
                elif opp_base_spe > our_spe * 1.2:
                    sections.append("  Speed: Opponent is likely FASTER")
                else:
                    sections.append("  Speed: Similar speed — uncertain who moves first")

    # ── Opponent's known team ─────────────────────────────────────
    opp_team = battle.opponent_team
    if opp_team:
        sections.append("")
        sections.append("--- OPPONENT'S KNOWN TEAM ---")
        for mon_id, pokemon in opp_team.items():
            if pokemon == opp:
                continue  # Skip active, already shown
            status_str = "fainted" if pokemon.fainted else _format_hp(pokemon)
            sections.append(
                f"  - {pokemon.species} | "
                f"Type: {_format_type(pokemon)} | "
                f"HP: {status_str}"
            )

    # ── Your team (bench) ─────────────────────────────────────────
    team_mons = [
        mon for mon in battle.team.values()
        if mon != active and not mon.fainted
    ]
    if team_mons:
        sections.append("")
        sections.append("--- YOUR TEAM (bench) ---")
        for pokemon in team_mons:
            sections.append(
                f"  - {pokemon.species} | "
                f"Type: {_format_type(pokemon)} | "
                f"HP: {_format_hp(pokemon)} | "
                f"Status: {_format_status(pokemon)}"
            )

    # ── Field conditions ──────────────────────────────────────────
    field_info = []

    if battle.weather:
        for weather, turn in battle.weather.items():
            field_info.append(f"Weather: {weather.name}")

    if battle.fields:
        for field, turn in battle.fields.items():
            field_info.append(f"Terrain: {field.name}")

    if battle.side_conditions:
        for condition, val in battle.side_conditions.items():
            field_info.append(f"Your side: {condition.name}")

    if battle.opponent_side_conditions:
        for condition, val in battle.opponent_side_conditions.items():
            field_info.append(f"Opponent's side: {condition.name}")

    if field_info:
        sections.append("")
        sections.append("--- FIELD CONDITIONS ---")
        for info in field_info:
            sections.append(f"  {info}")

    # ── Special flags ─────────────────────────────────────────────
    flags = []
    if battle.can_dynamax:
        flags.append("Dynamax available")
    if battle.can_mega_evolve:
        flags.append("Mega Evolution available")
    if battle.can_z_move:
        flags.append("Z-Move available")
    if battle.can_tera:
        tera_type = battle.can_tera
        flags.append(f"Terastallization available (type: {tera_type})")
    if battle.force_switch:
        flags.append("⚠️ FORCED SWITCH — you must switch Pokémon")
    if battle.trapped:
        flags.append("⚠️ TRAPPED — cannot switch")

    if flags:
        sections.append("")
        sections.append("--- SPECIAL ---")
        for flag in flags:
            sections.append(f"  {flag}")

    return "\n".join(sections)
