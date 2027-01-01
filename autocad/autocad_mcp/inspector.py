"""
inspector.py — The Inspector Agent
====================================
After the Drafter has drawn to AutoCAD, the Inspector reads back all
entities and compares them against the SpatialPlan to find discrepancies.

It does NOT call AutoCAD directly — it receives the entity list from
the orchestrator (which calls ``get_entities``).
"""

from __future__ import annotations

from typing import Any, Dict, List


def inspect_drawing(
    plan: Dict[str, Any],
    entities: Dict[str, Any],
) -> Dict[str, Any]:
    """Compare the drawn entities against the expected plan.

    Args:
        plan:     The SpatialPlan dict.
        entities: The result of ``get_entities()`` from the MCP server.

    Returns {passed, issues, entity_counts, layer_counts}.
    """
    issues: List[dict] = []

    drawn = entities.get("entities", [])
    total = entities.get("total_in_drawing", 0)
    by_layer = entities.get("count_by_layer", {})

    # Expected counts from the plan
    exp_walls = len(plan.get("unified_wall_polygons", [])) or len(plan.get("walls", []))
    expected = {
        "walls":     exp_walls,
        "doors":     len(plan.get("doors", [])),
        "windows":   len(plan.get("windows", [])),
        "furniture": len(plan.get("furniture", [])),
        "labels":    len(plan.get("labels", [])),
        "dimensions":len(plan.get("dimensions", [])),
    }

    # ── 1. Total entity count sanity ─────────────────────────────
    # Each wall = 1 polyline, each door = 2 entities (line + arc),
    # each window = 2 entities (2 lines), each furniture = 1-2 (rect + label),
    # each label = 1 text, each dimension = 1 dim
    min_expected = (expected["walls"]
                    + expected["doors"] * 2
                    + expected["windows"] * 2
                    + expected["furniture"]
                    + expected["labels"]
                    + expected["dimensions"])

    if total < min_expected * 0.5:
        issues.append({
            "severity": "critical",
            "category": "entity_count",
            "message": f"Only {total} entities in drawing, expected "
                       f"at least ~{min_expected}",
            "expected": min_expected,
            "actual": total,
        })

    # ── 2. Layer-based checks ────────────────────────────────────
    layer_checks = {
        "WALLS":       expected["walls"],
        "DOORS":       expected["doors"] * 2,    # line + arc per door
        "WINDOWS":     expected["windows"] * 2,  # 2 lines per window
        "ANNOTATION":  expected["labels"],
    }
    for layer, exp_count in layer_checks.items():
        actual_count = by_layer.get(layer, 0)
        if exp_count > 0 and actual_count == 0:
            issues.append({
                "severity": "critical",
                "category": "missing_layer",
                "message": f"No entities on layer {layer} "
                           f"(expected ~{exp_count})",
                "expected": exp_count,
                "actual": 0,
            })
        elif exp_count > 0 and actual_count < exp_count * 0.6:
            issues.append({
                "severity": "warning",
                "category": "low_count",
                "message": f"Layer {layer}: only {actual_count} entities "
                           f"(expected ~{exp_count})",
                "expected": exp_count,
                "actual": actual_count,
            })

    # ── 3. Check for room labels ─────────────────────────────────
    text_entities = [e for e in drawn if e.get("type") == "AcDbText"]
    room_labels = {lbl["text"] for lbl in plan.get("labels", [])
                   if "sqft" not in lbl["text"]}  # main labels only
    found_labels = {e.get("text", "") for e in text_entities}
    missing = room_labels - found_labels
    if missing:
        issues.append({
            "severity": "warning",
            "category": "missing_labels",
            "message": f"Missing room labels: {', '.join(sorted(missing))}",
            "expected": list(room_labels),
            "actual": list(found_labels & room_labels),
        })

    # ── 4. Verify walls exist (check for polylines on WALLS) ─────
    wall_entities = [e for e in drawn
                     if e.get("layer") == "WALLS"
                     and e.get("type") in ("AcDbPolyline", "AcDb2dPolyline")]
    if expected["walls"] > 0 and len(wall_entities) == 0:
        issues.append({
            "severity": "critical",
            "category": "no_walls",
            "message": "No wall polylines found in drawing",
            "expected": expected["walls"],
            "actual": 0,
        })

    # ── 5. Check door entities (line + arc pairs on DOORS) ───────
    door_entities = [e for e in drawn if e.get("layer") == "DOORS"]
    door_lines = [e for e in door_entities if e.get("type") == "AcDbLine"]
    door_arcs  = [e for e in door_entities if e.get("type") == "AcDbArc"]
    if expected["doors"] > 0:
        if len(door_lines) == 0:
            issues.append({
                "severity": "warning",
                "category": "missing_doors",
                "message": "No door leaf lines found",
                "expected": expected["doors"],
                "actual": 0,
            })
        if len(door_arcs) == 0:
            issues.append({
                "severity": "warning",
                "category": "missing_door_arcs",
                "message": "No door swing arcs found",
                "expected": expected["doors"],
                "actual": 0,
            })

    # ── 6. Check window entities ─────────────────────────────────
    win_entities = [e for e in drawn if e.get("layer") == "WINDOWS"]
    if expected["windows"] > 0 and len(win_entities) == 0:
        issues.append({
            "severity": "warning",
            "category": "missing_windows",
            "message": "No window entities found",
            "expected": expected["windows"],
            "actual": 0,
        })

    # ── Summary ──────────────────────────────────────────────────
    critical = sum(1 for i in issues if i["severity"] == "critical")

    return {
        "passed": critical == 0,
        "issues": issues,
        "entity_counts": {
            "total": total,
            "walls": len(wall_entities),
            "door_leaves": len(door_lines),
            "door_arcs": len(door_arcs),
            "windows": len(win_entities),
            "texts": len(text_entities),
        },
        "layer_counts": dict(by_layer),
        "expected": expected,
    }
