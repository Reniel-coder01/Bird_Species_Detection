#!/usr/bin/env python3
"""
Wrapper script to run the Flask app from the Webapp root directory.
Usage: python3 run.py
"""
import subprocess
import sys
import os

# Change to system directory
system_dir = os.path.join(os.path.dirname(__file__), 'system')
os.chdir(system_dir)

# Run loginPage.py
subprocess.run([sys.executable, 'loginPage.py'])
