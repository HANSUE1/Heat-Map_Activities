"""Reusable persistent-browser + JSON-capture building blocks.

Optional dependency: playwright (see requirements-playwright.txt). Imports are
lazy (PEP 562) so `import core.interceptor` works without Playwright installed --
the rest of this project (server.py, ingest.py) is stdlib-only and must not gain
a hard dependency on a browser stack just by importing the capture filter.
"""
from typing import Any

_LAZY = {
    "ProxyConfig": "core.browser",
    "cdp_page": "core.browser",
    "get_or_create_page": "core.browser",
    "persistent_browser_context": "core.browser",
    "JsonResponseInterceptor": "core.interceptor",
    "scroll_until_idle": "core.scroller",
}

__all__ = list(_LAZY)


def __getattr__(name: str) -> Any:
    if name in _LAZY:
        import importlib

        return getattr(importlib.import_module(_LAZY[name]), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
