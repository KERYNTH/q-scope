"""Create a local .env from .env.example, filling blank secrets with random values.

Never overwrites an existing .env. Run via `make setup`.
"""

import secrets
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_FILE = PROJECT_ROOT / ".env.example"
TARGET_FILE = PROJECT_ROOT / ".env"
KEYS_TO_GENERATE = ("POSTGRES_PASSWORD", "QSCOPE_JWT_SIGNING_KEY")
RANDOM_VALUE_BYTES = 36


def build_env_text(example_text: str) -> str:
    """Return the example text with blank generated keys replaced by random values."""
    output_lines = []
    for line in example_text.splitlines():
        key, separator, value = line.partition("=")
        if separator and key in KEYS_TO_GENERATE and not value.strip():
            line = f"{key}={secrets.token_urlsafe(RANDOM_VALUE_BYTES)}"
        output_lines.append(line)
    return "\n".join(output_lines) + "\n"


def main() -> int:
    if TARGET_FILE.exists():
        print(".env already exists; leaving it unchanged.")
        return 0
    TARGET_FILE.write_text(build_env_text(EXAMPLE_FILE.read_text(encoding="utf-8")), encoding="utf-8")
    print("Created .env with generated POSTGRES_PASSWORD and QSCOPE_JWT_SIGNING_KEY.")
    print("If a host port is already in use, edit the QSCOPE_*_HOST_PORT lines in .env.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
