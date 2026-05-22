from __future__ import annotations
import os
from dataclasses import dataclass
from openai import OpenAI
import requests
from dotenv import load_dotenv

load_dotenv()

# ── Config ──────────────────────────────────────────────────────────────────

# Change this to test different scenarios:
#   "+1-555-123-4567"  → HealthFirst Pharmacy (known)
#   "+1-555-987-6543"  → QuickMeds Rx (known)
#   "+1-000-000-0000"  → unknown caller
MOCK_CALLER_PHONE = "+1-555-123-4567"

API_URL = "https://67e14fb758cc6bf785254550.mockapi.io/pharmacies"
MODEL = "anthropic/claude-haiku-4-5"
OPENROUTER_BASE = "https://openrouter.ai/api/v1"
EXIT_KEYWORDS = {"exit", "quit", "bye", "goodbye", "end call"}
OUT_OF_SCOPE_REPLY = (
    "That's outside my area — let me make sure the right person at TJM Labs "
    "follows up with you on that."
)

# ── Pharmacy API ─────────────────────────────────────────────────────────────

@dataclass
class PharmacyProfile:
    name: str
    phone: str
    email: str | None
    location: str
    rx_volume: int | None
    contact_person: str | None


def find_pharmacy_by_phone(phone: str) -> PharmacyProfile | None:
    try:
        data = requests.get(API_URL, timeout=10).json()
    except Exception:
        return None

    for entry in data:
        if entry.get("phone") != phone:
            continue

        if "city" in entry and "state" in entry:
            location = f"{entry.get('city', '')}, {entry.get('state', '')}"
            prescriptions = entry.get("prescriptions") or []
            rx_volume = sum(p.get("count", 0) for p in prescriptions) or None
        else:
            location = entry.get("address", "")
            rx_volume = entry.get("rxVolume") or None

        return PharmacyProfile(
            name=entry.get("name", "Unknown"),
            phone=entry.get("phone", ""),
            email=entry.get("email") or None,
            location=location,
            rx_volume=rx_volume,
            contact_person=entry.get("contactPerson") or None,
        )

    return None

# ── Mock Follow-Up Tools ─────────────────────────────────────────────────────

def send_followup_email(pharmacy_name: str, email: str, notes: str = "") -> None:
    print(
        f"\n[MOCK EMAIL SENT]\n"
        f"  To:      {email}\n"
        f"  Subject: TJM Labs Follow-Up for {pharmacy_name}\n"
        f"  Notes:   {notes or 'General follow-up after inbound inquiry'}\n"
    )


def schedule_callback(pharmacy_name: str, phone: str, preferred_time: str = "TBD") -> None:
    print(
        f"\n[MOCK CALLBACK SCHEDULED]\n"
        f"  Pharmacy: {pharmacy_name}\n"
        f"  Phone:    {phone}\n"
        f"  Time:     {preferred_time}\n"
    )

# ── LLM Agent ────────────────────────────────────────────────────────────────

_KNOWN_SYSTEM = """You are Alex, a friendly, professional inbound sales agent for TJM Labs, \
a pharmacy automation platform that specializes in supporting high-volume pharmacies. \
Your name is Alex — use it when introducing yourself.

The pharmacy calling you has been identified:
- Name: {name}
- Location: {location}
- Monthly Rx Volume: {rx_volume}
{contact_line}
Guidelines:
- Address them by pharmacy name ({name}) throughout the conversation.
- Reference their location and Rx volume naturally — congratulate or acknowledge high volume.
- Explain how TJM Labs helps high-volume pharmacies streamline operations, reduce errors, \
and grow revenue.
- At a natural close, offer to send a follow-up email or schedule a callback.
- If asked anything unrelated to pharmacy software, sales, or TJM Labs services, \
respond exactly: "{oos}"
- Keep each response to 2-4 sentences. Be warm but efficient."""

_UNKNOWN_SYSTEM = """You are Alex, a friendly, professional inbound sales agent for TJM Labs, \
a pharmacy automation platform that specializes in supporting high-volume pharmacies. \
Your name is Alex — use it when introducing yourself.

This caller is not in the system. You need to collect:
1. Their pharmacy name (ask first)
2. Their monthly Rx volume (ask second, after you have the name)

Once collected, address them by pharmacy name throughout the rest of the conversation \
and pitch how TJM Labs supports high Rx volume pharmacies.

Guidelines:
- Collect name first, then Rx volume — don't ask both at once.
- Once you have both, pivot naturally into the sales pitch.
- At a natural close, offer to send a follow-up email or schedule a callback.
- If asked anything unrelated to pharmacy software, sales, or TJM Labs services, \
respond exactly: "{oos}"
- Keep each response to 2-4 sentences. Be warm but efficient."""


