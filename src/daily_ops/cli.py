"""Commands: auth, doctor."""

import argparse
import sys

from daily_ops.config import ConfigError
from daily_ops.doctor import CHECKS, WRITE_CHECKS, run_doctor
from daily_ops.google_auth import AGENT_SCOPES, AGENT_TOKEN, sign_in


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="daily-ops")
    commands = parser.add_subparsers(dest="command", required=True)
    auth = commands.add_parser("auth", help="sign in to Google once")
    auth.add_argument("who", choices=["agent"])
    doctor = commands.add_parser("doctor", help="check every connection")
    doctor.add_argument(
        "--write-test",
        action="store_true",
        help="also write and clear one Log cell, email the test account and message Telegram",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "doctor":
            return 0 if run_doctor(CHECKS | WRITE_CHECKS if args.write_test else CHECKS) else 1
        print(f"Saved {sign_in(AGENT_TOKEN, AGENT_SCOPES)}")
        return 0
    except ConfigError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
