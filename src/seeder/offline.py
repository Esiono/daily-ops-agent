"""Run the agent with no accounts: sample data in memory, and a script instead of Claude.

The scripted answers were written by hand for one client. They show the pipeline working, not
what a model can do.
"""

from datetime import date, datetime, timedelta
from types import SimpleNamespace

from daily_ops.sources import (
    EmailMessage,
    EmailThread,
    SourceUnavailable,
    Transcript,
    belongs_to,
    file_id_from_link,
)
from daily_ops.tracker import VA, Client, Task, Tracker
from seeder.scenario import Scenario

AGENCY_DOMAIN = "lanternops.example"


class OfflineSources:
    """The scenario, served through the same interface as GoogleSources."""

    def __init__(self, scenario: Scenario, today: date):
        self.scenario = scenario
        self.today = today
        self.transcript_text = {d.key: d.text for d in scenario.transcripts}
        self.deliverables = {d.key: d for d in scenario.deliverables}

    def read_tracker(self) -> Tracker:
        clients = [
            Client(c.id, c.name, c.email_domain, "", "", c.services, c.va, c.notes)
            for c in self.scenario.clients
        ]
        tasks = [
            Task(
                t.id,
                t.client,
                t.request,
                t.assignee,
                t.status,
                t.created,
                t.due,
                t.last_update,
                f"https://docs.google.com/document/d/{t.deliverable}/edit" if t.deliverable else "",
                t.completion_note,
            )
            for t in self.scenario.tasks
        ]
        return Tracker(clients, [VA(*va) for va in self.scenario.vas], tasks, [])

    def email_threads(self, client: Client, since: date) -> list[EmailThread]:
        threads = []
        for seed in self.scenario.threads:
            messages = [
                EmailMessage(
                    datetime.combine(
                        self.today - timedelta(days=m.days_ago),
                        datetime.strptime(m.time, "%H:%M").time(),
                    ),
                    m.sender,
                    [m.to],
                    seed.subject,
                    m.body,
                )
                for m in seed.messages
            ]
            thread = EmailThread(seed.key, messages)
            recent = messages[-1].sent.date() >= since
            if recent and belongs_to(thread, client, AGENCY_DOMAIN):
                threads.append(thread)
        return threads

    def transcripts(self, client: Client, since: date) -> list[Transcript]:
        found = [
            Transcript(d.key, d.title, date.fromisoformat(d.title[:10]))
            for d in self.scenario.transcripts
            if d.client == client.id
        ]
        return [item for item in found if item.day >= since]

    def read_transcript(self, transcript_id: str) -> str:
        return self.transcript_text[transcript_id]

    def read_deliverable(self, client: Client, task: Task) -> str:
        document = self.deliverables.get(file_id_from_link(task.deliverable_link))
        if document is None:
            raise SourceUnavailable("the linked file does not exist or can't be opened")
        if document.client != client.id:
            raise SourceUnavailable("the linked file is not in this client's deliverables folder")
        return document.text


class ScriptedClaude:
    """Stands in for the Anthropic client. Each turn is a list of (tool, input) calls."""

    def __init__(self, turns: list[list[tuple[str, dict]]]):
        self.turns = list(turns)
        self.requests: list[dict] = []
        self.messages = self  # so claude.messages.create(...) works

    def create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        turn = self.turns.pop(0)
        content = [
            SimpleNamespace(
                type="tool_use", id=f"call-{len(self.requests)}-{n}", name=name, input=i
            )
            for n, (name, i) in enumerate(turn)
        ]
        return SimpleNamespace(
            content=content or [SimpleNamespace(type="text", text="All done.")],
            stop_reason="tool_use" if content else "end_turn",
            usage=SimpleNamespace(
                input_tokens=0,
                output_tokens=0,
                cache_creation_input_tokens=0,
                cache_read_input_tokens=0,
            ),
        )


ROOFTOP_READS = [
    ("read_email_thread", {"thread_id": "email:rooftop-hours"}),
    ("read_transcript", {"doc_id": "transcript:rooftop-call"}),
    ("read_deliverable", {"task_id": "T-303"}),
    ("read_deliverable", {"task_id": "T-304"}),
]


def rooftop_plan() -> dict:
    """A good plan for rooftop-roofing, written by hand."""
    return {
        "tasks": [
            {
                "task_id": "T-301",
                "title": "Add Fairview and Mill Creek to the 'Areas we serve' page",
                "category": "overdue",
                "priority": "high",
                "assignee": "Leo Park",
                "why_today": "It is 4 days overdue and has had no update for 9 days.",
                "steps": [
                    "Open the 'Areas we serve' page in the website editor.",
                    "Add one paragraph for Fairview and one for Mill Creek.",
                    "End each paragraph with the main phone number, (555) 555-0142.",
                    "Publish, then paste the page link in the T-301 row of the tracker.",
                ],
                "done_when": "The public page shows a Fairview and a Mill Creek paragraph, each "
                "with (555) 555-0142, and the T-301 row has the link.",
                "source_ids": ["task:T-301"],
            },
            {
                "task_id": "T-302",
                "title": "Set Saturday hours on the Google Business Profile",
                "category": "stuck",
                "priority": "high",
                "assignee": "Leo Park",
                "why_today": "The task was waiting for Carla, who confirmed the hours by email.",
                "steps": [
                    "Open Rooftop Roofing's Google Business Profile and choose Edit hours.",
                    "Set Saturday to 8:00-14:00. Leave the weekdays as they are.",
                    "Save, and link a screenshot in the T-302 row of the tracker.",
                    "Reply to Carla's email to say the hours are live.",
                ],
                "done_when": "The profile shows Saturday 8:00-14:00, and a screenshot is linked in "
                "the T-302 row.",
                "source_ids": ["task:T-302", "email:rooftop-hours"],
            },
            {
                "task_id": None,
                "title": "Publish the Alder Street before-and-after album on Facebook",
                "category": "new_request",
                "priority": "medium",
                "assignee": "Leo Park",
                "why_today": "Promised to Carla on the weekly call for tomorrow, and it isn't in "
                "the tracker.",
                "steps": [
                    "Open the shared folder 'Alder Street' and pick the 6 best photos of the 12.",
                    "Check that no photo shows the house number. Crop or swap any that does.",
                    "Create a Facebook album on Rooftop Roofing's page and tag Mill Creek.",
                    "Add a row to the tracker with the album link.",
                ],
                "done_when": "The Facebook page has an Alder Street album with 6 photos, Mill "
                "Creek tagged and no house number visible.",
                "source_ids": ["transcript:rooftop-call"],
            },
        ],
        "flags": [
            {
                "task_id": "T-304",
                "asked": "Landing page text with the main phone number, (555) 555-0142.",
                "delivered": "The text says to call (555) 555-0124.",
                "difference": "The last two digits are swapped, so calls would go to a wrong "
                "number.",
                "verdict": "mismatch",
                "source_ids": ["task:T-304", "deliverable:T-304"],
            }
        ],
        "questions": [],
        "suspicious_content": [],
    }


def scripted_claude(client_id: str) -> ScriptedClaude:
    if client_id != "rooftop-roofing":
        raise ValueError("--offline has a script for one client only: rooftop-roofing")
    return ScriptedClaude([ROOFTOP_READS, [("submit_plan", rooftop_plan())]])
