"""
reviser.py — The Revision Agent
=================================
Takes the Inspector's issue list plus the current drawing state and produces
corrective ``execute_batch`` operations to fix problems.

Handles: missing labels, missing doors/windows, wrong layer assignments,
and re-draw of failed entities.
"""

from __future__ import annotations

from typing import Any, Dict, List

try:
    from .drafter import _round_pt
    from .knowledge import BUILDING_CODES
except (ImportError, ValueError):
    from drafter import _round_pt
    from knowledge import BUILDING_CODES


def generate_fixes(
    plan: Dict[str, Any],
    inspection: Dict[str, Any],
    entities: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Produce batch operations that fix issues found by the Inspector.

    Returns a list of ``{tool, params}`` operations (same format as drafter).
    """
    ops: List[Dict[str, Any]] = []
    issues = inspection.get("issues", [])

    for issue in issues:
        cat = issue.get("category", "")

        # ── Missing room labels → re-draw them ──────────────────
        if cat == "missing_labels":
            expected_labels = issue.get("expected", [])
            actual_labels = set(issue.get("actual", []))
            plan_labels = plan.get("labels", [])
            for lbl in plan_labels:
                if lbl["text"] in expected_labels and lbl["text"] not in actual_labels:
                    ops.append({
                        "tool": "create_text",
                        "params": {
                            "position": _round_pt(lbl["position"]),
                            "text": lbl["text"],
                            "height": round(lbl["height"], 4),
                            "layer": "ANNOTATION",
                        },
                    })

        # ── No walls found → re-draw all walls ──────────────────
        elif cat == "no_walls":
            for wall in plan.get("walls", []):
                ops.append({
                    "tool": "create_wall",
                    "params": {
                        "start": _round_pt(wall["start"]),
                        "end": _round_pt(wall["end"]),
                        "thickness": wall.get("thickness",
                                     BUILDING_CODES["wall_thickness"]["interior"]),
                        "layer": "WALLS",
                    },
                })

        # ── Missing doors → re-draw all doors ───────────────────
        elif cat in ("missing_doors", "missing_door_arcs"):
            for door in plan.get("doors", []):
                ops.append({
                    "tool": "create_door",
                    "params": {
                        "hinge_point": _round_pt(door["hinge_point"]),
                        "width": round(door["width"], 4),
                        "swing_angle": door.get("swing_angle", 90),
                        "hinge_side_angle": door.get("hinge_side_angle", 0),
                        "layer": "DOORS",
                    },
                })
            break  # only once even if both missing_doors and missing_door_arcs

        # ── Missing windows → re-draw all windows ───────────────
        elif cat == "missing_windows":
            for win in plan.get("windows", []):
                ops.append({
                    "tool": "create_window",
                    "params": {
                        "start": _round_pt(win["start"]),
                        "end": _round_pt(win["end"]),
                        "layer": "WINDOWS",
                    },
                })

        # ── Missing entire layer → re-draw everything for it ────
        elif cat == "missing_layer":
            layer = issue.get("message", "").split("layer ")[-1].split(" ")[0]
            if layer == "WALLS":
                for wall in plan.get("walls", []):
                    ops.append({
                        "tool": "create_wall",
                        "params": {
                            "start": _round_pt(wall["start"]),
                            "end": _round_pt(wall["end"]),
                            "thickness": wall.get("thickness",
                                         BUILDING_CODES["wall_thickness"]["interior"]),
                            "layer": "WALLS",
                        },
                    })
            elif layer == "DOORS":
                for door in plan.get("doors", []):
                    ops.append({
                        "tool": "create_door",
                        "params": {
                            "hinge_point": _round_pt(door["hinge_point"]),
                            "width": round(door["width"], 4),
                            "swing_angle": door.get("swing_angle", 90),
                            "hinge_side_angle": door.get("hinge_side_angle", 0),
                            "layer": "DOORS",
                        },
                    })
            elif layer == "WINDOWS":
                for win in plan.get("windows", []):
                    ops.append({
                        "tool": "create_window",
                        "params": {
                            "start": _round_pt(win["start"]),
                            "end": _round_pt(win["end"]),
                            "layer": "WINDOWS",
                        },
                    })
            elif layer == "ANNOTATION":
                for lbl in plan.get("labels", []):
                    ops.append({
                        "tool": "create_text",
                        "params": {
                            "position": _round_pt(lbl["position"]),
                            "text": lbl["text"],
                            "height": round(lbl["height"], 4),
                            "layer": "ANNOTATION",
                        },
                    })

        # ── Low entity count — add extra verification label ──────
        elif cat == "low_count":
            pass  # not actionable without more data

    # Deduplicate ops (same tool + same key params)
    seen_keys = set()
    unique_ops = []
    for op in ops:
        key = (op["tool"], str(sorted(op["params"].items())))
        if key not in seen_keys:
            seen_keys.add(key)
            unique_ops.append(op)

    return unique_ops
