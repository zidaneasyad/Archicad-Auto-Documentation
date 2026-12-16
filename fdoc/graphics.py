"""Graphic override that gives the sections the reference look: flat tones per material, dashed equipment."""
from __future__ import annotations

from .tapir import Tapir

GROUP = "FDOC"


def rgb(h: str) -> dict:
    return dict(zip(("red", "green", "blue"), (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))))


def _ids(ac: Tapir, what: str, key: str) -> dict[str, dict]:
    return {r["name"]: r[key] for r in ac.call(f"GetGraphicOverride{what}")[f"graphicOverride{what}"]}


def ensure(ac: Tapir, obj: dict, cfg: dict) -> str:
    """Rules first, then the combination. An existing one is kept as it is."""
    name = cfg["views"]["graphic_override"]
    if name in _ids(ac, "Combinations", "graphicOverrideCombinationId"):
        return "exists"
    dashed = next(a["attributeId"] for a in ac.call("GetAttributesByType", {"attributeType": "Line"})["attributes"]
                  if a["name"] == "Dashed")
    flat = next(a["attributeId"] for a in ac.call("GetAttributesByType", {"attributeType": "Fill"})["attributes"]
                if a["name"] == "Background")
    cut_only = {"cutFill": True, "coverFill": False, "draftingFill": False}
    uncut = {"cutSurface": False, "uncutSurface": True}
    rules = [{"name": f"FDOC - Equipment {p}", "criterion": {"elementIdIs": obj["prefix"] + p},
              "style": {"lineType": dashed, "fillBackgroundColor": rgb("#FFFFFF"), "surfaceColor": rgb("#FFFFFF")}}
             for p in obj["equipment"]]
    for r in cfg["style"]["overrides"]:
        rules.append({"name": r["name"], "criterion": {"constructionMaterialNameIs": r["material"]},
                      "style": {"fillBackgroundColor": rgb(r["cut"]), "fillBackgroundPenAppliesTo": cut_only,
                                "surfaceColor": rgb(r["beyond"]),
                                "surfaceAppliesTo": uncut}})
        if r.get("flat"):
            rules[-1]["style"].update(fillType=flat, fillTypeAppliesTo=cut_only)
    have = _ids(ac, "Rules", "graphicOverrideRuleId")
    ac.call("CreateGraphicOverrideRules", {"graphicOverrideRules": [
        {**r, "ruleGroupName": GROUP} for r in rules if r["name"] not in have]})
    have = _ids(ac, "Rules", "graphicOverrideRuleId")
    ac.call("CreateGraphicOverrideCombinations", {"graphicOverrideCombinations": [
        {"name": name, "graphicOverrideRuleIds": [{"graphicOverrideRuleId": have[r["name"]]} for r in rules]}]})
    return "created" if name in _ids(ac, "Combinations", "graphicOverrideCombinationId") else "FAILED"


def reset(ac: Tapir, cfg: dict) -> None:
    """Remove FDOC's own combination and rules so the next run rebuilds them from the config."""
    c = _ids(ac, "Combinations", "graphicOverrideCombinationId").get(cfg["views"]["graphic_override"])
    if c:
        ac.call("DeleteGraphicOverrideCombinations", {"graphicOverrideCombinationIds": [{"graphicOverrideCombinationId": c}]})
    r = [v for k, v in _ids(ac, "Rules", "graphicOverrideRuleId").items() if k.startswith("FDOC - ")]
    if r:
        ac.call("DeleteGraphicOverrideRules", {"graphicOverrideRuleIds": [{"graphicOverrideRuleId": v} for v in r]})
