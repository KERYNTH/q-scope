"""Create a user from the command line.

    uv run python -m app.cli.create_user --email you@example.com --role admin

The password is read from a hidden prompt (asked twice), or from the environment variable
named by --password-from-env for automation. It is never accepted as a command-line argument,
so it cannot end up in shell history or process listings.
"""

import argparse
import getpass
import os
import sys

from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.models.user import USER_ROLES
from app.repositories.audit_log_repository import AuditLogRepository
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService
from app.services.user_service import UserCreationError, UserService


def parse_arguments(argument_list: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a Q-Scope user.", allow_abbrev=False)
    parser.add_argument("--email", required=True)
    parser.add_argument("--role", choices=USER_ROLES, default="researcher")
    parser.add_argument(
        "--password-from-env",
        metavar="VARIABLE_NAME",
        help="read the password from this environment variable instead of prompting",
    )
    return parser.parse_args(argument_list)


def read_password(environment_variable_name: str | None) -> str:
    if environment_variable_name:
        password = os.environ.get(environment_variable_name)
        if not password:
            raise UserCreationError(f"environment variable {environment_variable_name} is not set")
        return password
    first_entry = getpass.getpass("Password: ")
    if first_entry != getpass.getpass("Repeat password: "):
        raise UserCreationError("passwords do not match")
    return first_entry


def main(argument_list: list[str] | None = None) -> int:
    arguments = parse_arguments(argument_list)
    try:
        password = read_password(arguments.password_from_env)
        with Session(get_engine(), expire_on_commit=False) as database_session:
            user_service = UserService(
                database_session,
                UserRepository(database_session),
                AuditService(AuditLogRepository(database_session)),
            )
            user = user_service.create_user(
                email=arguments.email, password=password, role=arguments.role
            )
    except UserCreationError as error:
        print(f"Could not create user: {error}", file=sys.stderr)
        return 1
    print(f"Created {user.role} {user.email} ({user.user_id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
