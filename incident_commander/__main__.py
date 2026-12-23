"""CLI: `python -m incident_commander serve|run <scenario>|list`."""
from __future__ import annotations

import argparse
import json
import sys

from .orchestrator import Orchestrator
from .scenarios import list_scenarios
from .server import serve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="incident-commander")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_serve = sub.add_parser("serve", help="start the Web UI + API")
    p_serve.add_argument("--host", default="0.0.0.0")
    p_serve.add_argument("--port", type=int, default=None)
    p_run = sub.add_parser("run", help="run one scenario headlessly, print JSON")
    p_run.add_argument("scenario_id")
    sub.add_parser("list", help="list scenarios")
    args = parser.parse_args(argv)

    if args.cmd == "serve":
        serve(args.host, args.port)
        return 0
    if args.cmd == "list":
        print(json.dumps(list_scenarios(), indent=2))
        return 0
    result = Orchestrator().run(args.scenario_id)
    print(json.dumps(result.to_dict(), indent=2))
    return 0 if result.status == "resolved" else 1


if __name__ == "__main__":
    sys.exit(main())
