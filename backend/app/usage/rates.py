"""Exchange rates, with which the website shows costs in the user's own currency.

They come from a free service that needs no key, and it hears nothing about the user.
"""

import asyncio
import json
import logging
import ssl
import time
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import certifi

from app.schemas.usage import Rates
from app.usage.numbers import to_fields, to_list, to_number

SERVICE_URL = "https://api.frankfurter.dev/v2/rates"
# All in seconds. Banks set new rates once a day.
KEEP_FOR = 12 * 3600
TRY_AGAIN_AFTER = 600
LONGEST_WAIT = 3

logger = logging.getLogger(__name__)

# The rates of one day, for when the service does not answer. They are also the list of all
# currencies: the service knows cryptocurrencies and metals as well, which are left out.
newest = Rates.model_validate_json(Path(__file__).with_name("rates.json").read_bytes())
ask_again_at = 0.0
only_one_asks = asyncio.Lock()


async def get_rates() -> Rates:
    """Return the newest rates. Now and then, this asks the service for them first.

    If the service is slow, fails or sends nonsense, the rates stay as they are.
    """
    global newest, ask_again_at
    async with only_one_asks:
        if time.monotonic() >= ask_again_at:
            ask_again_at = time.monotonic() + TRY_AGAIN_AFTER
            try:
                async with asyncio.timeout(LONGEST_WAIT):
                    newest = read_rates(await asyncio.to_thread(ask_service))
                ask_again_at = time.monotonic() + KEEP_FOR
            except Exception:
                logger.warning("There are no new exchange rates.", exc_info=True)
    return newest


def ask_service() -> Any:
    give_up_at = time.monotonic() + LONGEST_WAIT
    encryption = ssl.create_default_context(cafile=certifi.where())
    with urlopen(f"{SERVICE_URL}?base=USD", timeout=LONGEST_WAIT, context=encryption) as reply:
        # The answer has about 15,000 letters. Nobody can fill our memory with a longer one.
        text = b""
        while len(text) < 1_000_000 and (piece := reply.read1(65_536)):
            # The time limit above starts again with every piece. Without this one, a service that
            # sends one letter per second would keep this thread for hours.
            if time.monotonic() > give_up_at:
                raise TimeoutError
            text += piece
        return json.loads(text)


def read_rates(answer: Any) -> Rates:
    """Pick the currencies that we know. One that is missing keeps its last rate."""
    per_usd, days = dict(newest.per_usd), set()
    for entry in map(to_fields, to_list(answer)):
        currency, rate = entry.get("quote"), to_number(entry.get("rate"))
        if entry.get("base") == "USD" and currency in newest.per_usd and rate and rate > 0:
            per_usd[currency] = rate
            days.add(entry.get("date"))
    # Without any rate, this fails like everything else that goes wrong.
    return Rates(date=max(days), per_usd=per_usd)
