"""
knowledge.py — Fetches and caches Pokémon strategy data from Smogon.

Provides game knowledge to the LLM agent:
- Random battle sets (roles, expected moves, items)
- Competitive analysis (strategy tips, set descriptions)
- Move effect descriptions

Data is cached in memory per-session to avoid redundant fetches.
"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache

import requests

logger = logging.getLogger(__name__)

# ── Data URLs ─────────────────────────────────────────────────────
RANDBATS_URL = "https://pkmn.github.io/randbats/data/gen9randombattle.json"
ANALYSES_URL = "https://data.pkmn.cc/analyses/gen9.json"


@lru_cache(maxsize=1)
def _fetch_randbats_data() -> dict:
    """Fetch and cache the random battle sets data."""
    try:
        resp = requests.get(RANDBATS_URL, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        logger.info(f"Loaded random battle data: {len(data)} Pokémon")
        return data
    except Exception as e:
        logger.warning(f"Failed to fetch randbats data: {e}")
        return {}


@lru_cache(maxsize=1)
def _fetch_analyses_data() -> dict:
    """Fetch and cache Smogon analysis data."""
    try:
        resp = requests.get(ANALYSES_URL, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        logger.info(f"Loaded Smogon analyses: {len(data)} Pokémon")
        return data
    except Exception as e:
        logger.warning(f"Failed to fetch analyses data: {e}")
        return {}


def _normalize_name(name: str) -> str:
    """Normalize Pokémon name for lookup (handle forms, hyphens, etc.)."""
    # poke-env uses lowercase IDs like "lokix", "avalugghisui"
    # Smogon uses title case like "Lokix", "Avalugg-Hisui"
    # Try common transformations
    return name.strip()


def _find_pokemon(data: dict, species: str) -> dict | None:
    """Find a Pokémon in the data dict with fuzzy matching."""
    # Direct match
    if species in data:
        return data[species]

    # Title case
    title = species.replace("-", " ").title().replace(" ", "-")
    if title in data:
        return data[title]

    # Try with spaces
    spaced = species.replace("-", " ").title()
    if spaced in data:
        return data[spaced]

    # Case-insensitive search
    lower = species.lower().replace("-", "").replace(" ", "")
    for key in data:
        if key.lower().replace("-", "").replace(" ", "") == lower:
            return data[key]

    return None


def get_pokemon_strategy(species: str) -> str | None:
    """
    Get strategy information for a Pokémon from Smogon analyses.

    Returns a brief text summary of the Pokémon's role and strategy,
    or None if not found.
    """
    analyses = _fetch_analyses_data()
    if not analyses:
        return None

    mon_data = _find_pokemon(analyses, species)
    if not mon_data:
        return None

    tips = []

    # mon_data is {format: {sets: {...}, comments: "..."}}
    for format_name, format_data in mon_data.items():
        if isinstance(format_data, dict):
            # Get set descriptions
            sets = format_data.get("sets", {})
            for set_name, set_info in sets.items():
                desc = set_info.get("description", "")
                if desc:
                    # Strip HTML tags
                    clean = re.sub(r"<[^>]+>", "", desc)
                    tips.append(f"[{format_name.upper()} - {set_name}]: {clean[:300]}")

            # Get general comments
            comments = format_data.get("comments", "")
            if comments and not sets:
                clean = re.sub(r"<[^>]+>", "", comments)
                tips.append(f"[{format_name.upper()}]: {clean[:300]}")

        if len(tips) >= 2:  # Limit to avoid prompt bloat
            break

    return "\n".join(tips) if tips else None


def get_randbats_info(species: str) -> str | None:
    """
    Get random battle set information for a Pokémon.

    Returns a text summary of roles, expected moves, items, and abilities.
    """
    data = _fetch_randbats_data()
    if not data:
        return None

    mon_data = _find_pokemon(data, species)
    if not mon_data:
        return None

    parts = []

    level = mon_data.get("level", "?")
    parts.append(f"Level: {level}")

    roles = mon_data.get("roles", {})
    for role_name, role_info in roles.items():
        moves = role_info.get("moves", [])
        items = role_info.get("items", [])
        tera = role_info.get("teraTypes", [])
        abilities = role_info.get("abilities", [])

        role_parts = [f"Role: {role_name}"]
        if moves:
            role_parts.append(f"Expected moves: {', '.join(moves)}")
        if items:
            role_parts.append(f"Items: {', '.join(items)}")
        if abilities:
            role_parts.append(f"Abilities: {', '.join(abilities)}")
        if tera:
            role_parts.append(f"Tera: {', '.join(tera)}")
        parts.append(" | ".join(role_parts))

    return "\n".join(parts) if parts else None


@lru_cache(maxsize=128)
def get_pokemon_knowledge(species: str) -> str:
    """
    Get all available knowledge about a Pokémon.

    Combines random battle data and competitive analysis into a single
    text block suitable for inclusion in the LLM prompt.
    """
    sections = []

    randbats = get_randbats_info(species)
    if randbats:
        sections.append(f"[Random Battle Data]\n{randbats}")

    strategy = get_pokemon_strategy(species)
    if strategy:
        sections.append(f"[Strategy Tips]\n{strategy}")

    if not sections:
        return ""

    return f"--- KNOWLEDGE: {species} ---\n" + "\n".join(sections)


def get_battle_knowledge(
    our_species: str,
    opponent_species: str,
) -> str:
    """
    Get relevant knowledge for both sides of a battle matchup.

    Returns a combined text block with info about both Pokémon.
    """
    parts = []

    our_info = get_pokemon_knowledge(our_species)
    if our_info:
        parts.append(our_info)

    opp_info = get_pokemon_knowledge(opponent_species)
    if opp_info:
        parts.append(opp_info)

    return "\n\n".join(parts) if parts else ""
