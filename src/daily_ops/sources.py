"""Where the agent's information comes from.

The agent only knows the Sources interface. GoogleSources is the real one. The tests and
--offline use an in-memory one (seeder/offline.py).
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email.utils import parseaddr
from typing import Protocol
from zoneinfo import ZoneInfo

from daily_ops.google_mcp import GoogleDown, GoogleError, GoogleMCP
from daily_ops.tracker import Client, Task, Tracker, parse_tracker


class SourceUnavailable(Exception):
    """This one document can't be read. The agent is told why and carries on."""


@dataclass(frozen=True)
class EmailMessage:
    sent: datetime
    sender: str
    recipients: list[str]
    subject: str
    body: str


@dataclass(frozen=True)
class EmailThread:
    id: str
    messages: list[EmailMessage] = field(default_factory=list)


@dataclass(frozen=True)
class Transcript:
    id: str
    title: str
    day: date


class Sources(Protocol):
    def read_tracker(self) -> Tracker: ...
    def email_threads(self, client: Client, since: date) -> list[EmailThread]: ...
    def transcripts(self, client: Client, since: date) -> list[Transcript]: ...
    def read_transcript(self, transcript_id: str) -> str: ...
    def read_deliverable(self, client: Client, task: Task) -> str: ...


def domain_of(address: str) -> str:
    return parseaddr(address)[1].rpartition("@")[2].lower()


def belongs_to(thread: EmailThread, client: Client, agency_domain: str) -> bool:
    """True only when this client is the only outside party in the whole thread.

    Gmail's search is approximate, so the exact check happens here. A thread that also
    includes another company is left out, so nothing leaks between clients.
    """
    outside = {
        domain_of(address)
        for message in thread.messages
        for address in [message.sender, *message.recipients]
    } - {agency_domain}
    return outside == {client.email_domain.lower()}


def file_id_from_link(link: str) -> str:
    """Get the file id from a Google Docs or Drive link."""
    match = re.match(r"https://(?:docs|drive)\.google\.com/.*?/d/([\w-]+)", link)
    if not match:
        raise SourceUnavailable(
            "the deliverable link is missing or is not a Google Docs or Drive link"
        )
    return match.group(1)


class GoogleSources:
    def __init__(self, google: GoogleMCP, spreadsheet_id: str, settings: dict):
        self.google = google
        self.spreadsheet_id = spreadsheet_id
        self.agency_domain = settings["agency_domain"]
        self.timezone = ZoneInfo(settings["timezone"])

    def read_tracker(self) -> Tracker:
        def cells(tab: str) -> list:
            arguments = {"spreadsheetId": self.spreadsheet_id, "range": f"{tab}!A1:Z1000"}
            return self.google.call("sheets", "get_values", arguments).get("values", [])

        return parse_tracker(cells("Clients"), cells("VAs"), cells("Tasks"))

    def email_threads(self, client: Client, since: date) -> list[EmailThread]:
        domain = client.email_domain
        query = f"{{from:{domain} to:{domain} cc:{domain}}} after:{since:%Y/%m/%d}"
        found = self._all_pages("gmail", "search_threads", {"query": query}, "threads")
        threads = [self._thread(item["id"]) for item in found]
        return [t for t in threads if belongs_to(t, client, self.agency_domain)]

    def _thread(self, thread_id: str) -> EmailThread:
        arguments = {"threadId": thread_id, "messageFormat": "PLAIN_TEXT"}
        data = self.google.call("gmail", "get_thread", arguments)
        messages = [
            EmailMessage(
                sent=datetime.fromisoformat(m["date"]).astimezone(self.timezone),
                sender=m.get("sender", ""),
                recipients=[
                    *m.get("toRecipients", []),
                    *m.get("ccRecipients", []),
                    *m.get("bccRecipients", []),
                ],
                subject=m.get("subject", ""),
                body=m.get("plaintextBody", ""),
            )
            for m in data.get("messages", [])
        ]
        return EmailThread(thread_id, messages)

    def transcripts(self, client: Client, since: date) -> list[Transcript]:
        query = f"parentId = '{client.transcript_folder}'"
        arguments = {"query": query, "excludeContentSnippets": True}
        found = []
        for file in self._all_pages("drive", "search_files", arguments, "files"):
            # Meeting documents are named "2026-01-31 Weekly call". Others use their creation day.
            try:
                day = date.fromisoformat(file["title"][:10])
            except ValueError:
                created = datetime.fromisoformat(file["createdTime"])
                day = created.astimezone(self.timezone).date()
            if day >= since:
                found.append(Transcript(file["id"], file["title"], day))
        return found

    def read_transcript(self, transcript_id: str) -> str:
        return self._read_file(transcript_id)

    def read_deliverable(self, client: Client, task: Task) -> str:
        """Open the linked file only if it sits in this client's deliverables folder.

        The link was typed by a person, so it could point to any file in the account.
        """
        file_id = file_id_from_link(task.deliverable_link)
        try:
            file = self.google.call(
                "drive", "get_file_metadata", {"fileId": file_id, "excludeContentSnippets": True}
            )
        except GoogleDown:
            raise  # an outage is not a missing file, so it must not become a flag
        except GoogleError as error:
            raise SourceUnavailable("the linked file does not exist or can't be opened") from error
        if file.get("parentId") != client.deliverables_folder:
            raise SourceUnavailable("the linked file is not in this client's deliverables folder")
        return self._read_file(file_id)

    def _read_file(self, file_id: str) -> str:
        try:
            data = self.google.call("drive", "read_file_content", {"fileId": file_id})
        except GoogleDown:
            raise
        except GoogleError as error:
            raise SourceUnavailable("the file could not be opened") from error
        if not data.get("fileContent", "").strip():
            raise SourceUnavailable("the file is empty or has no readable text")
        return data["fileContent"]

    def _all_pages(self, server: str, tool: str, arguments: dict, key: str) -> list[dict]:
        items, token = [], ""
        while True:
            page = {**arguments, "pageSize": 50, **({"pageToken": token} if token else {})}
            result = self.google.call(server, tool, page)
            items += result.get(key, [])
            token = result.get("nextPageToken", "")
            if not token:
                return items


def lookback_start(today: date, days: int) -> date:
    return today - timedelta(days=days)
