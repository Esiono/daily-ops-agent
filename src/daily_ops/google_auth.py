"""Google sign-in: one OAuth client, two tokens.

The agent's token can read mail and files, edit Sheets, and send email only to its own account.
The seeder's token is another file with other scopes, and only the seeder package opens it.
"""

import json
from pathlib import Path

from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from daily_ops.config import ConfigError, config_dir, location, on_aws, read_private, write_private

SCOPE_PREFIX = "https://www.googleapis.com/auth/"
AGENT_SCOPES = [
    SCOPE_PREFIX + "gmail.readonly",
    SCOPE_PREFIX + "gmail.send.self",  # Google refuses any recipient except the account itself
    SCOPE_PREFIX + "drive.readonly",
    SCOPE_PREFIX + "spreadsheets",
]
AGENT_TOKEN = "google_token_agent.json"


def sign_in(token_name: str, scopes: list[str]) -> Path:
    """Open the consent page once and save a refresh token. A person runs this."""
    client_file = config_dir() / "google_client.json"
    if not client_file.exists():
        raise ConfigError(f"{client_file} does not exist. Download it from the Google console.")
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), scopes)
    try:
        credentials = flow.run_local_server(
            port=0,
            open_browser=False,  # WSL has no browser, so a person opens the printed URL
            authorization_prompt_message="Open this URL, signed in as the test account:\n\n{url}\n",
            access_type="offline",
            prompt="consent",  # without this Google can leave out the refresh token
        )
    except Warning as error:  # oauthlib raises this when some boxes were left unticked
        raise ConfigError(f"Tick every permission box on the consent page. ({error})") from error
    path = config_dir() / token_name
    write_private(path, credentials.to_json())
    return path


def load_credentials(token_name: str, scopes: list[str], who: str) -> Credentials:
    """Load a saved token, check its scopes are exactly the expected ones, and refresh it."""
    fix = f"Run: uv run daily-ops auth {who}"
    if on_aws():
        fix += " && uv run daily-ops push"  # a person signs in locally, then uploads the token
    text, where = read_private(token_name), location(token_name)
    if text is None:
        raise ConfigError(f"{where} does not exist. {fix}")
    data = json.loads(text)
    if set(data.get("scopes") or []) != set(scopes):
        raise ConfigError(f"{where} has different permissions than the {who} needs. {fix}")
    credentials = Credentials.from_authorized_user_info(data)
    try:
        credentials.refresh(Request())
    except RefreshError as error:  # revoked or expired: trying again can't help
        raise ConfigError(f"Google rejected the saved sign-in in {token_name}. {fix}") from error
    except TransportError as error:
        raise ConfigError("Could not reach Google to sign in. Check the network.") from error
    return credentials
