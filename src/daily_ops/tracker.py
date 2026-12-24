"""The tracker Sheet as plain Python objects: clients, assistants and tasks."""

from dataclasses import dataclass
from datetime import date

# Column names in row 1 of each tab. Rows are read by name, so column order can change.
CLIENT_COLUMNS = [
    "client id",
    "name",
    "email domain",
    "transcript folder",
    "deliverables folder",
    "services",
    "VA",
    "notes",
]
VA_COLUMNS = ["name", "skills", "daily capacity"]
TASK_COLUMNS = [
    "task id",
    "client",
    "request",
    "assignee",
    "status",
    "created",
    "due",
    "last update",
    "deliverable link",
    "completion note",
]
STATUSES = {"open", "in progress", "blocked", "done"}


@dataclass(frozen=True)
class Client:
    id: str
    name: str
    email_domain: str
    transcript_folder: str  # Drive folder id
    deliverables_folder: str  # Drive folder id
    services: str
    va: str
    notes: str


@dataclass(frozen=True)
class VA:
    name: str
    skills: str
    daily_capacity: str


@dataclass(frozen=True)
class Task:
    id: str
    client_id: str
    request: str
    assignee: str
    status: str
    created: date
    due: date
    last_update: date
    deliverable_link: str
    completion_note: str


@dataclass(frozen=True)
class Tracker:
    clients: list[Client]
    vas: list[VA]
    tasks: list[Task]
    warnings: list[str]  # rows that could not be read, for a person to fix


def rows_by_name(values: list[list], columns: list[str], tab: str) -> list[dict[str, str]]:
    """Turn raw cells into one dict per row. Missing trailing cells become ""."""
    header = [str(cell).strip() for cell in values[0]] if values else []
    missing = [column for column in columns if column not in header]
    if missing:
        raise ValueError(f"The {tab} tab has no column named {missing}")
    rows = []
    for cells in values[1:]:
        padded = [str(cell).strip() for cell in cells] + [""] * (len(header) - len(cells))
        if any(padded):
            rows.append(dict(zip(header, padded, strict=False)))
    return rows


def parse_task(row: dict[str, str]) -> Task:
    status = row["status"].lower()
    if status not in STATUSES:
        raise ValueError(f"unknown status {row['status']!r}")
    return Task(
        id=row["task id"],
        client_id=row["client"],
        request=row["request"],
        assignee=row["assignee"],
        status=status,
        created=date.fromisoformat(row["created"]),
        due=date.fromisoformat(row["due"]),
        last_update=date.fromisoformat(row["last update"]),
        deliverable_link=row["deliverable link"],
        completion_note=row["completion note"],
    )


def parse_tracker(client_cells: list, va_cells: list, task_cells: list) -> Tracker:
    """A task row a person mistyped is skipped and reported; it doesn't stop the run."""
    clients = [
        Client(*(row[column] for column in CLIENT_COLUMNS))
        for row in rows_by_name(client_cells, CLIENT_COLUMNS, "Clients")
    ]
    vas = [
        VA(*(row[column] for column in VA_COLUMNS))
        for row in rows_by_name(va_cells, VA_COLUMNS, "VAs")
    ]
    client_ids = {client.id for client in clients}
    tasks, warnings = [], []
    for row in rows_by_name(task_cells, TASK_COLUMNS, "Tasks"):
        try:
            task = parse_task(row)
        except ValueError as error:
            warnings.append(f"Task {row['task id'] or '(no id)'} was skipped: {error}")
            continue
        if task.client_id not in client_ids:
            warnings.append(f"Task {task.id} was skipped: no client {task.client_id!r}")
        elif task.id in {other.id for other in tasks}:
            warnings.append(f"Task {task.id} appears twice; only the first row was used")
        else:
            tasks.append(task)
    return Tracker(clients, vas, tasks, warnings)
