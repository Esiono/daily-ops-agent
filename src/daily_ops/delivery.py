"""Deliver a finished run to the Sheet, email and Telegram, each message at most once."""

from daily_ops import telegram
from daily_ops.config import on_aws
from daily_ops.google_mcp import GoogleDown, GoogleError, GoogleMCP
from daily_ops.messages import (
    LOG_COLUMNS,
    TODAY_COLUMNS,
    email_text,
    log_row,
    telegram_text,
    today_rows,
)
from daily_ops.records import RunRecord

LAST_COLUMN = "M"  # the 13th column, for the 13 TODAY_COLUMNS
CHANNELS = ("sheet", "email", "telegram")


class Delivery:
    def __init__(self, google: GoogleMCP, spreadsheet_id: str, secrets: dict[str, str]):
        self.google = google
        self.spreadsheet_id = spreadsheet_id
        self.secrets = secrets  # the only place recipients come from

    def read_tab(self, tab: str) -> list[list[str]]:
        arguments = {"spreadsheetId": self.spreadsheet_id, "range": f"{tab}!A1:Z1000"}
        values = self.google.call("sheets", "get_values", arguments).get("values", [])
        return [[str(cell) for cell in row] for row in values]

    def write_cells(self, cells: str, rows: list[list[str]]) -> None:
        arguments = {"spreadsheetId": self.spreadsheet_id, "range": cells, "values": rows}
        self.google.call("sheets", "update_values", arguments)

    def read_feedback(self, same_day: bool) -> list[dict]:
        """What people wrote in Today's Feedback column, with the row it is about.

        same_day says whether the tab holds an earlier run of today or an older day.
        """
        header, *rows = self.read_tab("Today") or [[]]
        if header != TODAY_COLUMNS:
            return []  # the tab as the seeder leaves it, or changed by hand
        padded = [row + [""] * (len(header) - len(row)) for row in rows]
        named = [dict(zip(TODAY_COLUMNS, row, strict=False)) for row in padded if row[-1].strip()]
        return [
            {
                "date": row["date"],
                "type": row["type"],
                "client": row["client"],
                "title": row["title"].removeprefix("'"),  # added by safe_cell
                "feedback": row["Feedback"].removeprefix("'"),
                "same_day": same_day,
            }
            for row in named
        ]

    def write_today(self, record: RunRecord, names: dict[str, str]) -> None:
        """Replace the tab in one write, with blanks over rows left from the last run."""
        rows = today_rows(record, names)
        leftover = len(self.read_tab("Today")) - len(rows)
        rows += [[""] * len(TODAY_COLUMNS)] * max(0, leftover)
        self.write_cells(f"Today!A1:{LAST_COLUMN}{len(rows)}", rows)

    def write_log(self, record: RunRecord) -> None:
        rows = self.read_tab("Log") or [LOG_COLUMNS]
        self.write_cells(f"Log!A{len(rows) + 1}:H{len(rows) + 1}", [log_row(record)])

    def send_email(self, record: RunRecord, names: dict[str, str]) -> None:
        url = f"https://docs.google.com/spreadsheets/d/{self.spreadsheet_id}/edit"
        subject, body = email_text(record, names, url)
        to = [self.secrets["SUMMARY_EMAIL_TO"]]
        self.google.call("gmail", "send_message", {"to": to, "subject": subject, "body": body})

    def send_telegram(self, record: RunRecord, names: dict[str, str]) -> None:
        message = {
            "chat_id": self.secrets["TELEGRAM_CHAT_ID"],
            "text": telegram_text(record, names),  # no parse_mode, so it is shown as plain text
            "link_preview_options": {"is_disabled": True},
        }
        telegram.call(self.secrets["TELEGRAM_BOT_TOKEN"], "sendMessage", message)


def deliver(record: RunRecord, names: dict[str, str], delivery: Delivery, save) -> list[str]:
    """Try every channel, even after one fails. Returns the problems.

    save() stores the record. It runs before and after each send: if the program dies in
    between, the next run finds "sending" and does not send again.
    """
    problems = []
    steps = {
        "sheet": delivery.write_today,
        "email": delivery.send_email,
        "telegram": delivery.send_telegram,
    }
    for channel, send in steps.items():
        state = record.deliveries.get(channel)
        if channel != "sheet":  # writing the same rows again is harmless, sending again is not
            if state == "sent":
                continue
            if state == "sending":
                problems.append(unclear(channel))
                continue
        record.deliveries[channel] = "sending"
        save()
        try:
            send(record, names)
            record.deliveries[channel] = "sent"
        except (GoogleDown, telegram.TelegramUnclear) as error:
            # It may have arrived, so the state stays "sending".
            problems.append(f"{error}. {unclear(channel)}")
        except (GoogleError, telegram.TelegramError) as error:
            record.deliveries[channel] = "failed"  # refused, so the next run may try again
            problems.append(f"{channel} was not delivered: {error}")
        save()
    return problems


def unclear(channel: str) -> str:
    if channel == "sheet":
        return "The Today tab may be out of date; the next run writes it again."
    where = "DAILY_OPS_STORE=aws " if on_aws() else ""
    return (
        f"The {channel} message may already have been sent. Check, and if it is not there run: "
        f"{where}uv run daily-ops run --resend {channel}"
    )
