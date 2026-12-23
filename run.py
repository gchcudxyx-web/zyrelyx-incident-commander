#!/usr/bin/env python3
"""Convenience entry point: `python3 run.py serve --port 8000`."""
import sys

from incident_commander.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
