"""
llm_player.py — LLM-powered Pokémon Showdown player.

Subclasses poke-env's Player to use an LLM as the decision-making brain.
Supports any OpenAI-compatible API (OpenAI, DeepSeek, Ollama, etc.) via
the base_url parameter or LLM_BASE_URL env var.

Features:
- Dynamic turn history based on model context window
- Smogon knowledge integration (random battle sets, strategy tips)
- Robust response parsing (handles <think> tags, multiple formats)
"""

from __future__ import annotations

import logging
import os
import re

from dotenv import load_dotenv
from openai import OpenAI

from poke_env.player import Player
from poke_env.battle import AbstractBattle
from poke_env.player.battle_order import BattleOrder

from src.agent.battle_state import serialize_battle
from src.agent.prompts import SYSTEM_PROMPT, build_turn_prompt
from src.agent.knowledge import get_battle_knowledge

load_dotenv()
logger = logging.getLogger(__name__)

# Model context window sizes (approx tokens) and recommended history turns.
# Larger context = more turns of history = better continuity.
MODEL_PROFILES = {
    # DeepSeek
    "deepseek-reasoner": {"context": 64000, "history_turns": 8, "max_tokens": 1200},
    "deepseek-chat":     {"context": 64000, "history_turns": 6, "max_tokens": 800},
    # OpenAI
    "gpt-4o":            {"context": 128000, "history_turns": 10, "max_tokens": 800},
    "gpt-4o-mini":       {"context": 128000, "history_turns": 10, "max_tokens": 600},
    "gpt-4.1":           {"context": 1000000, "history_turns": 15, "max_tokens": 800},
    "gpt-4.1-mini":      {"context": 1000000, "history_turns": 15, "max_tokens": 600},
    "gpt-4-turbo":       {"context": 128000, "history_turns": 10, "max_tokens": 800},
    "o1":                {"context": 200000, "history_turns": 12, "max_tokens": 1200},
    "o3":                {"context": 200000, "history_turns": 12, "max_tokens": 1200},
    "o3-mini":           {"context": 200000, "history_turns": 12, "max_tokens": 800},
    "o4-mini":           {"context": 200000, "history_turns": 12, "max_tokens": 800},
    # Anthropic (via compatible API)
    "claude-sonnet":     {"context": 200000, "history_turns": 12, "max_tokens": 800},
    "claude-opus":       {"context": 200000, "history_turns": 12, "max_tokens": 1000},
    # Local / small models
    "llama3":            {"context": 8000,  "history_turns": 2, "max_tokens": 400},
    "llama3.1":          {"context": 128000, "history_turns": 8, "max_tokens": 600},
    "mistral":           {"context": 32000, "history_turns": 4, "max_tokens": 400},
    "gemma2":            {"context": 8000,  "history_turns": 2, "max_tokens": 400},
}

# Default for unknown models
DEFAULT_PROFILE = {"context": 32000, "history_turns": 4, "max_tokens": 600}


def _get_model_profile(model: str) -> dict:
    """Get the profile for a model, with fuzzy matching."""
    # Exact match
    if model in MODEL_PROFILES:
        return MODEL_PROFILES[model]
    # Partial match (e.g. "gpt-4o-2024-05-13" matches "gpt-4o")
    for key, profile in MODEL_PROFILES.items():
        if model.startswith(key):
            return profile
    return DEFAULT_PROFILE


