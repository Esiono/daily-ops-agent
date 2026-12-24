"""Writes the scenario into the Google test account.

No AI model is involved here, so it uses the normal Google APIs. Emails are placed in the
mailbox with messages.insert: nothing is sent to anyone.
"""

import base64
import json
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo

import google_auth_httplib2
import httplib2
from googleapiclient.discovery import build
from googleapiclient.http import MediaInMemoryUpload

from daily_ops.config import ConfigError, load_world, world_path, write_private
from daily_ops.google_auth import SCOPE_PREFIX, load_credentials
from daily_ops.tracker import CLIENT_COLUMNS, TASK_COLUMNS, VA_COLUMNS
from seeder.scenario import AGENCY, Scenario, SeedThread, build_scenario

SEEDER_TOKEN = "google_token_seeder.json"
SEEDER_SCOPES = [
    SCOPE_PREFIX + "drive.file",  # only files the seeder itself created, the Sheet included
    SCOPE_PREFIX + "gmail.modify",  # insert sample emails, and trash them on --reset
]
SPREADSHEET_NAME = "Lantern Ops tracker (simulated)"
ROOT_FOLDER_NAME = "Lantern Ops clients (simulated)"
LABEL_NAME = "daily-ops-seed"
TODAY_COLUMNS = ["(filled by the agent every morning)"]
LOG_COLUMNS = ["date", "status", "clients ok", "clients failed", "tasks", "flags", "cost", "time"]
RETRIES = 4  # 429 and 5xx are retried with backoff by the library

GOOGLE_DOC = "application/vnd.google-apps.document"
GOOGLE_FOLDER = "application/vnd.google-apps.folder"


