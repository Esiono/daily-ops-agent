"""Calls to the Telegram Bot API."""

import requests


class TelegramError(Exception):
    pass


def call(token: str, method: str, params: dict | None = None) -> dict:
    """Call one Bot API method. The token is part of the URL, so errors never show the URL."""
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/{method}", json=params or {}, timeout=20
        )
        body = response.json()
    except requests.RequestException as error:
        # "from None" drops the original error, whose text holds the URL and so the token.
        raise TelegramError(f"{method} failed: {type(error).__name__}") from None
    if not body.get("ok"):
        raise TelegramError(f"{method} failed: {body.get('description', 'no reason given')}")
    return body["result"]
