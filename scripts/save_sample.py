"""Copy a piece of furniture out of Archicad so the window can be tried without it. Read only.

python scripts/save_sample.py <project> <sample name> <id prefix> [more prefixes]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fdoc import read                                                  # noqa: E402
from fdoc.tapir import Tapir                                           # noqa: E402

project, name, *prefix = sys.argv[1:]
ac = Tapir.for_project(project)
els = ac.api("GetAllElements")["elements"]          # Archicad's own command: lists the model from any window
det = ac.call("GetDetailsOfElements", {"elements": els, "fields": ["elementId", "type", "id"]})["detailsOfElements"]
ids = [e for e, d in zip(els, det) if d.get("id", "").startswith(tuple(prefix))]
p = read.parts(ac, ids)
near = read.around(ac, p) if p else []
print(name, len(ids), "elements,", len(p), "with a body ->", read.save_sample(name, p, read.styles(ac), near).name,
      f"{len(near)} elements around it")
