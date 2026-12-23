"""The IFC type of the selection. Archicad 30 has no command that sets it: the type follows the element's classification
(Archicad Classification: item "Furniture" -> IfcFurnishingElement, also on a Slab or a Wall). So this changes the
classification only, never geometry, layer, ID or properties, and keeps the old classification of each element to undo.
Items are found in the open project by name, never by GUID; the result is checked by reading the IFC type back.
"""
from __future__ import annotations

from . import read
from .tapir import Tapir, TapirError

KEEP = "Keep as they are"
# label -> (IFC type that follows, classification item id in the Archicad Classification)
CHOICES = {read.FURNITURE: ("IfcFurnishingElement", "Furniture"), "Sanitary or lighting": ("IfcFlowTerminal", "Flow Terminal"),
           "Door": ("IfcDoor", "Door"), "Covering": ("IfcCovering", "Covering"),
           "Wall": ("IfcWall", "Wall"), "Slab": ("IfcSlab", "Slab"), "Generic proxy": ("IfcBuildingElementProxy", "Building Element Proxy")}


def _items(ac: Tapir):
    """(system id, {item id text lower: item guid}) of the first classification system that has the items."""
    out = {}
    for s in ac.call("GetAllClassificationSystems")["classificationSystems"]:
        sid = s["classificationSystemId"]
        try:
            tree = ac.api("GetAllClassificationsInSystem", {"classificationSystemId": sid})["classificationItems"]
        except TapirError:
            continue
        stack = list(tree)
        while stack:
            c = stack.pop()
            c = c.get("classificationItem", c)
            out.setdefault(c["id"].lower(), c["classificationItemId"])
            stack += c.get("children", [])
        if "furniture" in out:
            return sid, out
    return None, out


def available(ac: Tapir) -> list[str]:
    """The choices this project's classification can resolve, Furniture first."""
    try:
        _, items = _items(ac)
    except (TapirError, KeyError):
        return [read.FURNITURE]
    return [k for k, (_, item) in CHOICES.items() if item.lower() in items] or [read.FURNITURE]


def wanted(choice: str) -> str:
    return CHOICES[choice][0]


def needs(parts: list[dict], choice: str) -> list[str]:
    """Guids of the parts whose IFC type is known and is not yet `choice` (pure). Parts with no type read are left alone."""
    if choice not in CHOICES:
        return []
    kind = read.FURNITURE if choice == read.FURNITURE else wanted(choice)
    return [p["guid"] for p in parts if p.get("ifc") and not read.ifc_matches(kind, p["ifc"])]


def _item_of(ac, guids, sid):
    got = ac.call("GetClassificationsOfElements", {"elements": [{"elementId": {"guid": g}} for g in guids],
                                                   "classificationSystemIds": [{"classificationSystemId": sid}]})["elementClassifications"]
    return [(c["classificationIds"][0].get("classificationItemId") or {}).get("guid") if c.get("classificationIds") else None for c in got]


def _put(ac, guids, sid, items):
    """Set (item guid or None for unclassified) on each element; returns [error text or ""]."""
    data = []
    for g, it in zip(guids, items):
        cid = {"classificationSystemId": sid}
        if it:
            cid["classificationItemId"] = {"guid": it}
        data.append({"elementId": {"guid": g}, "classificationId": cid})
    res = ac.call("SetClassificationsOfElements", {"elementClassifications": data}).get("executionResults", [])
    return [("" if r.get("success") else str(r.get("error", {}).get("message", "refused"))[:100]) for r in res] if res else [""] * len(guids)


def _types(ac, guids):
    return [t.get("ifcType", "") for t in ac.call("GetIFCTypeOfElements", {"elements": [{"elementId": {"guid": g}} for g in guids]})["elementIFCTypes"]]


def convert(ac: Tapir, guids: list[str], choice: str, batch: int = 50) -> dict:
    """Classify `guids` as `choice`, read the IFC type back, and put the old classification back wherever it did not follow.
    Returns {"choice", "system", "old": {guid: old item guid or None}, "changed": [guid], "failed": {guid: reason}}."""
    out = {"choice": choice, "system": None, "old": {}, "changed": [], "failed": {}}
    if choice not in CHOICES or not guids:
        return out
    sid, items = _items(ac)
    item = items.get(CHOICES[choice][1].lower())
    if not sid or not item:
        out["failed"] = {g: f"the classification has no item {CHOICES[choice][1]!r}" for g in guids}
        return out
    out["system"], want = sid, wanted(choice)
    for i in range(0, len(guids), batch):
        some = guids[i:i + batch]
        old = _item_of(ac, some, sid)
        errs = _put(ac, some, sid, [item["guid"]] * len(some))
        now = _types(ac, some)
        for g, o, e, t in zip(some, old, errs, now):
            if e:
                out["failed"][g] = f"refused: {e}"
            elif not read.ifc_matches(read.FURNITURE if choice == read.FURNITURE else want, t):
                out["failed"][g] = f"the IFC type stayed {t or 'empty'} after the classification was set; the old one was put back"
                _put(ac, [g], sid, [o])
            else:
                out["old"][g] = o
                out["changed"].append(g)
    return out


def undo(ac: Tapir, record: dict) -> dict:
    """Put back the classifications of `record` (as returned by convert, merged in a manifest under "ifc"). Returns {guid: reason} of failures."""
    old, sid, bad = record.get("old", {}), record.get("system"), {}
    guids = list(old)
    for i in range(0, len(guids), 50):
        some = guids[i:i + 50]
        for g, e in zip(some, _put(ac, some, sid, [old[g] for g in some])):
            if e:
                bad[g] = e
    return bad
