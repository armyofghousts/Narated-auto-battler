# Warhammer Army Builder & Battle Simulator

A Python application for building and simulating armies inspired by Warhammer Fantasy. Army lists can be entered by hand or produced by a local tool-calling agent. Combat is a deterministic group simulation: the same two armies always produce the same result.

This is an educational project. It is not affiliated with Games Workshop, and it does not reproduce official rules or artwork.

## University assignment requirements

The project is built to demonstrate:

- A tool-calling AI agent with an explicit loop. The model chooses each tool call. There is no hardcoded tool sequence presented as the agent.
- Structured outputs validated with Pydantic.
- Six callable tools.
- Error handling, replanning, and clean termination, including a default limit of 20 agent steps.
- Traces of real agent runs. Generate them with the command in [Agent traces](#agent-traces). Automated tests use a scripted model and do not require Ollama.
- Manual army building and battle simulation that work when Ollama is unavailable. AI generation, optimization, and narration report a clear error or fall back to a deterministic summary.

## Features

- Four factions, forty units, and twelve spells, loaded from JSON.
- Shared points budget, one mage, and an optional faction spell.
- Group health, simultaneous attacks, battle lines, traits, and automatic spellcasting.
- AI army builder and an optimizer that may run at most five battle simulations.
- Round-by-round playback with pause, resume, next round, skip, and playback speed. The battle page opens as soon as the simulation finishes. AI narration is requested once, in the background, and can only add commentary to the recorded rounds.

## Technology stack

- Python, Flask, HTML, CSS, and vanilla JavaScript
- JSON game data
- Pydantic
- Ollama for local inference, default model `qwen3:4b`
- pytest
- Environment variables

The application does not use a database, a paid AI API, a frontend framework, terrain, individual soldiers, random numbers, or battle animations.

## Project structure

```text
app.py                      Flask routes
config.py                   Environment settings
serialization.py            JSON conversion
agent/                      Ollama client, tool loop, builder, optimizer, narrator
simulation/                 Deterministic battle rules
models/                     Pydantic models
data/                       Units, spells, and combat modifiers
templates/                  Setup, army builder, and battle results
static/                     CSS, JavaScript, and image placeholders
tests/                      Simulator, agent, and API tests
scripts/generate_traces.py  Real Ollama trace generator
traces/                     Successful agent traces, after generation
```

## Installation

Install [Python 3.11+](https://www.python.org/downloads/) and [Ollama](https://ollama.com/download). From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
ollama pull qwen3:4b
.\.venv\Scripts\python.exe app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

Optional environment values:

- `PORT` defaults to `5000`.
- `OLLAMA_TIMEOUT_SECONDS` defaults to `120`. On a CPU-only machine, `300` gives the model more time.
- `OLLAMA_RETRIES` defaults to `2`.
- `OLLAMA_NUM_CTX` defaults to `16384` and is passed to Ollama as `num_ctx`.
- `OLLAMA_NUM_PREDICT` limits how many tokens the model may write. Leave it unset unless replies are too long.

`.env` is not committed. The defaults in `.env.example` are:

```env
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=qwen3:4b
OLLAMA_NUM_CTX=16384
AGENT_MAX_STEPS=20
MAX_OPTIMIZATION_SIMULATIONS=5
MAX_BATTLE_ROUNDS=500
```

Change `OLLAMA_MODEL` to use another local model that supports tool calling. The model must already be pulled in Ollama.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

These tests do not call Ollama. To check that the configured model can request a tool:

```powershell
.\.venv\Scripts\python.exe -m pytest -m integration -o addopts=
```

That test is skipped when Ollama or the configured model is unavailable.

## Agent traces

Traces are written only after a real model run finishes successfully. Do not create them by hand.

```powershell
$env:OLLAMA_TIMEOUT_SECONDS = "300"
$env:OLLAMA_RETRIES = "1"
.\.venv\Scripts\python.exe -u scripts\generate_traces.py
```

The script asks the model to build an Empire army on a budget of 200 points, then to optimize that army against ten Goblins. Successful runs are saved as:

- `traces/army_builder_success.json`
- `traces/army_optimizer_success.json`

Each file records the task, model, input, step numbers, tool names, arguments, tool results, validation errors, the final output, and the termination reason. Hidden reasoning is not stored. If Ollama is down or the model never returns a valid result, the script prints the error and does not write a trace.

`qwen3:4b` can call tools. On a CPU-only machine a full builder turn may take longer than five minutes, so raise `OLLAMA_TIMEOUT_SECONDS` before running the script. The repository does not contain those JSON files until a run finishes successfully.

## Example army-building prompts

Use these in the strategy box on the army builder:

```text
Build a defensive army with strong infantry and artillery.
```

```text
Create a fast cavalry-focused army.
```

The agent may inspect units, spells, costs, and validation. It cannot invent unit or spell ids, exceed the budget, change the selected faction, or add a second mage.

## Example optimization workflow

1. Create both armies and make sure both are valid.
2. Check **Permit AI to view the opposing army** on the army you want to change.
3. Choose **AI Optimize Army**.
4. Review the candidate results. Accept, reject, or edit the army afterward.
5. Choose **Start Battle**. That battle uses the armies currently in the form. It is a new simulation, separate from the optimizer's trials.

The optimizer may change quantities, add or remove unit types, and change the spell. It cannot change the faction, the enemy army, or the budget. Python allows at most five successful simulations and then ranks the candidates itself.

## Explicit agent loop

Each model response counts as one step. The loop stops at `AGENT_MAX_STEPS` (20 by default).

1. Send the conversation and the six tool definitions to Ollama.
2. If the model requests tools, validate the arguments, run the tools, append the results, and continue.
3. Unknown tools, malformed arguments, and tool failures are returned to the model so it can try again.
4. If the model returns a final answer, validate it with Pydantic and the army rules. Invalid output is sent back with the errors.
5. Stop with an error if the step limit is reached. During optimization, candidates that were already simulated are still ranked.

Budgets, the one-mage rule, the enemy lock, and the five-simulation cap are enforced in Python. Prompt text is not the only control.

## Tools

| Tool | Purpose |
|---|---|
| `get_units` | Units for one faction, including ids, cost, statistics, traits, and line. |
| `get_spells` | The three spells of one faction and their effects. |
| `get_combat_modifiers` | Damage formula, targeting, traits, and special-ability notes. |
| `calculate_army_cost` | Total points, budget, remaining points, and whether the budget is exceeded. |
| `validate_army` | Faction, unit ids, quantities, budget, mage limit, and spell selection. |
| `simulate_battle` | Deterministic Python battle. The model does not calculate the combat. |

## Deterministic battle simulator

Each unit entry is one group with shared health. Starting health is count times health per model. The surviving count is the health divided by health per model, rounded up. A group at zero health has no survivors. Damage uses decimals and is stored at eight decimal places so casualty thresholds stay stable. Displayed numbers and unit counts are the only rounded results.

Normal damage is `max(1, Attack - Effective Defense) × attacker count × target share × modifiers`. A unit with zero attack deals no normal damage. The minimum of 1 is applied before percentage modifiers, so the final damage can be below 1. Direct magical damage ignores defense and every combat modifier.

Target share is the target group's current health divided by the total current health of the eligible groups. Both armies attack from the same snapshot, and damage is applied at the same time.

Lines advance when the front line is empty, before the first round and after each round. Units keep their abilities. Lothern Sea Guard fight as ranged infantry in line 2 or 3 and as spear infantry in line 1, once per round. Cavalry flank when twice the friendly cavalry count is greater than the enemy front-line count. Artillery attacks lines 1 and 2. Flying units attack lines 2 and 3, or line 1 when both rear lines are empty.

A battle ends when one army is destroyed, both are destroyed in the same round, neither army can damage or change the battle, or 500 rounds pass. The last case is inconclusive. Winning armies are Decisive at 55% or more of their original points, Close from 20% up to 55%, and Pyrrhic below 20%. Summoned units are excluded from that value.

Resolution choices used where the rules need a stable order:

- Phoenix damage is applied to bodies that still have rebirth first. Excess damage continues into the reborn bodies. Healing does not restore a used rebirth.
- Summoned Chaos Warhounds absorb damage before purchased Warhounds. Victory value counts only purchased survivors.
- Foot of Gork breaks ties by the lowest line number, then by unit id. Flame Storm breaks equal line health by choosing the frontmost line.
- If no candidate wins, a draw ranks above an inconclusive result, and an inconclusive result ranks above a defeat. Within that group, the army that destroyed more of the enemy's original value ranks higher.

## Known limitations

- No terrain, individual soldiers, random hit rolls, or battle animations.
- Unit and faction images are placeholders. The `image` field is supported and is currently null.
- The web form accepts a budget from 1 to 1,000,000 points. This is a technical limit.
- A small model may need several corrections before it returns a legal army, and it can stop at the step limit.
- If narration fails or is still running, playback continues from the recorded rounds. The tactical assessment then stays with the deterministic summary.
- AI commentary is checked against the recorded factions, units, numbers, and outcome. A made-up name that is not in the unit catalog can still appear in commentary, but it cannot change the recorded rounds.
- The Flask server is a single local process. There are no accounts or saved campaigns.
- Statistics are the initial values in `data/units.json`. They are not rebalanced automatically.
