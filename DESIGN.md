# Design Document: Inbound Pharmacy Sales Agent
**TJM Labs — Take-Home Design Doc**

---

## 1. Overview & Goal

Pharmacies discover TJM Labs via our website and call an inbound phone number. Today that call goes nowhere useful. The goal is to replace that dead-end with an AI-powered sales agent that:

1. Identifies the calling pharmacy automatically using caller ID
2. Conducts a personalized, context-aware sales conversation
3. Captures interest and triggers a follow-up (email or callback)

The system must handle both recognized and unrecognized callers gracefully, never fabricate information, and deflect cleanly when a question is out of scope.

---

## 2. Assumptions

| Assumption | Rationale |
|---|---|
| Calls arrive via Twilio or a similar PSTN provider | Standard for programmable telephony |
| Caller's phone number is available at call start via caller ID | Twilio provides this in the webhook payload |
| A pharmacy CRM/database exists (mocked here as a REST API) | Without persistent identity, personalization is impossible |
| Text-based simulation is a valid proxy for voice | STT/TTS are swap-in layers; the core agent logic is identical |
| LLM responses stay in-domain if the system prompt is tight | A fixed safe-reply fallback covers edge cases |

---

## 3. Conversation Flow

```
CALL START
    │
    ▼
Lookup phone in pharmacy DB
    │
    ├── FOUND ─────────────────────────────────────────────────┐
    │                                                           │
    │   Greet by name, reference location + Rx volume          │
    │                                                           │
    └── NOT FOUND ──────────────────────────────────────────────┤
                                                                │
        Ask: "What's the name of your pharmacy?"               │
        Ask: "Roughly how many Rx do you fill monthly?"        │
                                                                │
                         ▼                                      │
               ◄──────────┴─────────────────────────────────────
               │
               ▼
      Sales Conversation
      - Highlight TJM Labs value for high-volume pharmacies
      - Answer product questions (in-scope only)
      - Deflect out-of-scope questions with fixed safe reply
               │
               ▼
      Offer Follow-Up
      - "Can I send you a summary email?"
      - "Would you like to schedule a call with our team?"
               │
               ▼
       Execute Follow-Up Action
       send_followup_email() | schedule_callback()
               │
               ▼
          Close Call
```

---

## 4. System Design

```
┌──────────────────────────────────────────────────────────────┐
│                        Inbound Call                           │
│         (Twilio webhook / text loop in simulation)            │
└──────────────────────────┬───────────────────────────────────┘
                           │ caller phone number
                           ▼
┌──────────────────────────────────────────────────────────────┐
│                   Pharmacy Lookup Service                      │
│  GET /pharmacies → match by phone → PharmacyProfile           │
│  Normalizes two API schemas into a single data contract       │
└──────────────────────────┬───────────────────────────────────┘
                           │ PharmacyProfile | None
                           ▼
┌──────────────────────────────────────────────────────────────┐
│                   Conversation Agent                           │
│                                                               │
│  System prompt (context-injected at call start)               │
│  + Multi-turn message history                                 │
│  + LLM call (OpenRouter → Claude Haiku)                       │
│  + Keyword-based tool intent detection                        │
└──────────────────────────┬───────────────────────────────────┘
                           │ tool intent: email | callback | None
                           ▼
┌──────────────────────────────────────────────────────────────┐
│                   Follow-Up Tools (Mocked)                     │
│  send_followup_email()     schedule_callback()                │
│  (log/print in MVP; real integrations swap in later)          │
└──────────────────────────────────────────────────────────────┘
```

**Key components:**

- **Pharmacy Lookup** — stateless; fetches the full list and matches by phone. Handles two different API record shapes (city/state vs. address, prescriptions array vs. rxVolume integer) by normalizing at the boundary into a single `PharmacyProfile` dataclass. API errors degrade gracefully — treat as unknown caller.
- **Conversation Agent** — `ConversationAgent` maintains multi-turn history and injects the pharmacy profile into the system prompt at initialization. All language generation is delegated to the LLM; the agent layer only manages state and side-effects.
- **Follow-Up Tools** — triggered by keyword detection on the agent's reply. Decoupled from conversation logic so real integrations (SendGrid, Calendly) can be swapped in without touching the agent.

### Implementation Note

All logic is consolidated in a single `main.py` for clarity and ease of review. The file is organized into four clearly commented sections — Pharmacy API, Follow-Up Tools, LLM Agent, Entry Point — mirroring the component boundaries above. In production these would be separate modules.

---

## 5. LLM Strategy

**Model:** Claude Haiku (via OpenRouter) — low latency, cost-effective for short sales turns, strong instruction-following.

**Prompting approach:** System-prompt context injection. The pharmacy profile is small (5–10 fields) so it fits directly in the system prompt. RAG would be overkill for MVP.

**Out-of-scope guardrail:** The system prompt instructs the agent to respond with a fixed string for anything outside pharmacy software and TJM Labs services. The string is defined once in code and injected into both system prompts (known and unknown) to ensure it never drifts.

**Unknown caller info collection:** The system prompt instructs the LLM to ask for pharmacy name first, then Rx volume, then pivot to the pitch — no structured tool-calls needed. This keeps the conversation natural and avoids multi-step latency.

**Temperature:** 0.7 — enough variation for natural-sounding replies, constrained enough to stay on-message.

**Token budget:** 256 max tokens per turn — sufficient for 2–4 sentence replies, cheap, low latency.

---

## 6. Tradeoffs

| Decision | Alternative | Why this choice |
|---|---|---|
| Single `main.py` | Separate modules (`agent.py`, `tools.py`, etc.) | Easier to review as a deliverable; section comments preserve modularity |
| Keyword-based tool intent | LLM function-calling / tool-use | Zero extra latency, no schema overhead, sufficient for 2 tools in MVP |
| System prompt injection for context | Fine-tuning or RAG | No training pipeline; context fits in prompt easily |
| Full response before printing | Streaming | Simpler in text simulation; streaming matters for voice, not terminal output |
| Flat multi-turn history | Summarization window | Calls are short (<10 turns); no token bloat risk |
| Schema normalization at read time | Canonical API schema | We don't own the API; normalize at the boundary |

---

## 7. Production Path (What's Not In MVP)

- **Twilio webhook** — FastAPI endpoint receives caller ID + STT transcription, returns TwiML `<Say>`. Core agent code unchanged; it's a pure adapter.
- **Streaming LLM responses** — `stream=True` feeds a TTS buffer so speech starts while tokens are still generating; cuts perceived latency ~60–70%.
- **Redis session state** — conversation history moves out of memory and into Redis keyed by `CallSid` to support stateless webhook requests.
- **LLM function-calling for tools** — replaces keyword scan with structured `tool_call` objects; eliminates false positives from hypothetical mentions.
- **Post-call transcript** — LLM produces a JSON summary (pharmacy, Rx volume, interest level, follow-up taken) written to a CRM or local file.
- **Evaluation harness** — `pytest` with LLM mocked: asserts greeting includes pharmacy name, unknown flow asks name before Rx volume, out-of-scope returns the exact safe-reply string.
