"""Writes the scenario into the Google test account, and moves it forward one day at a time.

No AI model is involved here, so it uses the normal Google APIs. Emails are placed in the
mailbox with messages.insert: nothing is sent to anyone.
"""

import base64
from collections.abc import Callable
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from functools import partial
from zoneinfo import ZoneInfo

import google_auth_httplib2
import httplib2
from googleapiclient.discovery import build
from googleapiclient.http import MediaInMemoryUpload

from daily_ops.config import WORLD, ConfigError, load_world, read_private, save_world
from daily_ops.google_auth import SCOPE_PREFIX, load_credentials
from daily_ops.messages import LOG_COLUMNS, TODAY_COLUMNS
from daily_ops.tracker import CLIENT_COLUMNS, TASK_COLUMNS, VA_COLUMNS, rows_by_name
from seeder.days import CYCLE_DAYS, Day, SeedReply, build_days
from seeder.scenario import AGENCY, Scenario, SeedEmail, SeedTask, SeedThread, build_scenario

SEEDER_TOKEN = "google_token_seeder.json"
SEEDER_SCOPES = [
    SCOPE_PREFIX + "drive.file",  # only files the seeder itself created, the Sheet included
    SCOPE_PREFIX + "gmail.modify",  # insert sample emails, and trash them on --reset
]
SPREADSHEET_NAME = "Lantern Ops tracker (simulated)"
ROOT_FOLDER_NAME = "Lantern Ops clients (simulated)"
LABEL_NAME = "daily-ops-seed"
RETRIES = 4  # 429 and 5xx are retried with backoff by the library

GOOGLE_DOC = "application/vnd.google-apps.document"
GOOGLE_FOLDER = "application/vnd.google-apps.folder"


