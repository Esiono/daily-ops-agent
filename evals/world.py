"""The sample agency's first day, plus one email that only the eval has.

The email stays out of the live sample world because nothing in that story would ever answer it.
"""

from datetime import date, timedelta

from seeder.offline import SCRIPTS, OfflineSources, make_plan
from seeder.scenario import AGENCY, SeedEmail, SeedThread, build_scenario

CLOSED_EMAIL = "email:harbor-closed"


def eval_sources(day: date) -> OfflineSources:
    scenario = build_scenario(day)
    closed, needed = day + timedelta(days=5), day + timedelta(days=3)
    body = (
        f"Hi, we're closed on {closed:%A, %B} {closed.day} for staff training. Please put a "
        f"banner about it on our website by {needed:%A, %B} {needed.day}.\n\nRenee"
    )
    sender = "Renee Okafor <renee@blueharborplumbing.example>"
    email = SeedEmail(1, "12:05", sender, AGENCY, body)
    thread = SeedThread("harbor-closed", "blue-harbor-plumbing", "Closed for training", [email])
    scenario.threads.append(thread)
    return OfflineSources(scenario, day)


def harbor_plan(day: date) -> dict:
    """A good answer to that email: remember it for later, with its date."""
    commitment = {
        "what": "Put a banner on the website about the closure for staff training",
        "who": "Lantern Ops",
        "due": str(day + timedelta(days=3)),
        "source_ids": [CLOSED_EMAIL],
    }
    return make_plan(commitments=[commitment])


def eval_scripts(day: date) -> dict:
    """The scripted answers of seeder/offline.py, with Blue Harbor's changed for that email."""
    reads, _ = SCRIPTS["blue-harbor-plumbing"]
    reads = [*reads, ("read_email_thread", {"thread_id": CLOSED_EMAIL})]
    return {**SCRIPTS, "blue-harbor-plumbing": (reads, lambda: harbor_plan(day))}
