#!/usr/bin/env python3
"""Open this with Terminal to start Jarvis."""
import os
import sys

os.environ["MallocStackLogging"] = "0"
os.environ["MallocNanoZone"] = "0"
root = os.path.dirname(os.path.abspath(__file__))
python = os.path.join(root, "venv", "bin", "python")
main = os.path.join(root, "main.py")
os.chdir(root)

if not os.path.isfile(python):
    sys.exit("Missing venv. In Terminal run:  python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt")

os.execv(python, [python, main])
