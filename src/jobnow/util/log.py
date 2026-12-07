import sys
from collections.abc import Callable

from jobnow.util.time import iso_timestamp, utc_now

Log = Callable[[str], None]


def create_log(scope: str) -> Log:
    """Logs to stderr: stdout is reserved for the MCP stdio protocol."""

    def log(message: str) -> None:
        print(f"{iso_timestamp(utc_now())} [{scope}] {message}", file=sys.stderr, flush=True)

    return log
