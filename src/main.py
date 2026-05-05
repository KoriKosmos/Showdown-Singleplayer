"""
main.py — CLI entry point for the Showdown Singleplayer bot.

Supports two modes:
  - human:  Bot connects to Showdown and waits for YOU to challenge it.
            Open localhost:8000 in your browser and battle the bot.
  - botmatch: Two bots fight each other (for testing/benchmarking).

Usage:
    # Play against the bot yourself (open localhost:8000 in browser)
    python -m src.main --agent heuristic

    # Play against the LLM-powered bot
    python -m src.main --agent llm --verbose

    # Bot vs bot (testing)
    python -m src.main --mode botmatch --agent heuristic --opponent random --battles 5
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from poke_env.player import RandomPlayer
from poke_env import ServerConfiguration, AccountConfiguration

load_dotenv()

# ── Logging setup ─────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("showdown-bot")


def _build_server_config(ws_url: str) -> ServerConfiguration:
    """Build a ServerConfiguration from a WebSocket URL."""
    base = ws_url.replace("ws://", "http://").replace("wss://", "https://")
    base = base.split("/showdown")[0]
    action_url = f"{base}/action.php?"
    return ServerConfiguration(ws_url, action_url)


def _create_player(
    agent_type: str,
    name: str,
    battle_format: str,
    server_config: ServerConfiguration,
    team: str | None = None,
    verbose: bool = False,
):
    """Factory function to create a player of the specified type."""
    account = AccountConfiguration(name, None)
    common_kwargs = {
        "account_configuration": account,
        "server_configuration": server_config,
        "battle_format": battle_format,
        "max_concurrent_battles": 1,
    }
    if team:
        common_kwargs["team"] = team

    if agent_type == "random":
        return RandomPlayer(**common_kwargs)

    elif agent_type == "max_damage":
        from poke_env.player.baselines import MaxBasePowerPlayer
        return MaxBasePowerPlayer(**common_kwargs)

    elif agent_type == "heuristic":
        from src.agent.heuristic_player import HeuristicPlayer
        return HeuristicPlayer(**common_kwargs)

    elif agent_type == "llm":
        from src.agent.llm_player import LLMPlayer
        return LLMPlayer(verbose=verbose, **common_kwargs)

    else:
        raise ValueError(f"Unknown agent type: {agent_type}")


def _load_team(team_path: str | None) -> str | None:
    """Load a team from a file path, or return None for random teams."""
    if team_path is None:
        return None
    path = Path(team_path)
    if not path.exists():
        logger.error(f"Team file not found: {team_path}")
        sys.exit(1)
    return path.read_text()


# ── Human mode: you play against the bot ──────────────────────────

async def run_human_mode(args: argparse.Namespace) -> None:
    """
    Start the bot and wait for the human to challenge it via the browser.

    The human opens localhost:8000, picks a username, and challenges
    the bot's username. The bot accepts and plays autonomously.
    """
    ws_url = args.server_url
    server_config = _build_server_config(ws_url)
    agent_team = _load_team(args.team)
    bot_name = args.bot_name

    agent = _create_player(
        args.agent, bot_name, args.format, server_config,
        team=agent_team, verbose=args.verbose,
    )

    port = ws_url.split(":")[2].split("/")[0] if ":" in ws_url else "8000"

    logger.info("")
    logger.info("=" * 55)
    logger.info("🎮  SHOWDOWN SINGLEPLAYER — HUMAN vs BOT")
    logger.info("=" * 55)
    logger.info(f"  Bot name:   {bot_name}")
    logger.info(f"  Agent:      {args.agent}")
    logger.info(f"  Format:     {args.format}")
    logger.info("")
    logger.info(f"  👉 Open http://localhost:{port} in your browser")
    logger.info(f"  👉 Pick any username and click 'Choose name'")
    logger.info(f"  👉 Click 'Find a user' → search '{bot_name}'")
    logger.info(f"  👉 Click 'Challenge' → pick '{args.format}'")
    logger.info(f"  👉 The bot will auto-accept and play against you!")
    logger.info("")
    logger.info(f"  Waiting for {args.battles} challenge(s)...")
    logger.info(f"  Press Ctrl+C to stop.")
    logger.info("=" * 55)
    logger.info("")

    try:
        await agent.accept_challenges(None, args.battles)

        wins = agent.n_won_battles
        total = agent.n_finished_battles
        losses = total - wins
        logger.info(f"\n{'='*40}")
        logger.info(f"📊 RESULTS — {total} battle(s)")
        logger.info(f"   Bot wins:   {wins}")
        logger.info(f"   Bot losses: {losses}")
        logger.info(f"{'='*40}")
    except KeyboardInterrupt:
        logger.info("\n🛑 Shutting down...")
    finally:
        try:
            await agent.ps_client.stop_listening()
        except Exception:
            pass


# ── Bot match mode: bot vs bot ────────────────────────────────────

async def run_botmatch_mode(args: argparse.Namespace) -> None:
    """Run automated bot-vs-bot battles for testing and benchmarking."""
    ws_url = args.server_url
    server_config = _build_server_config(ws_url)

    agent_team = _load_team(args.team)
    opponent_team = _load_team(args.opponent_team)

    logger.info(f"🤖 Bot match: {args.agent} vs {args.opponent}")
    logger.info(f"   Format:  {args.format}")
    logger.info(f"   Battles: {args.battles}")

    agent = _create_player(
        args.agent, "AgentBot", args.format, server_config,
        team=agent_team, verbose=args.verbose,
    )
    opponent = _create_player(
        args.opponent, "OpponentBot", args.format, server_config,
        team=opponent_team,
    )

    logger.info(f"\n⚔️  Starting {args.battles} battle(s)...\n")

    try:
        await agent.battle_against(opponent, n_battles=args.battles)
    finally:
        try:
            await agent.ps_client.stop_listening()
        except Exception:
            pass
        try:
            await opponent.ps_client.stop_listening()
        except Exception:
            pass

    wins = agent.n_won_battles
    total = agent.n_finished_battles
    losses = total - wins

    logger.info(f"\n{'='*40}")
    logger.info(f"📊 RESULTS")
    logger.info(f"   Total:       {total}")
    logger.info(f"   Agent wins:  {wins}")
    logger.info(f"   Agent losses:{losses}")
    if total > 0:
        logger.info(f"   Win rate:    {wins/total*100:.1f}%")
    logger.info(f"{'='*40}")


def cli_main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="🎮 Showdown Singleplayer — play Pokémon Showdown against an AI bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Play against the heuristic bot (open localhost:8000 in browser)
  python -m src.main --agent heuristic

  # Play against the LLM bot with verbose output
  python -m src.main --agent llm --verbose

  # Bot vs bot testing
  python -m src.main --mode botmatch --agent heuristic --opponent random --battles 10
        """,
    )

    parser.add_argument(
        "--mode", type=str, default="human",
        choices=["human", "botmatch"],
        help="human: you play vs bot in browser (default). botmatch: bot vs bot.",
    )
    parser.add_argument(
        "--agent", type=str, default="heuristic",
        choices=["random", "heuristic", "llm"],
        help="Bot agent type (default: heuristic)",
    )
    parser.add_argument(
        "--opponent", type=str, default="random",
        choices=["random", "max_damage", "heuristic"],
        help="Opponent type for botmatch mode (default: random)",
    )
    parser.add_argument(
        "--format", type=str, default="gen9randombattle",
        help="Battle format (default: gen9randombattle)",
    )
    parser.add_argument(
        "--battles", type=int, default=1,
        help="Number of battles (default: 1)",
    )
    parser.add_argument(
        "--bot-name", type=str, default="ShowdownBot",
        help="Bot's username on the server (default: ShowdownBot)",
    )
    parser.add_argument(
        "--server-url", type=str,
        default=os.getenv(
            "SHOWDOWN_WS_URL", "ws://localhost:8000/showdown/websocket"
        ),
        help="Showdown WebSocket URL",
    )
    parser.add_argument(
        "--team", type=str, default=None,
        help="Path to agent's team file (Showdown paste format)",
    )
    parser.add_argument(
        "--opponent-team", type=str, default=None,
        help="Path to opponent's team file (botmatch mode only)",
    )
    parser.add_argument(
        "--verbose", action="store_true",
        help="Show LLM prompts/responses and detailed battle info",
    )

    args = parser.parse_args()

    if args.mode == "human":
        asyncio.run(run_human_mode(args))
    else:
        asyncio.run(run_botmatch_mode(args))


if __name__ == "__main__":
    cli_main()
