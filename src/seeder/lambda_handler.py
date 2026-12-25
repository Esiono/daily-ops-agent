"""What AWS starts at 6:30, before the run: the sample world moves forward one day.

It has its own function so that the agent never gets the seeder's Google token.
"""

from daily_ops.config import load_settings
from daily_ops.services import local_today
from seeder.google_writer import advance


def advance_handler(event, context) -> str:
    settings = load_settings()
    result = advance(local_today(settings), settings["timezone"])
    print(result)
    return result
