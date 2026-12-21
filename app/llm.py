"""The model the app talks to, and what each call costs.

Every call returns the text plus its token counts, cost in US dollars and time taken, so cost and
response time are tracked from the first version.

The model is chosen in .env (see .env.example), so it can be swapped without touching the rest of the
app. For now the only provider is Google's Gemini, through the google-genai SDK.

    python -m app.llm      lists the Gemini models your key can use
"""

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

# Paid-tier prices in US dollars per million tokens (input, output), checked 2026-12-21.
# On the free tier nothing is charged; we still record what the same use would cost when paid,
# so cost per question is known before the app goes live. Thinking tokens are billed as output.
# Gemini 3.8 Flash is due to rise to 1.50 / 7.50 on 2027-01-01.
GEMINI_PRICES = {
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-3.6-flash": (0.75, 3.75),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}


@dataclass
class Usage:
    model: str
    input_tokens: int
    output_tokens: int  # includes thinking tokens
    cost_usd: float  # what this call costs at paid-tier prices (0 if the model's price is unknown)
    seconds: float


@dataclass
class Reply:
    text: str
    usage: Usage


class Model(Protocol):
    name: str

    def complete(self, system: str, user: str) -> Reply: ...


def cost_usd(prices: dict, model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = prices.get(model, (0.0, 0.0))
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


class GeminiModel:
    def __init__(self, name: str, api_key: str):
        from google import genai
        from google.genai import types

        self.name = name
        self._types = types
        # Retry a few times on "too many requests" (the free tier allows only a few per minute) and
        # on temporary server errors, waiting longer each time.
        retry = types.HttpRetryOptions(attempts=5, initial_delay=10.0, max_delay=60.0,
                                       http_status_codes=[429, 500, 503, 504])
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(retry_options=retry))

    def complete(self, system: str, user: str) -> Reply:
        started = time.monotonic()
        response = self._client.models.generate_content(
            model=self.name,
            contents=user,
            config=self._types.GenerateContentConfig(system_instruction=system),
        )
        meta = response.usage_metadata
        input_tokens = (meta.prompt_token_count or 0) if meta else 0
        output_tokens = ((meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0)) if meta else 0
        usage = Usage(
            model=self.name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd(GEMINI_PRICES, self.name, input_tokens, output_tokens),
            seconds=time.monotonic() - started,
        )
        return Reply(text=response.text or "", usage=usage)


def make_model() -> Model:
    """The model named in .env. Raises a clear error if the key is missing."""
    load_dotenv(PROJECT_DIR / ".env")
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("No GEMINI_API_KEY found. Copy .env.example to .env and add your key "
                           "from https://aistudio.google.com/apikey")
    return GeminiModel(os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL, api_key)


if __name__ == "__main__":
    load_dotenv(PROJECT_DIR / ".env")
    from google import genai

    client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
    for m in client.models.list():
        if "generateContent" in (m.supported_actions or []):
            print(m.name.removeprefix("models/"), "-", m.display_name)
