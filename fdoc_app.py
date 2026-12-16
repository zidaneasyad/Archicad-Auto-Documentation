"""Furniture Auto Documentation: the window. Start it from the Tapir menu, or:  python fdoc_app.py [--sample Minibar]"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fdoc import ui                                                    # noqa: E402

a = argparse.ArgumentParser()
a.add_argument("--host")                                               # Tapir passes host and port
a.add_argument("--port", type=int)
a.add_argument("--sample", help="open a saved sample instead of the selection")
args, _ = a.parse_known_args()
ui.run(args.port, args.sample)
