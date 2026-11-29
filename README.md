# Warhammer Army Builder & Battle Simulator

A simple Flask warhammer fantasy army builder and battle simulator.

Build two armies by hand or with a local AI agent, then watch a deterministic battle. The same two armies always produce the same result. Armies, units, and spells are stored as local JSON. There is no database.

This is an educational project. It is not affiliated with Games Workshop, and it does not reproduce official rules or artwork.

## Features

- Four factions, forty units, and twelve spells
- Shared points budget, one mage, and an optional faction spell
- Manual army editing and local AI generation
- AI optimization with at most three battle simulations
- Deterministic group combat with lines, traits, and spells
- Round playback with pause, resume, next round, and skip
- All game data stays in local JSON — no database

## Requirements

- Python 3.10+ (tested with 3.13)
- [Ollama](https://ollama.com/download) for AI generation, optimization, and battle narration
- Virtual environment recommended (`.venv`)

Manual army building and battles work without Ollama.

## Setup

```text
pip install -r requirements.txt
```

Pull a local tool-calling model if you want the AI features:

```text
ollama pull qwen3:8b
```

Copy `.env.example` to `.env` when you want to change the model or the limits. The application uses default values if `.env` is missing.

## Run

```text
python app.py
```

Open http://127.0.0.1:5000 in your browser.

## How to use

1. Set the shared points budget.
2. Choose a faction for Army A and Army B.
3. Enter unit quantities, and optionally a spell and strategy instructions.
4. Use **AI Generate Army** to fill an army, or **AI Optimize Army** after permitting that side to view the opponent.
5. Choose **Start Battle**.
6. Use Pause, Resume, Next Round, or Skip to Results. Return to Army Builder keeps the armies you built.

## Example Run

Start the application:

```text
python app.py
```

Open http://127.0.0.1:5000 in your browser.

Give Army A some Empire Swordsmen, give Army B some Greenskin Goblins, and click **Start Battle**.

## Example API Request

```text
GET http://127.0.0.1:5000/api/factions
```

## Example API Response

```json
{
  "factions": [
    "The Empire",
    "High Elves",
    "Warriors of Chaos",
    "Greenskins"
  ]
}
```

## Tests

```text
python -m pytest
```

These tests do not call Ollama.

## Environment Variables

Ollama does not require an API key. The AI features use a model that is already installed locally.

The following optional environment variables can be used:

- `PORT` – Web server port. Default `5000`.
- `OLLAMA_HOST` – Ollama address. Default `http://localhost:11434`.
- `OLLAMA_MODEL` – Local model name. `.env.example` uses `qwen3:8b`.
- `OLLAMA_NUM_CTX` – Context length passed to Ollama. Default `16384`.
- `OLLAMA_TIMEOUT_SECONDS` – Request timeout. Default `120`.
- `OLLAMA_RETRIES` – Extra attempts after a failed model request. Default `2`.
- `OLLAMA_NUM_PREDICT` – Maximum tokens in one reply. Unset by default.
- `AGENT_MAX_STEPS` – Maximum agent steps. Default `20`.
- `MAX_OPTIMIZATION_SIMULATIONS` – Simulation cap for optimization. Default `3`.
- `MAX_BATTLE_ROUNDS` – Round cap for one battle. Default `500`.

The application uses default values if these variables are not configured.
