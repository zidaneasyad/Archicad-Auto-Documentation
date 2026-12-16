"""Save the open window of the test project as out/<name>.png."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fdoc.tapir import Tapir                                           # noqa: E402
p = Path(__file__).resolve().parents[1] / "out" / f"{sys.argv[1]}.png"
print(Tapir.for_project("test").call("SaveCurrentWindowAsImage", {"imageFilePath": p.as_posix()}))
