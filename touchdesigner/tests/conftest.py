import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TD_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(TD_DIR)
SCRIPTS = os.path.join(TD_DIR, "scripts")
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, HERE)
