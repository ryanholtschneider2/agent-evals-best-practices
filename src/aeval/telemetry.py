"""Logfire instrumentation helpers.

Every eval run is wrapped in a logfire span. When `LOGFIRE_TOKEN` is
set, traces flow to Logfire's hosted backend; otherwise logfire is a
quiet no-op (`send_to_logfire='if-token-present'`).

Each project under test gets a **marker** — the `service_name` plus
per-span `project` / `tier` / `case` attributes. That marker is what
distinguishes runs in Logfire when many projects share one `aeval`
install.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Iterator

try:
    import logfire as _logfire
    HAVE_LOGFIRE = True
except ImportError:
    HAVE_LOGFIRE = False
    _logfire = None  # type: ignore[assignment]


_CONFIGURED = False


def configure(
    *,
    service_name: str = "aeval",
    project: str | None = None,
    scrub_callback: Any | None = None,
) -> None:
    """Idempotent Logfire configure. `project` suffixes the service name
    so multiple projects from one process don't collide
    ('aeval.todo-cli-full', 'aeval.weather-board', …)."""
    global _CONFIGURED
    if _CONFIGURED or not HAVE_LOGFIRE:
        return
    name = f"{service_name}.{project}" if project else service_name
    kwargs: dict[str, Any] = {
        "service_name": name,
        "send_to_logfire": "if-token-present",
    }
    if scrub_callback is not None:
        try:
            from logfire import ScrubbingOptions
            kwargs["scrubbing"] = ScrubbingOptions(callback=scrub_callback)
        except Exception:  # noqa: BLE001
            pass
    _logfire.configure(**kwargs)
    _CONFIGURED = True


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[None]:
    """Wrap a block in a logfire span. No-op when logfire isn't installed."""
    if not HAVE_LOGFIRE:
        yield
        return
    with _logfire.span(name, **attributes):
        yield


def has_token() -> bool:
    return bool(os.getenv("LOGFIRE_TOKEN"))