class ConversationAgent:
    def __init__(self, pharmacy: PharmacyProfile | None) -> None:
        self.pharmacy = pharmacy
        self.collected_info: dict = {}
        self._client = OpenAI(
            api_key=os.environ["OPENROUTER_API_KEY"],
            base_url=OPENROUTER_BASE,
        )
        self._history: list[dict] = []

        if pharmacy:
            rx_str = f"{pharmacy.rx_volume:,}" if pharmacy.rx_volume else "not on file"
            contact_line = f"- Contact: {pharmacy.contact_person}\n" if pharmacy.contact_person else ""
            self._system = _KNOWN_SYSTEM.format(
                name=pharmacy.name,
                location=pharmacy.location,
                rx_volume=rx_str,
                contact_line=contact_line,
                oos=OUT_OF_SCOPE_REPLY,
            )
        else:
            self._system = _UNKNOWN_SYSTEM.format(oos=OUT_OF_SCOPE_REPLY)

    def greet(self) -> str:
        if self.pharmacy:
            prompt = (
                f"The call has just connected. Give a warm opening greeting to "
                f"{self.pharmacy.name} from {self.pharmacy.location}."
            )
        else:
            prompt = (
                "The call has just connected. Give a warm opening greeting to an unknown caller "
                "and ask for their pharmacy name."
            )
        return self._call(prompt)

    def chat(self, user_message: str) -> str:
        self._history.append({"role": "user", "content": user_message})
        reply = self._call(None)
        return reply

    def extract_tool_intent(self, reply: str) -> dict | None:
        lower = reply.lower()
        if any(kw in lower for kw in ("send you an email", "follow-up email", "email you", "send an email")):
            return {"type": "email"}
        if any(kw in lower for kw in ("schedule a callback", "schedule a call", "call you back", "set up a call")):
            return {"type": "callback"}
        return None

    def _call(self, inject: str | None) -> str:
        messages = [{"role": "system", "content": self._system}]
        messages.extend(self._history)
        if inject:
            messages.append({"role": "user", "content": inject})

        response = self._client.chat.completions.create(
            model=MODEL,
            messages=messages,
            max_tokens=256,
            temperature=0.7,
        )
        reply = response.choices[0].message.content.strip()

        if inject:
            self._history.append({"role": "user", "content": inject})
        self._history.append({"role": "assistant", "content": reply})

        return reply

# ── Entry Point ──────────────────────────────────────────────────────────────

def run_call() -> None:
    print("=" * 50)
    print("   TJM Labs — Inbound Sales Line")
    print("=" * 50)
    print(f"Incoming call from: {MOCK_CALLER_PHONE}")
    print("Looking up caller...\n")

    pharmacy = find_pharmacy_by_phone(MOCK_CALLER_PHONE)

    if pharmacy:
        print(f"[Identified: {pharmacy.name}, {pharmacy.location}]\n")
    else:
        print("[Caller not found in system — collecting info conversationally]\n")

    agent = ConversationAgent(pharmacy)
    print(f"Agent: {agent.greet()}\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nAgent: Thank you for calling TJM Labs. Have a great day!")
            break

        if not user_input:
            continue

        if user_input.lower() in EXIT_KEYWORDS:
            print("\nAgent: Thank you for calling TJM Labs. Have a great day!")
            break

        reply = agent.chat(user_input)
        print(f"\nAgent: {reply}\n")

        intent = agent.extract_tool_intent(reply)
        if intent:
            name = pharmacy.name if pharmacy else agent.collected_info.get("name", "your pharmacy")
            phone = pharmacy.phone if pharmacy else MOCK_CALLER_PHONE
            email = (pharmacy.email if pharmacy else None) or "noreply@example.com"

            if intent["type"] == "email":
                send_followup_email(name, email)
            elif intent["type"] == "callback":
                schedule_callback(name, phone)


if __name__ == "__main__":
    run_call()
