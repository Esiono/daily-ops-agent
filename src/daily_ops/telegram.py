"""Calls to the Telegram Bot API."""

import requests


class TelegramError(Exception):
    """Telegram refused the call, so nothing was sent."""


class TelegramUnclear(TelegramError):
    """The connection broke. The message may or may not have been sent."""


def call(token: str, method: str, params: dict | None = None) -> dict:
    """Call one Bot API method. The token is part of the URL, so errors never show the URL."""
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/{method}", json=params or {}, timeout=20
        )
        body = response.json()
    except requests.ConnectTimeout:
        raise TelegramError(f"{method} failed: could not connect") from None
    except requests.RequestException as error:
        # "from None" drops the original error, whose text holds the URL and so the token.
        raise TelegramUnclear(f"{method} failed: {type(error).__name__}") from None
    if not body.get("ok"):
        raise TelegramError(f"{method} failed: {body.get('description', 'no reason given')}")
    return body["result"]
