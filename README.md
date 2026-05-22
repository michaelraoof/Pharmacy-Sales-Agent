# TJM Labs — Inbound Pharmacy Sales Agent

Text-based simulation of an AI-powered inbound sales agent for pharmacies calling TJM Labs.

## Setup

```bash
cp .env.example .env
# Add your OPENROUTER_API_KEY to .env

uv sync
```

## Run

```bash
uv run python main.py
```

To test different call scenarios, edit `MOCK_CALLER_PHONE` at the top of `main.py`:

| Phone | Scenario |
|---|---|
| `+1-555-123-4567` | Known pharmacy (HealthFirst Pharmacy, NY) |
| `+1-555-987-6543` | Known pharmacy (QuickMeds Rx, LA) |
| `+1-000-000-0000` | Unknown caller — agent collects info |

Type `bye` or `quit` to end the call.

## Project Structure

```
main.py              # Entry point — pharmacy lookup, LLM agent, mock tools, CLI loop
DESIGN.md            # System design document
WRITTEN_ANSWERS.md   # Written interview answers
.env.example         # Environment variable template
```

All logic lives in a single `main.py` for simplicity. The four concerns are clearly separated by section comments:

- **Pharmacy API** — fetches and normalizes the mock pharmacy data
- **Follow-Up Tools** — mock `send_followup_email` and `schedule_callback`
- **LLM Agent** — `ConversationAgent` class, system prompts, multi-turn history
- **Entry Point** — `run_call()` CLI loop

## Environment Variables

| Variable | Description |
|---|---|
| `OPENROUTER_API_KEY` | API key from [openrouter.ai](https://openrouter.ai) |

## Notes

- Uses `anthropic/claude-haiku-4-5` via OpenRouter (low latency, cost-effective)
- Pharmacy lookup hits `https://67e14fb758cc6bf785254550.mockapi.io/pharmacies`
- Follow-up tools are mocked — they print to console instead of sending real emails or scheduling real calls