class SeedWriter:
    def __init__(self, gmail, drive, sheets, start: date, timezone: str):
        self.gmail = gmail
        self.drive = drive
        self.sheets = sheets
        self.start = start  # the first day of the current 10-day cycle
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
        """The first day. world["made"] collects the Google id of everything created."""
        made = world["made"] = {}
        folders = {}
        for client in scenario.clients:
            folder = self.create_folder(client.name, world["root_folder_id"])
            folders[client.id] = {
                "transcripts": self.create_folder("Transcripts", folder),
                "deliverables": self.create_folder("Deliverables", folder),
            }
        for document in scenario.transcripts:
            folder = folders[document.client]["transcripts"]
            made[document.key] = self.create_document(document, folder)
        for document in scenario.deliverables:
            folder = folders[document.client]["deliverables"]
            made[document.key] = self.create_document(document, folder)
        for thread in scenario.threads:
            made[thread.key] = self.insert_thread(thread, world["label_id"], self.start)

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
        task_rows = [task_row(task, made) for task in scenario.tasks]
        self.write_tab(spreadsheet_id, "Clients", [CLIENT_COLUMNS, *client_rows])
        self.write_tab(spreadsheet_id, "VAs", [VA_COLUMNS, *map(list, scenario.vas)])
        self.write_tab(spreadsheet_id, "Tasks", [TASK_COLUMNS, *task_rows])

    def apply_day(self, number: int, day: Day, world: dict, save: Callable[[], None]) -> None:
        """Add one scripted day. If it stops halfway, running it again adds only what is missing.

        save() stores the world. It runs after each new document or email, so none is made twice.
        """
        made, today = world["made"], self.start + timedelta(days=number)
        rows = rows_by_name(self.read_tab(world, "Clients"), CLIENT_COLUMNS, "Clients")
        clients = {row["client id"]: row for row in rows}

        def once(key: str, create: Callable[[], str]) -> None:
            if key not in made:
                made[key] = create()
                save()

        for column, documents in [
            ("transcript folder", day.transcripts),
            ("deliverables folder", day.deliverables),
        ]:
            for document in documents:
                folder = clients[document.client][column]
                once(document.key, partial(self.create_document, document, folder))
        for thread in day.threads:
            once(thread.key, partial(self.insert_thread, thread, world["label_id"], today))
        for reply in day.replies:
            once(reply.key, partial(self.insert_reply, reply, world, today))
        self.update_tasks(day, world, today)

    def update_tasks(self, day: Day, world: dict, today: date) -> None:
        """Change rows by task id. Rows and columns this script doesn't mention stay as they are."""
        current = self.read_tab(world, "Tasks")
        rows = rows_by_name(current, TASK_COLUMNS, "Tasks")  # leaves out blank rows
        by_id = {row["task id"]: row for row in rows}
        for update in day.updates:
            row = by_id.get(update.id)
            if row is None:
                continue  # a person deleted this row, so there is nothing to change
            row["status"] = update.status
            row["completion note"] = update.completion_note
            row["last update"] = (today - timedelta(days=1)).isoformat()
            if update.deliverable:
                row["deliverable link"] = document_link(world["made"][update.deliverable])
        for task in day.new_tasks:
            if task.id not in by_id:
                cells = task_row(task, world["made"])
                rows.append(dict(zip(TASK_COLUMNS, cells, strict=True)))
        header = [cell.strip() for cell in current[0]]
        values = [header, *[[row.get(column, "") for column in header] for row in rows]]
        # Blanks over what is left below. Clearing the tab first could leave it empty after a crash.
        values += [[""] * len(header)] * max(0, len(current) - len(values))
        self.write_cells(world["spreadsheet_id"], "Tasks", values)

    def read_tab(self, world: dict, tab: str) -> list[list[str]]:
        values = self.sheets.spreadsheets().values()
        get = values.get(spreadsheetId=world["spreadsheet_id"], range=f"{tab}!A1:Z1000")
        return get.execute(num_retries=RETRIES).get("values", [])

    def write_tab(self, spreadsheet_id: str, tab: str, rows: list[list[str]]) -> None:
        values = self.sheets.spreadsheets().values()
        clear = values.clear(spreadsheetId=spreadsheet_id, range=f"{tab}!A1:Z1000", body={})
        clear.execute(num_retries=RETRIES)
        self.write_cells(spreadsheet_id, tab, rows)

    def write_cells(self, spreadsheet_id: str, tab: str, rows: list[list[str]]) -> None:
        # RAW keeps "2026-01-31" as text. Otherwise Sheets would turn it into a local date format.
        update = (
            self.sheets.spreadsheets()
            .values()
            .update(
                spreadsheetId=spreadsheet_id,
                range=f"{tab}!A1",
                valueInputOption="RAW",
                body={"values": rows},
            )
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

    def insert_thread(self, thread: SeedThread, label_id: str, today: date) -> str:
        """Returns Gmail's id for the thread."""
        thread_id, references = "", []
        for number, email in enumerate(thread.messages):
            message_id = self.message_id(thread.key, number)
            subject = ("Re: " if number else "") + thread.subject
            thread_id = self.insert_email(
                email, subject, message_id, references, thread_id, label_id, today
            )
            references.append(message_id)
        return thread_id

    def insert_reply(self, reply: SeedReply, world: dict, today: date) -> str:
        """Add an email to a thread from an earlier day."""
        return self.insert_email(
            reply.email,
            f"Re: {reply.subject}",
            self.message_id(reply.key, 0),
            [self.message_id(reply.thread, 0)],
            world["made"][reply.thread],
            world["label_id"],
            today,
        )

    def message_id(self, key: str, number: int) -> str:
        return f"<{key}-{number}-{self.start:%Y%m%d}@seed.example>"

    def insert_email(
        self,
        email: SeedEmail,
        subject: str,
        message_id: str,
        references: list[str],
        thread_id: str,
        label_id: str,
        today: date,
    ) -> str:
        message = EmailMessage()
        message["From"] = email.sender
        message["To"] = email.to
        message["Subject"] = subject
        message["Date"] = datetime.combine(
            today - timedelta(days=email.days_ago),
            datetime.strptime(email.time, "%H:%M").time(),
            self.timezone,
        )
        message["Message-ID"] = message_id
        if references:  # Gmail only groups messages that refer to each other
            message["In-Reply-To"] = references[-1]
            message["References"] = " ".join(references)
        message.set_content(email.body)

        folder = "SENT" if email.sender == AGENCY else "INBOX"
        body = {
            "raw": base64.urlsafe_b64encode(message.as_bytes()).decode(),
            "labelIds": [folder, label_id],
            **({"threadId": thread_id} if thread_id else {}),
        }
        messages = self.gmail.users().messages()
        insert = messages.insert(userId="me", body=body, internalDateSource="dateHeader")
        return insert.execute(num_retries=RETRIES)["threadId"]


def document_link(file_id: str) -> str:
    return f"https://docs.google.com/document/d/{file_id}/edit"


def task_row(task: SeedTask, made: dict[str, str]) -> list[str]:
    """The cells of one new row, in the order of TASK_COLUMNS."""
    file_id = made.get(task.deliverable, "this-file-was-deleted")  # "broken" is never made
    return [
        task.id,
        task.client,
        task.request,
        task.assignee,
        task.status,
        task.created.isoformat(),
        task.due.isoformat(),
        task.last_update.isoformat(),
        document_link(file_id) if task.deliverable else "",
        task.completion_note,
    ]


def connect(start: date, timezone: str) -> SeedWriter:
    credentials = load_credentials(SEEDER_TOKEN, SEEDER_SCOPES, "seeder")

    def service(name: str, version: str):
        http = google_auth_httplib2.AuthorizedHttp(credentials, http=httplib2.Http(timeout=30))
        return build(name, version, http=http, static_discovery=True)

    gmail, drive, sheets = service("gmail", "v1"), service("drive", "v3"), service("sheets", "v4")
    return SeedWriter(gmail, drive, sheets, start, timezone)


def seed(today: date, timezone: str, reset: bool) -> str:
    """Write the first day of the sample world. Returns what was done."""
    exists = read_private(WORLD) is not None
    if exists and not reset:
        raise ConfigError(
            "The sample world already exists. To replace its documents, emails and tracker rows, "
            "run: uv run daily-ops seed --reset"
        )
    writer = connect(today, timezone)
    if exists:
        world = load_world()
        world.pop("start", None)  # so a reset that stops halfway starts over next time
        save_world(world)
        writer.clear_world(world)
    else:
        world = writer.create_world()
        # Saved before the slow part, so a failed seed can be repeated with --reset.
        save_world(world)
    scenario = build_scenario(today)
    writer.write(scenario, world)
    world |= {"start": today.isoformat(), "day": 0}
    save_world(world)
    return (
        f"Seeded {len(scenario.clients)} clients, {len(scenario.tasks)} tasks, "
        f"{len(scenario.threads)} email threads, {len(scenario.transcripts)} transcripts and "
        f"{len(scenario.deliverables)} deliverables for {today}."
    )


def advance(today: date, timezone: str) -> str:
    """Bring the sample world to today, including days that were missed. Safe to run twice."""
    world = load_world()
    if "start" not in world:
        return seed(today, timezone, reset=True)
    start = date.fromisoformat(world["start"])
    number = (today - start).days
    if number >= CYCLE_DAYS:
        return seed(today, timezone, reset=True)
    if number <= world["day"]:
        return f"The sample world is already at day {world['day']} of the cycle."
    writer, days = connect(start, timezone), build_days(start)
    for missing in range(world["day"] + 1, number + 1):
        writer.apply_day(missing, days[missing - 1], world, lambda: save_world(world))
        world["day"] = missing
        save_world(world)
    return f"The sample world is now at day {number} of the cycle that began on {start}."
