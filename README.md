# 🎮 Showdown Singleplayer

Play Pokémon Showdown against an AI bot — right in your browser. The bot connects to a local Pokémon Showdown server and accepts your challenges, playing autonomously using either a heuristic engine or an LLM-powered brain.

## Features

- **Human vs Bot** — challenge the bot from the Showdown UI and play a full battle
- **Heuristic Agent** — type-aware damage calculation, smart switching, no API costs
- **LLM Agent** — powered by any OpenAI-compatible API (OpenAI, DeepSeek, Ollama, etc.) for creative, adaptive play
- **Multiple formats** — random battles, OU, or any Showdown format
- **Bot vs Bot mode** — automated benchmarking and testing

## Quick Start

### 1. Prerequisites

- **Python 3.10+**
- [**uv**](https://docs.astral.sh/uv/) — Python package manager
- **Node.js 10+** and **npm**
- (Optional) An LLM API key if using the LLM agent (DeepSeek, OpenAI, etc.)

### 2. Install Python dependencies

```bash
uv sync
```

### 3. Start the local Showdown server

```bash
chmod +x scripts/start_server.sh
./scripts/start_server.sh
```

This clones the [Pokémon Showdown](https://github.com/smogon/pokemon-showdown) server, installs it, and starts it on port 8000 with `--no-security` (required for bot connections).

### 4. Start the bot

```bash
# Heuristic agent (no API key needed)
uv run python -m src.main --agent heuristic

# LLM agent (requires API key in .env)
cp .env.example .env  # edit with your API key
uv run python -m src.main --agent llm
```

### 5. Play!

1. Open **http://localhost:8000** in your browser
2. Pick any username and click **"Choose name"**
3. Click **"Find a user"** → search for **"ShowdownBot"**
4. Click **"Challenge"** → select the battle format (default: `gen9randombattle`)
5. The bot auto-accepts and plays against you!

## Usage

```
uv run python -m src.main [OPTIONS]

Options:
  --mode {human,botmatch}   human (default): you vs bot. botmatch: bot vs bot.
  --agent {random,heuristic,llm}   Bot agent type (default: heuristic)
  --format FORMAT           Battle format (default: gen9randombattle)
  --battles N               Number of battles (default: 1)
  --bot-name NAME           Bot's username (default: ShowdownBot)
  --team PATH               Path to a team file (Showdown paste format)
  --verbose                 Show detailed logs and LLM prompts/responses

  # botmatch mode only:
  --opponent {random,max_damage,heuristic}   Opponent type (default: random)
  --opponent-team PATH      Path to opponent's team file
```

### Examples

```bash
# Play against the heuristic bot
uv run python -m src.main

# Play 3 games against the LLM bot with verbose logging
uv run python -m src.main --agent llm --battles 3 --verbose

# Use a custom team in OU format
uv run python -m src.main --agent heuristic --format gen9ou --team src/teams/gen9ou_sample.txt

# Bot vs bot benchmarking (heuristic vs random, 20 battles)
uv run python -m src.main --mode botmatch --agent heuristic --opponent random --battles 20
```

## Architecture

```
src/
├── main.py                  # CLI entry point
├── agent/
│   ├── __init__.py
│   ├── battle_state.py      # Serializes Battle → text for LLM
│   ├── prompts.py           # System prompt & strategy guidelines
│   ├── llm_player.py        # LLM-powered Player subclass
│   └── heuristic_player.py  # Rule-based Player subclass
└── teams/
    └── gen9ou_sample.txt    # Sample OU team

scripts/
├── start_server.sh          # Clone & start Showdown server
└── stop_server.sh           # Stop the server
```

## How It Works

1. **poke-env** connects to the Showdown server via WebSocket and handles all protocol details
2. When the human challenges the bot, poke-env receives the battle state each turn
3. The agent (heuristic or LLM) analyzes the state and picks the best move or switch
4. poke-env sends the decision back to the server — the human sees it play out in real time

### LLM Agent Flow

```
Battle State → serialize → Text Prompt → LLM API → "ACTION: MOVE 2" → BattleOrder
```

The LLM receives a structured summary of:
- Your active Pokémon (HP, type, moves, status)
- Opponent's Pokémon (known info)
- Available moves and switches
- Field conditions (weather, hazards, terrain)
- Special flags (Tera, Dynamax, forced switch)

## Configuration

Copy `.env.example` to `.env` and configure your LLM provider:

```env
# DeepSeek
LLM_API_KEY=sk-your-deepseek-key
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat

# OpenAI
# LLM_API_KEY=sk-your-openai-key
# LLM_MODEL=gpt-4o

# Local (Ollama)
# LLM_API_KEY=ollama
# LLM_BASE_URL=http://localhost:11434/v1
# LLM_MODEL=llama3
```

The bot uses the OpenAI-compatible client, so any provider with a compatible API works — just set `LLM_BASE_URL`.

## License

MIT
