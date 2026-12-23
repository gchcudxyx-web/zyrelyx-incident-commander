"""Vercel serverless entry point.

Vercel's Python builder detects the function by statically scanning this
file for a ``handler`` class definition (a ``BaseHTTPRequestHandler``
subclass). An imported alias (``from ... import Handler as handler``) is
not detected and the file gets served as static source instead, so the
class is defined explicitly here.

Only ``/api/*`` is rewritten to this function (see ``vercel.json``); the
web UI is served statically from ``public/``. The rewrite passes the
original path as ``__path`` so routing inside ``Handler`` sees the real
request path regardless of how the platform rewrites the URL.
"""

import os
import sys
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from incident_commander.server import Handler  # noqa: E402


class handler(Handler):
    """Vercel entry point: restore the original path, then route as usual."""

    def _restore_path(self) -> None:
        parsed = urlparse(self.path)
        original = parse_qs(parsed.query).get("__path", [None])[0]
        if original:
            self.path = original

    def do_GET(self) -> None:  # noqa: N802 (stdlib naming)
        self._restore_path()
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802 (stdlib naming)
        self._restore_path()
        super().do_POST()
