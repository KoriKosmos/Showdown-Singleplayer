"""
llm_player.py — LLM-powered Pokémon Showdown player.

Subclasses poke-env's Player to use an LLM as the decision-making brain.
Supports any OpenAI-compatible API (OpenAI, DeepSeek, Ollama, etc.) via
the base_url parameter or LLM_BASE_URL env var.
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

load_dotenv()
logger = logging.getLogger(__name__)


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

        # The OpenAI client works with any compatible API via base_url
        client_kwargs = {"api_key": api_key or os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")}
        if self._base_url:
            client_kwargs["base_url"] = self._base_url
        self._client = OpenAI(**client_kwargs)

        self._turn_history: list[dict] = []

        if self._verbose:
            provider = self._base_url or "OpenAI"
            logger.info(f"LLM provider: {provider}, model: {self._model}")

    def choose_move(self, battle: AbstractBattle) -> BattleOrder:
        state_text = serialize_battle(battle)
        user_prompt = build_turn_prompt(state_text, force_switch=battle.force_switch)

        if self._verbose:
            logger.info(f"\nTurn {battle.turn} prompt:\n{user_prompt}")

        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        for entry in self._turn_history[-3:]:
            messages.append({"role": "user", "content": entry["prompt"]})
            messages.append({"role": "assistant", "content": entry["response"]})
        messages.append({"role": "user", "content": user_prompt})

        try:
            resp = self._client.chat.completions.create(
                model=self._model, messages=messages,
                temperature=self._temperature, max_tokens=300,
            )
            llm_output = resp.choices[0].message.content.strip()
            if self._verbose:
                logger.info(f"LLM response:\n{llm_output}")

            self._turn_history.append({"prompt": user_prompt, "response": llm_output})
            order = self._parse_action(llm_output, battle)
            if order is not None:
                return order
            logger.warning(f"Turn {battle.turn}: couldn't parse LLM response, using random")
        except Exception as e:
            logger.error(f"Turn {battle.turn}: LLM call failed: {e}")

        return self.choose_random_move(battle)

    def _parse_action(self, llm_output: str, battle: AbstractBattle) -> BattleOrder | None:
        match = re.search(r"ACTION:\s*(MOVE|SWITCH)\s+(\d+)", llm_output, re.IGNORECASE)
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
