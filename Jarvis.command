#!/bin/bash
export MallocStackLogging=0
export MallocNanoZone=0
cd "$(dirname "$0")"
exec "./venv/bin/python" start.py
