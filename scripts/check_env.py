"""Read-only check: is the target project open, and does it have everything the config names?

    python scripts/check_env.py [config/test.json]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fdoc.tapir import Tapir  # noqa: E402

TYPES = ("Wall", "Slab", "Column", "Beam", "Shell", "Morph")


def main() -> int:
    cfg = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "config/test.json").read_text("utf-8"))
    ac = Tapir.for_project(cfg["project"])          # by name, never by port
    print(f"project {cfg['project']} on port {ac.port}")
    missing = 0

    def check(label, name, have, planned=False):
        nonlocal missing
        ok = name in have
        missing += not ok and not planned
        print(f"  {'ok     ' if ok else 'planned' if planned else 'MISSING'} {label}: {name!r}")

    def attrs(kind):
        return {a["name"]: a.get("index") for a in ac.call("GetAttributesByType", {"attributeType": kind})["attributes"]}

    layers, v = attrs("Layer"), cfg["views"]
    for k, n in cfg["layers"].items():
        check(f"layer {k}", n, layers)
    check("layer combination", v["layer_combination"], attrs("LayerCombination"), "layer_combination_status" in v)
    check("pen set", v["pen_set"], attrs("PenTable"))
    check("graphic override", v["graphic_override"],
          [g["name"] for g in ac.call("GetGraphicOverrideCombinations")["graphicOverrideCombinations"]])
    mvo = [m["name"] for m in ac.call("GetModelViewOptions")["modelViewOptions"]]
    check("MVO plan", v["mvo_plan"], mvo)
    check("MVO section", v["mvo_section"], mvo)
    for k, n in cfg["favorites"].items():
        check(f"favorite {k}", n, ac.call("GetFavoritesByType", {"elementType": k.capitalize()})["favorites"])

    by_index = {i: n for n, i in layers.items()}
    live = []
    for t in TYPES:
        ac.call("ChangeWindow", {"windowType": "FloorPlan"})  # a section window lists only its own parts
        els = ac.call("GetElementsByType", {"elementType": t})["elements"]
        live += zip(els, ac.details(els) if els else [])
    for name, prefix in cfg["pilots"].items():
        hit = [(e, d) for e, d in live if d.get("id", "").startswith(prefix)]
        if not hit:
            missing += 1
            print(f"  MISSING pilot {name} ({prefix})")
            continue
        boxes = [b["boundingBox3D"] for b in
                 ac.call("Get3DBoundingBoxes", {"elements": [e for e, _ in hit]})["boundingBoxes3D"]]
        size = [round(1000 * (max(b[a + "Max"] for b in boxes) - min(b[a + "Min"] for b in boxes))) for a in "xyz"]
        kinds = {t: sum(d["type"] == t for _, d in hit) for t in TYPES if any(d["type"] == t for _, d in hit)}
        on = sorted({by_index.get(d["layerIndex"], "?") for _, d in hit})
        print(f"  ok      pilot {name}: {len(hit)} elements {kinds}, {size[0]} x {size[1]} x {size[2]} mm, layers {on}")
    print("READY" if not missing else f"{missing} missing")
    return bool(missing)


if __name__ == "__main__":
    sys.exit(main())
