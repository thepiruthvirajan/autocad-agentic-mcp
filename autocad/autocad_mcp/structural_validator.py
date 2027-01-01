"""
structural_validator.py — The Structural Agent
================================================
Validates a SpatialPlan against building codes: minimum room sizes, wall
connectivity, door clearances, corridor widths, and total area tolerance.

Returns a ValidationResult dict with passed/failed status and detailed issues.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

try:
    from .knowledge import BUILDING_CODES
except (ImportError, ValueError):
    from knowledge import BUILDING_CODES


def validate_plan(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Run all structural checks on a SpatialPlan.

    Returns {passed: bool, issues: [...], stats: {...}}.
    """
    issues: List[dict] = []
    rooms  = plan.get("rooms", [])
    walls  = plan.get("walls", [])
    doors  = plan.get("doors", [])
    windows = plan.get("windows", [])
    W = plan["outer_width"]
    D = plan["outer_depth"]
    target_area = plan.get("params", {}).get("total_area", W * D)

    # ── 1. Total area tolerance (±10 %) ──────────────────────────
    actual_area = W * D
    deviation = abs(actual_area - target_area) / target_area * 100
    if deviation > 10:
        issues.append({
            "severity": "critical",
            "category": "area",
            "message": f"Total area {actual_area:.0f} sqft deviates "
                       f"{deviation:.1f}% from target {target_area:.0f} sqft",
            "fix": "Adjust outer dimensions",
        })

    # ── 2. Minimum room sizes ────────────────────────────────────
    codes = BUILDING_CODES["min_room_sizes"]
    for room in rooms:
        rtype = room["type"]
        spec = codes.get(rtype)
        if not spec:
            continue

        if "min_width" in spec and room["w"] < spec["min_width"]:
            issues.append({
                "severity": "warning",
                "category": "room_size",
                "room": room["name"],
                "message": f"{room['label']} width {room['w']:.1f}' < min "
                           f"{spec['min_width']}' for {rtype}",
                "fix": f"Increase width to at least {spec['min_width']}'",
            })

        if "min_depth" in spec and room["d"] < spec["min_depth"]:
            issues.append({
                "severity": "warning",
                "category": "room_size",
                "room": room["name"],
                "message": f"{room['label']} depth {room['d']:.1f}' < min "
                           f"{spec['min_depth']}' for {rtype}",
                "fix": f"Increase depth to at least {spec['min_depth']}'",
            })

        if "min_area" in spec and room.get("area", 0) < spec["min_area"]:
            issues.append({
                "severity": "warning",
                "category": "room_size",
                "room": room["name"],
                "message": f"{room['label']} area {room['area']:.0f} sqft < min "
                           f"{spec['min_area']} sqft for {rtype}",
                "fix": f"Increase area to at least {spec['min_area']} sqft",
            })

    # ── 3. Corridor width ────────────────────────────────────────
    min_corridor = BUILDING_CODES["clearances"]["min_corridor"]
    for room in rooms:
        if room["type"] == "corridor":
            narrow_dim = min(room["w"], room["d"])
            if narrow_dim < min_corridor:
                issues.append({
                    "severity": "critical",
                    "category": "clearance",
                    "room": room["name"],
                    "message": f"Corridor width {narrow_dim:.1f}' < minimum "
                               f"{min_corridor}'",
                    "fix": f"Widen corridor to at least {min_corridor}'",
                })

    # ── 4. Every habitable room should have a door or opening ────
    rooms_with_access = {d["room"] for d in doors}
    for op in plan.get("openings", []):
        rooms_with_access.add(op["room"])
        if op.get("access_from") and op["access_from"] != "__exterior__":
            rooms_with_access.add(op["access_from"])
    for d in doors:
        if d.get("access_from") and d["access_from"] != "__exterior__":
            rooms_with_access.add(d["access_from"])

    habitable = {"master_bedroom", "bedroom", "living_room", "kitchen",
                 "dining", "bathroom", "study"}
    for room in rooms:
        if room["type"] in habitable and room["name"] not in rooms_with_access:
            issues.append({
                "severity": "warning",
                "category": "door",
                "room": room["name"],
                "message": f"{room['label']} has no door or opening",
                "fix": "Add a door or archway for access",
            })

    # ── 5. Exterior window check for bedrooms & living ───────────
    rooms_with_windows = {w["room"] for w in windows}
    needs_window = {"master_bedroom", "bedroom", "living_room"}
    for room in rooms:
        if room["type"] in needs_window and room["name"] not in rooms_with_windows:
            issues.append({
                "severity": "info",
                "category": "window",
                "room": room["name"],
                "message": f"{room['label']} has no exterior window — "
                           "consider a light shaft or ventilation shaft",
                "fix": "Add ventilation shaft or reposition room to exterior wall",
            })

    # ── 6. Wall coverage check — rooms must tile the floor ───────
    total_room_area = sum(r.get("area", 0) for r in rooms)
    coverage = total_room_area / actual_area * 100
    if coverage < 90:
        issues.append({
            "severity": "warning",
            "category": "coverage",
            "message": f"Rooms cover only {coverage:.0f}% of floor area "
                       f"({total_room_area:.0f} of {actual_area:.0f} sqft)",
            "fix": "Check for gaps between rooms in the template",
        })

    # ── 7. Door swing clearance ──────────────────────────────────
    min_swing = BUILDING_CODES["clearances"]["door_swing"]
    for door in doors:
        droom_name = door["room"]
        droom = next((r for r in rooms if r["name"] == droom_name), None)
        if droom:
            narrow = min(droom["w"], droom["d"])
            if narrow < door["width"] + 0.5:
                issues.append({
                    "severity": "warning",
                    "category": "door_clearance",
                    "room": droom_name,
                    "message": f"Door in {droom['label']} may not have "
                               f"enough swing clearance",
                    "fix": "Use a sliding door or reduce door width",
                })

    # ── 8. Room aspect ratio sanity (no room > 4:1) ──────────────
    for room in rooms:
        if room["w"] > 0 and room["d"] > 0:
            ratio = max(room["w"], room["d"]) / min(room["w"], room["d"])
            if ratio > 4.0:
                issues.append({
                    "severity": "info",
                    "category": "proportion",
                    "room": room["name"],
                    "message": f"{room['label']} has unusual aspect ratio "
                               f"{ratio:.1f}:1",
                    "fix": "Consider splitting into two rooms or reshaping",
                })

    # ── 9. GFC Specific Checks (if GFC elements present) ────────
    # 9a. Structural column span check
    columns = plan.get("columns", [])
    grid_axes = plan.get("grid_axes", [])
    max_allowed_span = plan.get("gfc_params", {}).get("column_max_span", 16.0)
    for axis in grid_axes:
        positions = sorted(axis.get("positions", []))
        for i in range(1, len(positions)):
            span = positions[i] - positions[i - 1]
            if span > max_allowed_span + 0.5:
                issues.append({
                    "severity": "warning",
                    "category": "structural_span",
                    "message": f"Column grid span along {axis.get('axis')} axis is {span:.1f}' (exceeds recommended {max_allowed_span}')",
                    "fix": "Add an intermediate column or beam",
                })

    # 9b. Plumbing shaft check in wet rooms
    plumbing_shafts = plan.get("plumbing_shafts", [])
    shaft_rooms = {ps.get("room") for ps in plumbing_shafts}
    wet_rooms = {"bathroom", "toilet", "master_bath", "bath_2", "bath_3", "common_bath"}
    for room in rooms:
        if room["type"] in wet_rooms and room["name"] not in shaft_rooms:
            issues.append({
                "severity": "info",
                "category": "plumbing",
                "room": room["name"],
                "message": f"{room['label']} does not have a designated plumbing shaft",
                "fix": "Add a 2'x2' plumbing shaft in corner",
            })

    # 9c. Staircase riser & tread compliance
    stair = plan.get("staircase")
    if stair:
        riser = stair.get("riser", 0)
        tread = stair.get("tread", 0)
        # Riser <= 7.5" (0.625 ft), Tread >= 10" (0.833 ft)
        if riser > 0.65:
            issues.append({
                "severity": "critical",
                "category": "staircase",
                "message": f"Staircase riser height {riser*12:.1f}\" exceeds NBC maximum of 7.5\"",
                "fix": "Reduce riser height or add more steps",
            })
        if tread < 0.80:
            issues.append({
                "severity": "warning",
                "category": "staircase",
                "message": f"Staircase tread width {tread*12:.1f}\" is less than NBC minimum of 10\"",
                "fix": "Increase tread depth",
            })

    # 9d. Setback check
    site = plan.get("site")
    if site:
        sf = site.get("setback_front", 0)
        sr = site.get("setback_rear", 0)
        sl = site.get("setback_left", 0)
        srr = site.get("setback_right", 0)
        if sf < 5.0:
            issues.append({
                "severity": "warning",
                "category": "setback",
                "message": f"Front setback {sf:.1f}' is less than municipal minimum 5.0'",
                "fix": "Increase front setback",
            })
        if min(sr, sl, srr) < 2.0:
            issues.append({
                "severity": "warning",
                "category": "setback",
                "message": "Side or rear setback is less than standard minimum 2.0'",
                "fix": "Increase side/rear setbacks",
            })

    # ── Summary ──────────────────────────────────────────────────
    critical = sum(1 for i in issues if i["severity"] == "critical")
    warnings = sum(1 for i in issues if i["severity"] == "warning")
    infos    = sum(1 for i in issues if i["severity"] == "info")

    return {
        "passed": critical == 0,
        "issues": issues,
        "stats": {
            "critical": critical,
            "warnings": warnings,
            "infos": infos,
            "total_area": actual_area,
            "target_area": target_area,
            "room_count": len(rooms),
            "wall_count": len(walls),
            "door_count": len(doors),
            "window_count": len(windows),
            "coverage_pct": round(coverage, 1),
        },
    }
