#!/bin/bash
# Start script: ensure we run from Webapp root and activate the venv, then run the app
set -e
cd "$(dirname "$0")"
if [ -f "venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  source venv/bin/activate
fi
python3 system/loginPage.py
