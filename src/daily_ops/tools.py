"""The tools Claude can use. All of them only read, and only for the current client.

There is no client parameter: the workspace is built for one client, so the model has no way
to ask for another one.

The tools don't use strict mode: for some models the plan's schema is too large to compile.
Our code checks every input instead, here for the read tools and in agent.py for the plan.
"""

import json
from datetime import date, timedelta

from daily_ops.facts import TaskFacts, client_facts
from daily_ops.memory import Memory, labeled, memory_view
from daily_ops.plan import Plan
from daily_ops.sources import Sources, SourceUnavailable, lookback_start
from daily_ops.tracker import VA, Client, Tracker


class ClientWorkspace:
    """One client's facts and sources, and a record of what the agent opened."""

    def __init__(
        self,
        client: Client,
        tracker: Tracker,
        sources: Sources,
        today: date,
        settings: dict,
        memory: Memory | None = None,
    ):
        since = lookback_start(today, settings["lookback_days"])
        self.client = client
        self.memory = memory or Memory()
        self.vas: list[VA] = tracker.vas
        self.today = today
        self.sources = sources
        self.domains = [client.email_domain.lower(), settings["agency_domain"]]
        self.known_tools: list[str] = settings["known_tools"]
        self.max_characters = settings["limits"]["document_characters"]
        facts = client_facts(
            tracker.tasks,
            client.id,
            today,
            settings["lookback_days"],
            settings["stuck_after_days"],
        )
        self.facts: dict[str, TaskFacts] = {fact.task.id: fact for fact in facts}
        self.threads = {
            f"email:{thread.id}": thread for thread in sources.email_threads(client, since)
        }
        self.transcripts = {
            f"transcript:{item.id}": item for item in sources.transcripts(client, since)
        }
        self.opened: list[str] = []  # source ids whose content the model has received
        self.used_tools: set[str] = set()  # read tools that answered
        self.unreadable: list[str] = []  # tried, but the file is empty or can't be opened

    def source_ids(self) -> set[str]:
        """Every id a plan may cite."""
        tasks = {f"task:{task_id}" for task_id in self.facts}
        deliverables = {
            f"deliverable:{task_id}"
            for task_id, fact in self.facts.items()
            if fact.task.status == "done"
        }
        open_items = {f"memory:{item.id}" for item in self.memory.open_untracked()}
        feedback = {f"memory:{note.id}" for note in self.memory.corrections}
        documents = deliverables | set(self.threads) | set(self.transcripts)
        return tasks | open_items | feedback | documents

    def new_sources(self) -> list[str]:
        """Emails and transcripts the plan has to account for: from yesterday or today, and after
        missed mornings everything since the last day this client got a plan."""
        since = self.today - timedelta(days=1)
        if self.memory.last_planned:
            since = min(since, self.memory.last_planned)
        emails = [
            source_id
            for source_id, thread in self.threads.items()
            if thread.messages[-1].sent.date() >= since
        ]
        return emails + [key for key, item in self.transcripts.items() if item.day >= since]

    def first_written(self, source_ids: list[str]) -> date | None:
        """The day of the oldest email or transcript among these sources."""
        days = [self.threads[s].messages[0].sent.date() for s in source_ids if s in self.threads]
        days += [self.transcripts[s].day for s in source_ids if s in self.transcripts]
        return min(days, default=None)

    def finished_work(self) -> list[str]:
        return [f"deliverable:{i}" for i, fact in self.facts.items() if fact.task.status == "done"]

    def list_sources(self) -> dict:
        """Everything about the client in one answer, except the contents of the sources."""
        client = self.client
        about = {"name": client.name, "services": client.services, "notes": client.notes}
        vas = [
            {"name": va.name, "skills": va.skills, "tasks_per_day": va.daily_capacity}
            for va in self.vas
        ]
        return {
            "client": labeled("the sheet's Clients tab", {**about, "usual_va": client.va}),
            "vas": labeled("the sheet's VAs tab", vas),
            "tasks": [self.get_task(task_id) for task_id in self.facts],
            "emails": [
                {
                    "source_id": source_id,
                    "last_message": thread.messages[-1].sent.strftime("%Y-%m-%d %H:%M"),
                    **labeled(
                        "email",
                        {
                            "subject": thread.messages[0].subject,
                            "last_sender": thread.messages[-1].sender,
                        },
                    ),
                }
                for source_id, thread in self.threads.items()
            ],
            "transcripts": [
                {
                    "source_id": source_id,
                    "date": item.day.isoformat(),
                    **labeled("file name in Drive", {"title": item.title}),
                }
                for source_id, item in self.transcripts.items()
            ],
            "finished_work_to_check": self.finished_work(),
            "new_sources": self.new_sources(),
        }

    def task_dates(self, task_id: str) -> dict:
        """What code knows about a tracker row: no text that a person typed."""
        fact = self.facts[task_id]
        return {
            "source_id": f"task:{task_id}",
            "status": fact.task.status,
            "created": fact.task.created.isoformat(),
            "due": fact.task.due.isoformat(),
            "last_update": fact.task.last_update.isoformat(),
            "days_overdue": fact.days_overdue,
            "due_today": fact.due_today,
            "days_since_update": fact.days_since_update,
            "stuck": fact.stuck,
        }

    def get_task(self, task_id: str) -> dict:
        fact = self.facts.get(task_id.removeprefix("task:"))
        if fact is None:
            raise SourceUnavailable(f"this client has no current task {task_id!r}")
        typed = {
            "request": fact.task.request,
            "assignee": fact.task.assignee,
            "deliverable_link": fact.task.deliverable_link,
            "completion_note": fact.task.completion_note,
        }
        return {**self.task_dates(fact.task.id), **labeled("the sheet's Tasks tab", typed)}

    def read_email_thread(self, thread_id: str) -> dict:
        source_id = "email:" + thread_id.removeprefix("email:")
        thread = self.threads.get(source_id)
        if thread is None:
            raise SourceUnavailable(f"this client has no email thread {thread_id!r}")
        text = "\n\n".join(
            f"[{m.sent:%Y-%m-%d %H:%M}] From: {m.sender}\nTo: {', '.join(m.recipients)}\n"
            f"Subject: {m.subject}\n\n{m.body.strip()}"
            for m in thread.messages
        )
        return self._content(source_id, "email", text)

    def read_transcript(self, doc_id: str) -> dict:
        source_id = "transcript:" + doc_id.removeprefix("transcript:")
        transcript = self.transcripts.get(source_id)
        if transcript is None:
            raise SourceUnavailable(f"this client has no transcript {doc_id!r}")
        try:
            text = self.sources.read_transcript(transcript.id)
        except SourceUnavailable:
            self.unreadable.append(source_id)
            raise
        return self._content(source_id, "meeting transcript", text)

    def read_deliverable(self, task_id: str) -> dict:
        task_id = task_id.removeprefix("deliverable:").removeprefix("task:")
        fact = self.facts.get(task_id)
        if fact is None or fact.task.status != "done":
            raise SourceUnavailable(f"this client has no finished task {task_id!r}")
        # Recorded before reading: a missing file was still checked, and can be flagged.
        self._record(f"deliverable:{task_id}")
        text = self.sources.read_deliverable(self.client, fact.task)
        return self._content(f"deliverable:{task_id}", "delivered document", text)

    def get_client_memory(self) -> dict:
        return memory_view(self.memory, self.today)

    def _record(self, source_id: str) -> None:
        if source_id not in self.opened:
            self.opened.append(source_id)

    def _content(self, source_id: str, origin: str, text: str) -> dict:
        self._record(source_id)
        return {
            "source_id": source_id,
            **labeled(origin, text[: self.max_characters]),
            "cut_short": len(text) > self.max_characters,
        }

    def run_tool(self, name: str, arguments: dict) -> tuple[str, bool]:
        """Run one read tool. Returns the text for Claude, and whether it is an error."""
        if name not in READ_TOOL_NAMES:
            return f"There is no tool named {name!r}.", True
        if not all(isinstance(value, str) for value in arguments.values()):
            return f"Wrong arguments for {name}: every value must be text.", True
        try:
            result = getattr(self, name)(**arguments)
        except SourceUnavailable as error:
            return f"Not available: {error}", True
        except TypeError:  # missing or extra arguments
            return f"Wrong arguments for {name}.", True
        self.used_tools.add(name)
        return json.dumps(result, ensure_ascii=False), False


def _tool(name: str, description: str, argument: str = "", argument_help: str = "") -> dict:
    properties = {argument: {"type": "string", "description": argument_help}} if argument else {}
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


READ_TOOLS = [
    _tool("get_task", "Read one tracker row with its computed dates.", "task_id", "Like T-101"),
    _tool(
        "list_sources",
        "Everything about the client: notes, assistants, tracker tasks with their requests, and "
        "the subjects and titles of emails and transcripts. Call it first.",
    ),
    _tool("read_email_thread", "Read a whole email thread.", "thread_id", "An email source id"),
    _tool("read_transcript", "Read a meeting transcript.", "doc_id", "A transcript source id"),
    _tool(
        "read_deliverable",
        "Read the work delivered for a finished task. An error means it can't be opened.",
        "task_id",
        "The finished task's id, like T-101",
    ),
    _tool("get_client_memory", "Read the notes from earlier mornings."),
]
READ_TOOL_NAMES = {tool["name"] for tool in READ_TOOLS}

SUBMIT_TOOL = {
    "name": "submit_plan",
    "description": "Hand in the finished plan for this client. It is checked by code; if there "
    "are errors you get them back and can hand it in once more.",
    "input_schema": Plan.model_json_schema(),
}