class LLMPlayer(Player):
    """An agentic player powered by an LLM. Falls back to random on failure."""

    def __init__(self, model=None, api_key=None, base_url=None, temperature=0.3, verbose=False, **kw):
        super().__init__(**kw)

        # Resolve base URL (supports DeepSeek, Ollama, Together, etc.)
        self._base_url = base_url or os.getenv("LLM_BASE_URL")

        # Pick a sensible default model based on the provider
        if model:
            self._model = model
        elif os.getenv("LLM_MODEL"):
            self._model = os.getenv("LLM_MODEL")
        elif self._base_url and "deepseek" in self._base_url:
            self._model = "deepseek-chat"
        else:
            self._model = "gpt-4o"

        self._temperature = temperature
        self._verbose = verbose

        # Model-specific settings
        self._profile = _get_model_profile(self._model)
        self._history_turns = self._profile["history_turns"]
        self._max_tokens = self._profile["max_tokens"]

        # The OpenAI client works with any compatible API via base_url
        client_kwargs = {"api_key": api_key or os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")}
        if self._base_url:
            client_kwargs["base_url"] = self._base_url
        self._client = OpenAI(**client_kwargs)

        self._turn_history: list[dict] = []

        if self._verbose:
            provider = self._base_url or "OpenAI"
            logger.info(
                f"LLM config: provider={provider}, model={self._model}, "
                f"history_turns={self._history_turns}, max_tokens={self._max_tokens}"
            )

    def choose_move(self, battle: AbstractBattle) -> BattleOrder:
        state_text = serialize_battle(battle)

        # Fetch Smogon knowledge for active Pokémon
        knowledge_text = ""
        try:
            our_species = battle.active_pokemon.species if battle.active_pokemon else ""
            opp_species = (
                battle.opponent_active_pokemon.species
                if battle.opponent_active_pokemon
                else ""
            )
            if our_species or opp_species:
                knowledge_text = get_battle_knowledge(our_species, opp_species)
        except Exception as e:
            logger.debug(f"Knowledge fetch failed: {e}")

        user_prompt = build_turn_prompt(
            state_text,
            force_switch=battle.force_switch,
            knowledge_text=knowledge_text,
        )

        if self._verbose:
            logger.info(f"\nTurn {battle.turn} prompt:\n{user_prompt}")

        # Build messages with dynamic history depth
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        for entry in self._turn_history[-self._history_turns:]:
            messages.append({"role": "user", "content": entry["prompt"]})
            messages.append({"role": "assistant", "content": entry["response"]})
        messages.append({"role": "user", "content": user_prompt})

        try:
            resp = self._client.chat.completions.create(
                model=self._model, messages=messages,
                temperature=self._temperature, max_tokens=self._max_tokens,
            )
            choice = resp.choices[0]
            llm_output = (choice.message.content or "").strip()

            # DeepSeek Reasoner puts reasoning in a separate field
            reasoning = getattr(choice.message, "reasoning_content", None)
            if reasoning and self._verbose:
                logger.info(f"LLM reasoning:\n{reasoning}")

            if self._verbose:
                logger.info(f"LLM response:\n{llm_output}")

            # Combine reasoning + content for parsing (action might be in either)
            full_output = llm_output
            if reasoning and not llm_output:
                full_output = reasoning

            self._turn_history.append({"prompt": user_prompt, "response": llm_output or "(reasoning only)"})
            order = self._parse_action(full_output, battle)
            if order is not None:
                return order
            logger.warning(
                f"Turn {battle.turn}: couldn't parse LLM response, using random. "
                f"Response: {full_output[:200]}"
            )
        except Exception as e:
            logger.error(f"Turn {battle.turn}: LLM call failed: {e}")

        return self.choose_random_move(battle)

    def _parse_action(self, llm_output: str, battle: AbstractBattle) -> BattleOrder | None:
        # Strip <think>...</think> tags (DeepSeek Reasoner)
        cleaned = re.sub(r"<think>.*?</think>", "", llm_output, flags=re.DOTALL).strip()

        # Try multiple patterns in order of specificity
        patterns = [
            r"ACTION:\s*(MOVE|SWITCH)\s+(\d+)",      # ACTION: MOVE 2
            r"\*\*ACTION:\s*(MOVE|SWITCH)\s+(\d+)",   # **ACTION: MOVE 2
            r"\*\*ACTION\*\*:\s*(MOVE|SWITCH)\s+(\d+)", # **ACTION**: MOVE 2
            r"(MOVE|SWITCH)\s+(\d+)\s*$",             # MOVE 2 (at end of text)
            r"(?:use|choose|go with|pick)\s+(MOVE|SWITCH)\s+(\d+)",  # "use MOVE 2"
        ]

        match = None
        for pattern in patterns:
            match = re.search(pattern, cleaned, re.IGNORECASE | re.MULTILINE)
            if match:
                break

        if not match:
            # Last resort: look for just "move N" or "switch N" anywhere
            match = re.search(r"\b(move|switch)\s+(\d+)\b", cleaned, re.IGNORECASE)

        if not match:
            return None

        action_type = match.group(1).upper()
        action_num = int(match.group(2))

        if action_type == "MOVE":
            if battle.force_switch:
                return None
            if 1 <= action_num <= len(battle.available_moves):
                return self.create_order(battle.available_moves[action_num - 1])
            return None
        elif action_type == "SWITCH":
            if battle.trapped:
                return None
            if 1 <= action_num <= len(battle.available_switches):
                return self.create_order(battle.available_switches[action_num - 1])
            return None
        return None

    def _battle_finished_callback(self, battle: AbstractBattle) -> None:
        self._turn_history.clear()
        super()._battle_finished_callback(battle)
