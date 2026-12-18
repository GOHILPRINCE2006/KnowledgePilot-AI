import argparse
import getpass
import os
import sys

from app.db.session import get_session_factory
from app.services.platform_admin import (
    EmailAlreadyExistsError,
    SuperAdminAlreadyExistsError,
    bootstrap_super_admin,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Provision the initial KnowledgePilot AI SUPER_ADMIN account."
    )
    parser.add_argument("--email", help="Email address for the initial Super Admin.")
    parser.add_argument("--full-name", help="Full name for the initial Super Admin.")
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the initial password from standard input in non-interactive runs.",
    )
    return parser


def _resolve_credentials(args: argparse.Namespace) -> tuple[str, str, str]:
    interactive = sys.stdin.isatty()

    email = (args.email or "").strip()
    if not email:
        if not interactive:
            raise ValueError(
                "Missing required --email in non-interactive mode."
            )
        email = input("Super Admin email: ").strip()

    full_name = (args.full_name or "").strip()
    if not full_name:
        if not interactive:
            raise ValueError(
                "Missing required --full-name in non-interactive mode."
            )
        full_name = input("Super Admin full name: ").strip()

    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
        if not password:
            raise ValueError("No password received from standard input.")
    elif not interactive:
        password = os.getenv("BOOTSTRAP_SUPER_ADMIN_PASSWORD", "")
        if not password:
            raise ValueError(
                "Non-interactive mode requires --password-stdin or BOOTSTRAP_SUPER_ADMIN_PASSWORD."
            )
    else:
        password = getpass.getpass("Super Admin password: ")
        confirm = getpass.getpass("Confirm Super Admin password: ")
        if password != confirm:
            raise ValueError("Passwords do not match.")

    return email, full_name, password


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        email, full_name, password = _resolve_credentials(args)
    except (ValueError, EOFError, KeyboardInterrupt) as exc:
        print(f"Bootstrap aborted: {exc}", file=sys.stderr)
        return 1

    session_factory = get_session_factory()
    db = session_factory()
    try:
        user = bootstrap_super_admin(
            db,
            email=email,
            full_name=full_name,
            password=password,
        )
    except SuperAdminAlreadyExistsError as exc:
        print(str(exc))
        return 0
    except (EmailAlreadyExistsError, ValueError) as exc:
        print(f"Bootstrap failed: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    print(f"Initial SUPER_ADMIN provisioned for {user.email}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
