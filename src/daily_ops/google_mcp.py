"""A small client for Google's own MCP servers (Gmail, Drive, Sheets).

Google's terms for AI tools say an AI-driven tool reaches Workspace data through these servers,
not through the REST APIs. MCP here is only the transport between our code and Google: Claude
never sees these tools. It sees the read-only tools in tools.py.
"""

import time

import requests
from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import AuthorizedSession

from daily_ops import audit
from daily_ops.config import ConfigError

PROTOCOL = "2026-07-28"
RETRY_STATUS = {429, 500, 502, 503, 504}
ATTEMPTS = 4
TIMEOUT_SECONDS = 30
SIGN_IN_AGAIN = "Run: uv run daily-ops auth agent"

# "v1self" only offers calls that need no approval prompt, which an unattended run can't answer.
# Only sending mail needs "v1".
READ_ENDPOINT = "v1self"
SEND_ENDPOINT = "v1"

# Everything this project calls. Anything else is refused before it reaches Google.
READ_TOOLS = {
    ("gmail", "search_threads"),
    ("gmail", "get_thread"),
    ("drive", "search_files"),
    ("drive", "get_file_metadata"),
    ("drive", "read_file_content"),
    ("sheets", "get_values"),
}
WRITE_TOOLS = {
    ("gmail", "send_message"),
    ("sheets", "update_values"),
    ("sheets", "batch_clear_values"),
}


# The person's tabs (Clients, VAs, Tasks) are never written, whatever the calling code asks for.
WRITABLE_TABS = ("Today!", "Log!")


class Refused(ValueError):
    """Our own code stopped a call before it left. It is a mistake in this program."""


class GoogleError(Exception):
    """Google refused a call. Trying again would give the same answer."""


class GoogleDown(GoogleError):
    """Google could not be reached, even after retries. Says nothing about the file itself."""


class GoogleMCP:
    def __init__(self, credentials, sleep=time.sleep, log=audit.write):
        self.session = AuthorizedSession(credentials)
        self.sleep = sleep
        self.log = log

    def call(self, server: str, tool: str, arguments: dict) -> dict:
        """Call one tool, return its structured result, and log the call however it ends."""
        result = "ok"
        try:
            return self._call(server, tool, arguments)
        except Exception as error:
            # Only the kind of error: Google's message could quote an email.
            result = "refused" if isinstance(error, Refused) else type(error).__name__
            raise
        finally:
            self.log(f"{server}.{tool}", audit.target(arguments), result)

    def _call(self, server: str, tool: str, arguments: dict) -> dict:
        if (server, tool) not in READ_TOOLS | WRITE_TOOLS:
            raise Refused(f"{server}.{tool} is not on the list of allowed calls")
        if server == "sheets" and (server, tool) in WRITE_TOOLS:
            ranges = arguments.get("ranges") or [arguments.get("range", "")]
            if not all(cells.startswith(WRITABLE_TABS) for cells in ranges):
                raise Refused(f"The agent may only write to Today and Log, not {ranges}")
        # A write that timed out may have happened. Repeating it could send two emails.
        attempts = ATTEMPTS if (server, tool) in READ_TOOLS else 1
        for attempt in range(1, attempts + 1):
            try:
                response = self._post(server, tool, arguments)
            except RefreshError as error:  # the session renews an expired token by itself
                raise ConfigError(f"Google rejected the sign-in. {SIGN_IN_AGAIN}") from error
            except (requests.RequestException, TransportError) as error:
                problem = type(error).__name__
            else:
                if response.status_code not in RETRY_STATUS:
                    return self._result(server, tool, response)
                problem = f"HTTP {response.status_code}"
            if attempt < attempts:
                self.sleep(2**attempt)  # 2, 4, 8 seconds
        raise GoogleDown(f"{server}.{tool} failed after {attempts} attempt(s): {problem}")

    def _post(self, server: str, tool: str, arguments: dict) -> requests.Response:
        endpoint = SEND_ENDPOINT if tool == "send_message" else READ_ENDPOINT
        return self.session.post(
            f"https://{server}mcp.googleapis.com/mcp/{endpoint}",
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": PROTOCOL,
                "Mcp-Method": "tools/call",
                "Mcp-Name": tool,
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": tool,
                    "arguments": arguments,
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": PROTOCOL,
                        "io.modelcontextprotocol/clientInfo": {
                            "name": "daily-ops-agent",
                            "version": "0.1.0",
                        },
                        # Empty: nobody is there to answer an approval prompt.
                        "io.modelcontextprotocol/clientCapabilities": {},
                    },
                },
            },
            timeout=TIMEOUT_SECONDS,
        )

    def _result(self, server: str, tool: str, response: requests.Response) -> dict:
        try:
            body = response.json()
        except ValueError:
            raise GoogleError(f"{server}.{tool}: HTTP {response.status_code}, not JSON") from None
        result = body.get("result", {})
        if "error" in body or result.get("isError"):
            text = body.get("error", {}).get("message") or " ".join(
                part.get("text", "") for part in result.get("content", [])
            )
            if response.status_code == 401:
                raise ConfigError(f"Google rejected the sign-in. {SIGN_IN_AGAIN} ({text})")
            raise GoogleError(f"{server}.{tool}: {text}")
        if "structuredContent" not in result:
            raise GoogleError(f"{server}.{tool} returned no structured result")
        return result["structuredContent"]
