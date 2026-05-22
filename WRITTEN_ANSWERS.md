# Written Questions

## If you had 3 more hours, what would you do?

---

**Testing**

I'd add a `pytest` suite with the LLM mocked — no real API calls, fast and deterministic. Four scenarios matter most: known caller greeting includes pharmacy name and city, unknown caller flow asks for name *before* Rx volume (order enforced), out-of-scope input returns the exact safe-reply string (asserted with `==`, not `in` — substring checks let drift go unnoticed), and a tool-trigger test confirming `send_followup_email` is called when the user agrees to an email. I'd also add a contract test against the mock pharmacy API that runs on CI — the API has two different record shapes and any silent schema change would break the normalization logic without anyone noticing.

---

**Twilio Integration**

A FastAPI webhook endpoint is roughly 30 lines on top of the existing agent. Twilio posts the caller's number and an STT transcription; the endpoint passes both to `ConversationAgent.chat()` and returns TwiML `<Say>`. The agent code doesn't change at all — the text loop and the real phone call share identical logic, which is the point of keeping the simulation layer thin. The one production concern is session state: each Twilio request is stateless, so conversation history needs to move into Redis keyed by `CallSid` instead of living in the object. That's a one-line change to how history is stored and retrieved.

---

**Latency & Performance**

Three concrete wins, each low-effort. First, parallelize the pharmacy API lookup with agent initialization — right now the lookup blocks everything sequentially, but it has no dependency on the LLM client. Running both with `ThreadPoolExecutor` recovers 200–400 ms on every call start. Second, switch to streaming (`stream=True`) so the first tokens reach TTS while the rest are still generating — perceived latency drops 60–70% for voice; in the text simulation it feels like the agent is typing in real time. Third, cap conversation history to the last 6 turns (3 user + 3 assistant): the full history is re-sent to the LLM on every turn, and an unbounded window means token cost and latency grow linearly as the call continues. Together these bring time-to-first-word from ~2 s to under 800 ms on average.

On tokens specifically: the system prompt is re-tokenized on every single turn. Switching from OpenRouter to the direct Anthropic SDK unlocks prompt caching — mark the system prompt as a cache breakpoint and it's tokenized once, then cached for 5 minutes. On a 10-turn call that eliminates 9 redundant tokenizations, cutting input token cost on the system prompt by ~90%. The current `max_tokens=256` ceiling is already well-calibrated for 2–4 sentence replies and shouldn't go lower — 128 risks mid-sentence truncation.

---

**User Experience**

Two gaps that would meaningfully change how the agent feels to a caller. First, nothing survives the call — I'd add a post-call step where the LLM produces a structured JSON summary (pharmacy name, Rx volume, interest level, follow-up action taken, key topics) and writes it to a `transcripts/` file or pushes to a CRM. The immediate payoff is that the follow-up email can reference the actual conversation rather than being a generic template, which is the difference between feeling remembered and feeling processed. Second, the current keyword-based tool intent detection is brittle — if the LLM phrases the offer slightly differently ("I can shoot you an email" vs. "send you an email") the tool never fires. Replacing it with LLM function-calling makes tool invocation explicit and typed, so the agent reliably executes follow-ups rather than occasionally missing them. That reliability is what makes the difference between a demo and something a sales team would actually trust.