class SeedWriter:
    def __init__(self, gmail, drive, sheets, today: date, timezone: str):
        self.gmail = gmail
        self.drive = drive
        self.sheets = sheets
        self.today = today
        self.timezone = ZoneInfo(timezone)

    # Setup

    def create_world(self) -> dict:
        tabs = [{"properties": {"title": t}} for t in ("Clients", "VAs", "Tasks", "Today", "Log")]
        body = {"properties": {"title": SPREADSHEET_NAME}, "sheets": tabs}
        sheet = self.sheets.spreadsheets().create(body=body, fields="spreadsheetId")
        spreadsheet_id = sheet.execute(num_retries=RETRIES)["spreadsheetId"]
        self.write_tab(spreadsheet_id, "Today", [TODAY_COLUMNS])
        self.write_tab(spreadsheet_id, "Log", [LOG_COLUMNS])
        label = self.gmail.users().labels().create(userId="me", body={"name": LABEL_NAME})
        return {
            "spreadsheet_id": spreadsheet_id,
            "root_folder_id": self.create_folder(ROOT_FOLDER_NAME, None),
            "label_id": label.execute(num_retries=RETRIES)["id"],
        }

    def clear_world(self, world: dict) -> None:
        """Move old sample folders and emails to the trash. The Sheet and its Log stay."""
        query = f"'{world['root_folder_id']}' in parents and trashed = false"
        listing = self.drive.files().list(q=query, fields="files(id)", pageSize=100)
        for file in listing.execute(num_retries=RETRIES).get("files", []):
            trash = self.drive.files().update(fileId=file["id"], body={"trashed": True})
            trash.execute(num_retries=RETRIES)
        while True:  # each pass trashes what it lists, so the next one starts from the top
            messages = self.gmail.users().messages()
            listing = messages.list(userId="me", labelIds=[world["label_id"]], maxResults=100)
            found = listing.execute(num_retries=RETRIES).get("messages", [])
            if not found:
                return
            for message in found:
                messages.trash(userId="me", id=message["id"]).execute(num_retries=RETRIES)

    # Writing

    def write(self, scenario: Scenario, world: dict) -> None:
        folders = {}
        for client in scenario.clients:
            folder = self.create_folder(client.name, world["root_folder_id"])
            folders[client.id] = {
                "transcripts": self.create_folder("Transcripts", folder),
                "deliverables": self.create_folder("Deliverables", folder),
            }
        for document in scenario.transcripts:
            self.create_document(document, folders[document.client]["transcripts"])
        links = {"": "", "broken": "https://docs.google.com/document/d/this-file-was-deleted/edit"}
        for document in scenario.deliverables:
            file_id = self.create_document(document, folders[document.client]["deliverables"])
            links[document.key] = f"https://docs.google.com/document/d/{file_id}/edit"
        for thread in scenario.threads:
            self.insert_thread(thread, world["label_id"])

        spreadsheet_id = world["spreadsheet_id"]
        client_rows = [
            [
                c.id,
                c.name,
                c.email_domain,
                folders[c.id]["transcripts"],
                folders[c.id]["deliverables"],
                c.services,
                c.va,
                c.notes,
            ]
            for c in scenario.clients
        ]
        task_rows = [
            [
                t.id,
                t.client,
                t.request,
                t.assignee,
                t.status,
                t.created.isoformat(),
                t.due.isoformat(),
                t.last_update.isoformat(),
                links[t.deliverable],
                t.completion_note,
            ]
            for t in scenario.tasks
        ]
        self.write_tab(spreadsheet_id, "Clients", [CLIENT_COLUMNS, *client_rows])
        self.write_tab(spreadsheet_id, "VAs", [VA_COLUMNS, *map(list, scenario.vas)])
        self.write_tab(spreadsheet_id, "Tasks", [TASK_COLUMNS, *task_rows])

    def write_tab(self, spreadsheet_id: str, tab: str, rows: list[list[str]]) -> None:
        values = self.sheets.spreadsheets().values()
        clear = values.clear(spreadsheetId=spreadsheet_id, range=f"{tab}!A1:Z1000", body={})
        clear.execute(num_retries=RETRIES)
        # RAW keeps "2026-01-31" as text. Otherwise Sheets would turn it into a local date format.
        update = values.update(
            spreadsheetId=spreadsheet_id,
            range=f"{tab}!A1",
            valueInputOption="RAW",
            body={"values": rows},
        )
        update.execute(num_retries=RETRIES)

    def create_folder(self, name: str, parent: str | None) -> str:
        body = {
            "name": name,
            "mimeType": GOOGLE_FOLDER,
            **({"parents": [parent]} if parent else {}),
        }
        create = self.drive.files().create(body=body, fields="id")
        return create.execute(num_retries=RETRIES)["id"]

    def create_document(self, document, folder: str) -> str:
        """Upload plain text; Drive turns it into a Google Doc."""
        create = self.drive.files().create(
            body={"name": document.title, "mimeType": GOOGLE_DOC, "parents": [folder]},
            media_body=MediaInMemoryUpload(document.text.encode(), mimetype="text/plain"),
            fields="id",
        )
        return create.execute(num_retries=RETRIES)["id"]

    def insert_thread(self, thread: SeedThread, label_id: str) -> None:
        thread_id, references = None, []
        for number, email in enumerate(thread.messages):
            sent = datetime.combine(
                self.today - timedelta(days=email.days_ago),
                datetime.strptime(email.time, "%H:%M").time(),
                self.timezone,
            )
            message = EmailMessage()
            message["From"] = email.sender
            message["To"] = email.to
            message["Subject"] = ("Re: " if number else "") + thread.subject
            message["Date"] = sent
            message_id = f"<{thread.key}-{number}-{self.today:%Y%m%d}@seed.example>"
            message["Message-ID"] = message_id
            if references:  # Gmail only groups messages that refer to each other
                message["In-Reply-To"] = references[-1]
                message["References"] = " ".join(references)
            references.append(message_id)
            message.set_content(email.body)

            folder = "SENT" if email.sender == AGENCY else "INBOX"
            body = {
                "raw": base64.urlsafe_b64encode(message.as_bytes()).decode(),
                "labelIds": [folder, label_id],
                **({"threadId": thread_id} if thread_id else {}),
            }
            insert = (
                self.gmail.users()
                .messages()
                .insert(userId="me", body=body, internalDateSource="dateHeader")
            )
            thread_id = insert.execute(num_retries=RETRIES)["threadId"]


def seed(today: date, timezone: str, reset: bool) -> None:
    exists = world_path().exists()
    if exists and not reset:
        raise ConfigError(
            "The sample world already exists. To replace its documents, emails and tracker rows, "
            "run: uv run daily-ops seed --reset"
        )
    credentials = load_credentials(SEEDER_TOKEN, SEEDER_SCOPES, "seeder")

    def service(name: str, version: str):
        http = google_auth_httplib2.AuthorizedHttp(credentials, http=httplib2.Http(timeout=30))
        return build(name, version, http=http, static_discovery=True)

    writer = SeedWriter(
        service("gmail", "v1"), service("drive", "v3"), service("sheets", "v4"), today, timezone
    )
    if exists:
        world = load_world()
        writer.clear_world(world)
    else:
        world = writer.create_world()
        # Saved before the slow part, so a failed seed can be repeated with --reset.
        write_private(world_path(), json.dumps(world, indent=2))
    scenario = build_scenario(today)
    writer.write(scenario, world)
    print(
        f"Seeded {len(scenario.clients)} clients, {len(scenario.tasks)} tasks, "
        f"{len(scenario.threads)} email threads, {len(scenario.transcripts)} transcripts and "
        f"{len(scenario.deliverables)} deliverables for {today}."
    )
