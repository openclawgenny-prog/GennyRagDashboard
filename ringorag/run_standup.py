#!/usr/bin/env python3
"""
run_standup.py — Thin wrapper around standup_start.py.

This is the entry point called by cron at 09:00 Mon–Fri.
All logic lives in standup_start.py. Emails are sent from ringo_standup@agentmail.to.

Usage:
    python3 run_standup.py [--dry-run]
"""

import sys
import subprocess

if __name__ == "__main__":
    script = "/home/andrei/.openclaw/workspace/ringorag/standup_start.py"
    result = subprocess.run([sys.executable, script] + sys.argv[1:])
    sys.exit(result.returncode)
