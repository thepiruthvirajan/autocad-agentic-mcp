"""
drafter.py — The Drafter Agent (GFC Edition)
=============================================
Converts a validated SpatialPlan / GFC Plan into a list of AutoCAD
``execute_batch`` operations ready for the MCP server.

GFC additions over the base drafter:
  - Structural column grid (filled rectangles + grid lines + axis labels)
  - Plumbing shafts (small rectangles on PLUMBING layer)
  - Staircase module (polyline outline + tread lines + breakline)
  - Site boundary + setback dashed lines
  - Wall hatch patterns (ANSI31 on exterior, lighter on interior)
  - Door & Window schedule table (drawn in AutoCAD as text entities)
  - Full professional title block (bordered rectangle + fields)
  - Scale bar (segmented bar below title block)
  - Section cut markers (line + bubble text)
  - Electrical symbols (light/fan/outlet/switch)
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

try:
    from .knowledge import BUILDING_CODES, DOOR_SCHEDULE_TYPES, WINDOW_SCHEDULE_TYPES
except (ImportError, ValueError):
    from knowledge import BUILDING_CODES, DOOR_SCHEDULE_TYPES, WINDOW_SCHEDULE_TYPES


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _round_pt(pt: list) -> list:
    return [round(float(v), 4) for v in pt]


def _text(pos, text, height, layer="ANNOTATION") -> dict:
    return {"tool": "create_text",
            "params": {"position": _round_pt(pos), "text": str(text),
                       "height": round(height, 4), "layer": layer}}


def _line(start, end, layer) -> dict:
    return {"tool": "create_line",
            "params": {"start_point": _round_pt(start),
                       "end_point":   _round_pt(end),
                       "layer": layer}}


def _rect(x, y, w, d, layer) -> dict:
    return {"tool": "create_rectangle",
            "params": {"corner1": _round_pt([x, y]),
                       "corner2": _round_pt([x + w, y + d]),
                       "layer": layer}}


def _circle(cx, cy, r, layer) -> dict:
    return {"tool": "create_circle",
            "params": {"center": _round_pt([cx, cy]),
                       "radius": round(r, 4),
                       "layer": layer}}


def _layer_op(name: str, color: int = 7) -> dict:
    return {"tool": "create_layer", "params": {"name": name, "color": str(color)}}


# ─────────────────────────────────────────────────────────────────────────────
# Base plan → batch ops (unchanged from previous version)
# ─────────────────────────────────────────────────────────────────────────────

def _draw_base_plan(plan: Dict[str, Any], ops: list):
    """Walls, doors, windows, furniture, labels, dimensions."""

    # ── Walls ─────────────────────────────────────────────────────
    unified_loops = plan.get("unified_wall_polygons")
    if unified_loops:
        for loop in unified_loops:
            ops.append({
                "tool": "create_polyline",
                "params": {
                    "points": loop["points"],
                    "closed": True,
                    "layer": "WALLS",
                },
            })
    else:
        for wall in plan.get("walls", []):
            ops.append({
                "tool": "create_wall",
                "params": {
                    "start":     _round_pt(wall["start"]),
                    "end":       _round_pt(wall["end"]),
                    "thickness": wall.get("thickness",
                                  BUILDING_CODES["wall_thickness"]["interior"]),
                    "layer": "WALLS",
                },
            })

    # ── Doors ─────────────────────────────────────────────────────
    for door in plan.get("doors", []):
        ops.append({
            "tool": "create_door",
            "params": {
                "hinge_point":      _round_pt(door["hinge_point"]),
                "width":            round(door["width"], 4),
                "swing_angle":      door.get("swing_angle", 90),
                "hinge_side_angle": door.get("hinge_side_angle", 0),
                "layer": "DOORS",
            },
        })

    # ── Windows ───────────────────────────────────────────────────
    for win in plan.get("windows", []):
        ops.append({
            "tool": "create_window",
            "params": {
                "start": _round_pt(win["start"]),
                "end":   _round_pt(win["end"]),
                "layer": "WINDOWS",
            },
        })

    # ── Furniture ─────────────────────────────────────────────────
    for furn in plan.get("furniture", []):
        ops.append({
            "tool": "create_furniture_symbol",
            "params": {
                "center":   _round_pt(furn["center"]),
                "width":    round(furn["width"], 4),
                "depth":    round(furn["depth"], 4),
                "rotation": furn.get("rotation", 0),
                "label":    furn.get("label"),
                "layer":    "FURNITURE",
            },
        })

    # ── Room Labels ───────────────────────────────────────────────
    for lbl in plan.get("labels", []):
        ops.append(_text(lbl["position"], lbl["text"], lbl["height"]))

    # ── Dimensions ────────────────────────────────────────────────
    for dim in plan.get("dimensions", []):
        ops.append({
            "tool": "create_dimension",
            "params": {
                "point1":        _round_pt(dim["point1"]),
                "point2":        _round_pt(dim["point2"]),
                "dim_line_point": _round_pt(dim["dim_line_point"]),
                "layer": "DIMENSIONS",
            },
        })


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Column Grid
# ─────────────────────────────────────────────────────────────────────────────

def _draw_column_grid(plan: Dict[str, Any], ops: list):
    columns   = plan.get("columns", [])
    grid_axes = plan.get("grid_axes", [])
    W = plan["outer_width"]
    D = plan["outer_depth"]
    ext = 2.0  # grid lines extend 2 ft past building

    if not columns:
        return

    for col in columns:
        # Filled rectangle for column
        ops.append(_rect(col["x"], col["y"], col["w"], col["d"], "STRUCTURE"))

    # Grid lines along X axis (vertical lines at each X position)
    x_axis = next((a for a in grid_axes if a["axis"] == "X"), None)
    y_axis = next((a for a in grid_axes if a["axis"] == "Y"), None)

    if x_axis:
        for i, xpos in enumerate(x_axis["positions"]):
            # Vertical grid line
            ops.append(_line([xpos, -ext], [xpos, D + ext], "STRUCTURE"))
            lbl = x_axis["labels"][i] if i < len(x_axis["labels"]) else str(i)
            # Label below
            ops.append(_text([xpos, -ext - 1.0], lbl, 0.6, "ANNOTATION"))
            # Label above
            ops.append(_text([xpos, D + ext + 0.3], lbl, 0.6, "ANNOTATION"))

    if y_axis:
        for i, ypos in enumerate(y_axis["positions"]):
            # Horizontal grid line
            ops.append(_line([-ext, ypos], [W + ext, ypos], "STRUCTURE"))
            lbl = y_axis["labels"][i] if i < len(y_axis["labels"]) else str(i)
            ops.append(_text([-ext - 1.0, ypos], lbl, 0.6, "ANNOTATION"))
            ops.append(_text([W + ext + 0.3,  ypos], lbl, 0.6, "ANNOTATION"))


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Wall Hatch Patterns
# ─────────────────────────────────────────────────────────────────────────────

def _draw_wall_hatch(plan: Dict[str, Any], ops: list):
    """
    For each wall segment, draw a hatch rectangle indicating wall fill.
    Uses the wall thickness to draw a filled (polyline) representation.
    AutoCAD will show this as hatched when create_hatch tool is called.
    We approximate by drawing the wall boundary rectangles on HATCH layer.
    """
    gfc = plan.get("gfc_params", {})
    ext_pattern = gfc.get("hatch_ext_pattern", "ANSI31")
    int_pattern = gfc.get("hatch_int_pattern", "ANSI31")
    ext_scale   = gfc.get("hatch_ext_scale", 0.5)
    int_scale   = gfc.get("hatch_int_scale", 0.25)

    for wall in plan.get("walls", []):
        sx, sy = wall["start"]
        ex, ey = wall["end"]
        thk = wall.get("thickness", 0.375)
        wtype = wall.get("wall_type", "interior")
        pattern = ext_pattern if wtype == "exterior" else int_pattern
        scale   = ext_scale   if wtype == "exterior" else int_scale

        # Wall bounding box for hatch
        if abs(sy - ey) < 0.01:  # horizontal wall
            x1, x2 = min(sx, ex), max(sx, ex)
            ops.append({
                "tool": "create_hatch",
                "params": {
                    "x": round(x1, 4), "y": round(sy - thk / 2, 4),
                    "w": round(x2 - x1, 4), "h": round(thk, 4),
                    "pattern": pattern, "scale": scale, "angle": 45.0,
                    "layer": "HATCH",
                }
            })
        elif abs(sx - ex) < 0.01:  # vertical wall
            y1, y2 = min(sy, ey), max(sy, ey)
            ops.append({
                "tool": "create_hatch",
                "params": {
                    "x": round(sx - thk / 2, 4), "y": round(y1, 4),
                    "w": round(thk, 4), "h": round(y2 - y1, 4),
                    "pattern": pattern, "scale": scale, "angle": 45.0,
                    "layer": "HATCH",
                }
            })

    # Hatch columns as SOLID
    for col in plan.get("columns", []):
        ops.append({
            "tool": "create_hatch",
            "params": {
                "x": col["x"], "y": col["y"],
                "w": col["w"], "h": col["d"],
                "pattern": "SOLID", "scale": 1.0, "angle": 0.0,
                "layer": "HATCH",
            }
        })


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Plumbing Shafts
# ─────────────────────────────────────────────────────────────────────────────

def _draw_plumbing_shafts(plan: Dict[str, Any], ops: list):
    for shaft in plan.get("plumbing_shafts", []):
        ops.append(_rect(shaft["x"], shaft["y"], shaft["w"], shaft["d"], "PLUMBING"))
        cx = round(shaft["x"] + shaft["w"] / 2, 4)
        cy = round(shaft["y"] + shaft["d"] / 2, 4)
        ops.append(_text([cx, cy], "PS", 0.3, "PLUMBING"))
        # Diagonal cross hatch lines
        ops.append(_line([shaft["x"], shaft["y"]],
                         [shaft["x"] + shaft["w"], shaft["y"] + shaft["d"]], "PLUMBING"))
        ops.append(_line([shaft["x"] + shaft["w"], shaft["y"]],
                         [shaft["x"], shaft["y"] + shaft["d"]], "PLUMBING"))


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Staircase
# ─────────────────────────────────────────────────────────────────────────────

def _draw_staircase(plan: Dict[str, Any], ops: list):
    stair = plan.get("staircase")
    if not stair:
        return

    sx, sy       = stair["x"], stair["y"]
    sw           = stair["w"]
    tread        = stair["tread"]
    n_treads     = stair["n_treads"]
    total_run    = stair["flight_run"]
    landing_d    = stair["landing_depth"]

    # Outline of staircase module
    ops.append(_rect(sx, sy, sw, total_run + landing_d, "WALLS"))

    # Individual tread lines
    for i in range(1, n_treads + 1):
        ty = round(sy + i * tread, 4)
        ops.append(_line([sx, ty], [sx + sw, ty], "WALLS"))

    # Landing rectangle
    ly = round(sy + total_run, 4)
    ops.append(_rect(sx, ly, sw, landing_d, "WALLS"))

    # Break line (zig-zag through middle of flight)
    mid_y = round(sy + total_run / 2, 4)
    amp = round(sw * 0.15, 4)
    ops.append(_line([sx, mid_y], [sx + sw * 0.33, round(mid_y - amp, 4)], "ANNOTATION"))
    ops.append(_line([sx + sw * 0.33, round(mid_y - amp, 4)],
                     [sx + sw * 0.67, round(mid_y + amp, 4)], "ANNOTATION"))
    ops.append(_line([sx + sw * 0.67, round(mid_y + amp, 4)],
                     [sx + sw, mid_y], "ANNOTATION"))

    # Label
    ops.append(_text([round(sx + sw / 2, 4), round(sy + (total_run + landing_d) / 2, 4)],
                     "STAIR", 0.4, "ANNOTATION"))


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Site Boundary + Setbacks
# ─────────────────────────────────────────────────────────────────────────────

def _draw_site_boundary(plan: Dict[str, Any], ops: list):
    site = plan.get("site")
    if not site:
        return

    bx = site["bldg_offset_x"]
    by = site["bldg_offset_y"]
    pw = site["plot_w"]
    pd = site["plot_d"]
    W  = plan["outer_width"]
    D  = plan["outer_depth"]

    # Draw building origin at (0,0); plot origin is at (-bx, -by)
    ox, oy = -bx, -by

    # Plot boundary
    ops.append(_rect(ox, oy, pw, pd, "SITE"))

    # Setback rectangle (dashed — indicated by layer SITE with DASHED ltype)
    sf = site["setback_front"]
    sr = site["setback_rear"]
    sl = site["setback_left"]
    srr = site["setback_right"]
    # Setback inner rectangle (the buildable zone)
    ops.append(_rect(ox + sl, oy + sr, pw - sl - srr, pd - sr - sf, "SITE"))

    # Road line (front of plot)
    ops.append(_line([ox - 2, oy], [ox + pw + 2, oy], "SITE"))
    ops.append(_text([ox + pw / 2, oy - 1.5], "ROAD / STREET", 0.5, "SITE"))

    # Setback dimension annotations
    ops.append(_text([ox + pw / 2, oy + sr / 2], f"REAR SETBACK {sr:.0f}'", 0.4, "SITE"))
    ops.append(_text([ox + pw / 2, oy + pd - sf / 2], f"FRONT SETBACK {sf:.0f}'", 0.4, "SITE"))
    ops.append(_text([ox + sl / 2, oy + pd / 2], f"LEFT {sl:.0f}'", 0.35, "SITE"))
    ops.append(_text([ox + pw - srr / 2, oy + pd / 2], f"RIGHT {srr:.0f}'", 0.35, "SITE"))


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Section Markers
# ─────────────────────────────────────────────────────────────────────────────

def _draw_section_markers(plan: Dict[str, Any], ops: list):
    markers = plan.get("section_markers", [])
    W = plan["outer_width"]
    D = plan["outer_depth"]
    bubble_r = 0.75

    for m in markers:
        mid = m["id"]
        if m["axis"] == "horizontal":
            ypos = m["pos"]
            # Long dashed section line
            ops.append({
                "tool": "create_line",
                "params": {
                    "start_point": _round_pt([m["start"], ypos]),
                    "end_point":   _round_pt([m["end"],   ypos]),
                    "layer": "SECTION",
                },
            })
            # Bubble circles at each end
            for xpos in [m["start"] - bubble_r, m["end"] + bubble_r]:
                ops.append(_circle(xpos, ypos, bubble_r, "SECTION"))
                ops.append(_text([xpos, ypos], mid[0], 0.5, "SECTION"))
        else:  # vertical
            xpos = m["pos"]
            ops.append({
                "tool": "create_line",
                "params": {
                    "start_point": _round_pt([xpos, m["start"]]),
                    "end_point":   _round_pt([xpos, m["end"]]),
                    "layer": "SECTION",
                },
            })
            for ypos in [m["start"] - bubble_r, m["end"] + bubble_r]:
                ops.append(_circle(xpos, ypos, bubble_r, "SECTION"))
                ops.append(_text([xpos, ypos], mid[0], 0.5, "SECTION"))


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Electrical Symbols
# ─────────────────────────────────────────────────────────────────────────────

ELEC_SYMBOL_SIZES = {
    "light":  0.4,   # radius of circle
    "fan":    0.5,
    "outlet": 0.35,
    "switch": 0.3,
}

def _draw_electrical(plan: Dict[str, Any], ops: list):
    for sym in plan.get("electrical", []):
        x, y = sym["x"], sym["y"]
        stype = sym["type"]
        r = ELEC_SYMBOL_SIZES.get(stype, 0.3)

        if stype == "light":
            ops.append(_circle(x, y, r, "ELECTRICAL"))
            # Cross inside circle
            ops.append(_line([x - r, y], [x + r, y], "ELECTRICAL"))
            ops.append(_line([x, y - r], [x, y + r], "ELECTRICAL"))

        elif stype == "fan":
            ops.append(_circle(x, y, r, "ELECTRICAL"))
            ops.append(_text([x, y], "F", 0.3, "ELECTRICAL"))

        elif stype == "outlet":
            # Double circle
            ops.append(_circle(x, y, r, "ELECTRICAL"))
            ops.append(_circle(x, y, r * 0.5, "ELECTRICAL"))

        elif stype == "switch":
            # 'S' label in a small square
            ops.append(_rect(x - r, y - r, r * 2, r * 2, "ELECTRICAL"))
            ops.append(_text([x, y], "S", 0.25, "ELECTRICAL"))


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Door & Window Schedule Table
# ─────────────────────────────────────────────────────────────────────────────

def _draw_schedule_table(plan: Dict[str, Any], ops: list):
    """Draw door and window schedules as text tables below the drawing."""
    W = plan["outer_width"]
    D = plan["outer_depth"]
    base_y = -12.0  # start below drawing (after title block)
    col_w  = 2.5    # column width for each schedule column
    row_h  = 0.8
    txt_h  = 0.3

    doors   = plan.get("doors",   [])
    windows = plan.get("windows", [])

    # ── Door Schedule ─────────────────────────────────────────────
    if doors:
        hdr = ["ID", "TYPE", "WIDTH", "HEIGHT", "QTY", "REMARKS"]
        col_xs = [0.0, 1.5, 6.5, 9.0, 11.5, 13.0]

        ops.append(_text([0, base_y + 0.5], "DOOR SCHEDULE", 0.5, "ANNOTATION"))
        # Header row
        for ci, h in enumerate(hdr):
            ops.append(_text([col_xs[ci], base_y], h, txt_h, "ANNOTATION"))

        # Aggregate by door type
        seen: Dict[str, dict] = {}
        for d in doors:
            did  = d.get("id", "D?")
            dtyp = d.get("type", "standard")
            meta = DOOR_SCHEDULE_TYPES.get(dtyp, DOOR_SCHEDULE_TYPES["standard"])
            key  = dtyp
            if key not in seen:
                seen[key] = {
                    "ids":    [did], "type": meta["type"],
                    "width":  d.get("width", 3.0),
                    "height": 7.0,
                    "qty":    1,
                    "remarks": meta["finish"],
                }
            else:
                seen[key]["ids"].append(did)
                seen[key]["qty"] += 1

        for ri, (k, row) in enumerate(seen.items()):
            ry = base_y - (ri + 1) * row_h
            id_str = ",".join(row["ids"][:3])
            ops.append(_text([col_xs[0], ry], id_str, txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[1], ry], row["type"], txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[2], ry], f"{row['width']:.1f}'", txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[3], ry], f"{row['height']:.1f}'", txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[4], ry], str(row["qty"]),  txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[5], ry], row["remarks"],   txt_h, "ANNOTATION"))

        base_y -= (len(seen) + 2) * row_h + 2.0

    # ── Window Schedule ───────────────────────────────────────────
    if windows:
        hdr = ["ID", "TYPE", "WIDTH", "HEIGHT", "SILL HT", "QTY", "REMARKS"]
        col_xs = [0.0, 1.5, 6.5, 9.0, 11.5, 14.0, 15.5]

        ops.append(_text([0, base_y + 0.5], "WINDOW SCHEDULE", 0.5, "ANNOTATION"))
        for ci, h in enumerate(hdr):
            ops.append(_text([col_xs[ci], base_y], h, txt_h, "ANNOTATION"))

        seen_w: Dict[str, dict] = {}
        for w in windows:
            wid   = w.get("id", "W?")
            rname = w.get("room", "default")
            meta  = WINDOW_SCHEDULE_TYPES.get(rname, WINDOW_SCHEDULE_TYPES["default"])
            # Width from geometry
            sx, sy = w["start"][0], w["start"][1]
            ex, ey = w["end"][0],   w["end"][1]
            wwidth = round(math.dist([sx, sy], [ex, ey]), 2)
            key    = rname
            if key not in seen_w:
                seen_w[key] = {
                    "ids": [wid], "type": meta["type"],
                    "width": wwidth, "height": 4.0, "sill": 3.0,
                    "qty": 1, "remarks": meta["glazing"],
                }
            else:
                seen_w[key]["ids"].append(wid)
                seen_w[key]["qty"] += 1

        for ri, (k, row) in enumerate(seen_w.items()):
            ry = base_y - (ri + 1) * row_h
            id_str = ",".join(row["ids"][:3])
            ops.append(_text([col_xs[0], ry], id_str, txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[1], ry], row["type"],   txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[2], ry], f"{row['width']:.1f}'", txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[3], ry], f"{row['height']:.1f}'", txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[4], ry], f"{row['sill']:.1f}'",  txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[5], ry], str(row["qty"]),  txt_h, "ANNOTATION"))
            ops.append(_text([col_xs[6], ry], row["remarks"],   txt_h, "ANNOTATION"))


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Professional Title Block
# ─────────────────────────────────────────────────────────────────────────────

def _draw_title_block(plan: Dict[str, Any], ops: list):
    """
    Draw a professional title block at the bottom-right of the sheet.
    Sheet origin: drawing is at (0,0); title block is offset right/below.
    """
    W  = plan["outer_width"]
    D  = plan["outer_depth"]
    gfc = plan.get("gfc_params", {})

    # Title block position: right of drawing, starts at y = -D*0.1
    tb_x  = W + 2.0
    tb_y  = 0.0
    tb_w  = 14.0   # feet wide
    tb_h  = D      # full height of drawing

    row_h = 1.5    # height per row
    txt_h = 0.45

    # Outer border
    ops.append(_rect(tb_x, tb_y, tb_w, tb_h, "TITLE"))

    # Horizontal dividers
    rows = [
        ("PROJECT NAME", gfc.get("title_project_name", "RESIDENTIAL FLOOR PLAN")),
        ("CLIENT",       gfc.get("title_client_name",  "CLIENT NAME")),
        ("ARCHITECT",    gfc.get("title_architect",     "ARCHITECT NAME")),
        ("DRAWING NO",   gfc.get("title_drawing_no",   "DR-01")),
        ("REVISION",     gfc.get("title_revision",      "R0")),
        ("SCALE",        gfc.get("title_scale",         "1:50")),
        ("DATE",         "AS BUILT"),
        ("SHEET",        gfc.get("title_sheet",         "SHEET 1 OF 1")),
        ("UNIT",         "FEET"),
        ("STATUS",       "GFC"),
    ]

    for i, (label, value) in enumerate(rows):
        ry = tb_y + tb_h - (i + 1) * row_h
        # Divider line
        ops.append(_line([tb_x, ry], [tb_x + tb_w, ry], "TITLE"))
        # Vertical separator
        ops.append(_line([tb_x + 5.0, ry], [tb_x + 5.0, ry + row_h], "TITLE"))
        # Label + value
        ops.append(_text([tb_x + 0.2, ry + row_h * 0.4], label, txt_h * 0.75, "TITLE"))
        ops.append(_text([tb_x + 5.3, ry + row_h * 0.4], value, txt_h, "TITLE"))

    # North arrow in title block (simple text symbol)
    na_x = round(tb_x + tb_w / 2, 4)
    na_y = round(tb_y + 2.5, 4)
    orient = plan.get("orientation", "north").upper()
    ops.append(_text([na_x, na_y + 1.5], "↑", 1.5, "TITLE"))
    ops.append(_text([na_x, na_y],       f"N\n({orient} FACING)", 0.4, "TITLE"))
    ops.append(_circle(na_x, na_y + 1.0, 1.2, "TITLE"))


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Scale Bar
# ─────────────────────────────────────────────────────────────────────────────

def _draw_scale_bar(plan: Dict[str, Any], ops: list):
    """Draw a graphical scale bar below the drawing."""
    gfc  = plan.get("gfc_params", {})
    W    = plan["outer_width"]
    D    = plan["outer_depth"]
    segs = gfc.get("scale_bar_segments", 4)
    seg_ft = gfc.get("scale_bar_length", 10.0)   # real feet per segment

    # Position: below drawing
    bx = 0.0
    by = -4.5    # just above title text area
    seg_draw = 2.5   # drawing units per segment (fixed visual width)
    bar_h = 0.4

    ops.append(_text([bx, by + bar_h + 0.3], "SCALE BAR (FEET)", 0.35, "ANNOTATION"))

    for i in range(segs):
        sx  = bx + i * seg_draw
        ops.append(_rect(sx, by, seg_draw, bar_h, "ANNOTATION"))
        ops.append(_text([sx, by - 0.5], f"{int(i * seg_ft)}", 0.3, "ANNOTATION"))

    # End label
    end_x = bx + segs * seg_draw
    ops.append(_text([end_x, by - 0.5], f"{int(segs * seg_ft)}", 0.3, "ANNOTATION"))
    ops.append(_text([end_x + 0.3, by - 0.5], "FT", 0.3, "ANNOTATION"))


# ─────────────────────────────────────────────────────────────────────────────
# GFC: Legacy title text (keep for non-GFC plans)
# ─────────────────────────────────────────────────────────────────────────────

def _draw_title_text(plan: Dict[str, Any], ops: list):
    W = plan["outer_width"]
    D = plan["outer_depth"]
    bhk = plan.get("metadata", {}).get("bhk", "?")
    for text, pos, h in [
        (f"{bhk} BHK Floor Plan",                     [W / 2, -5],   1.0),
        (f"Total Area: {plan['total_area']:.0f} sqft", [W / 2, -6.5], 0.6),
        (f"Dims: {W:.1f}' × {D:.1f}'",                [W / 2, -7.5], 0.5),
        (f"Orientation: {plan.get('orientation', 'N').capitalize()} facing",
                                                       [W / 2, -8.5], 0.5),
    ]:
        ops.append(_text(pos, text, h))


def _draw_north_arrow_text(plan: Dict[str, Any], ops: list):
    W = plan["outer_width"]
    D = plan["outer_depth"]
    orient = plan.get("orientation", "north")
    arrow_labels = {
        "north": ("↑ N", [W + 3, D / 2]),
        "south": ("↓ S", [W + 3, D / 2]),
        "east":  ("→ E", [W / 2, D + 3]),
        "west":  ("← W", [-3, D / 2]),
    }
    arrow_text, arrow_pos = arrow_labels.get(orient, arrow_labels["north"])
    ops.append(_text(arrow_pos, arrow_text, 1.2))


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

ALL_GFC_LAYERS = [
    ("WALLS",      "white"),
    ("DOORS",      "green"),
    ("WINDOWS",    "cyan"),
    ("FURNITURE",  "yellow"),
    ("STRUCTURE",  "red"),
    ("HATCH",      "gray"),
    ("PLUMBING",   "blue"),
    ("SITE",       "yellow"),
    ("ELECTRICAL", "magenta"),
    ("ANNOTATION", "white"),
    ("DIMENSIONS", "green"),
    ("TITLE",      "white"),
    ("SECTION",    "red"),
]


def plan_to_batch_ops(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Convert a SpatialPlan (base) to AutoCAD batch operations.
    For backward compatibility — no GFC additions.
    """
    ops: List[Dict[str, Any]] = []

    # Layers
    for layer_name, color in (
        ("WALLS", "white"), ("DOORS", "green"), ("WINDOWS", "cyan"),
        ("FURNITURE", "yellow"), ("ANNOTATION", "white"),
        ("DIMENSIONS", "green"), ("SITE", "yellow"), ("STRUCTURE", "red")
    ):
        ops.append({"tool": "create_layer", "params": {"name": layer_name, "color": color}})

    _draw_base_plan(plan, ops)
    _draw_title_text(plan, ops)
    _draw_north_arrow_text(plan, ops)
    return ops


def gfc_plan_to_batch_ops(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Convert a GFC SpatialPlan to full GFC AutoCAD batch operations.
    Call this for `design_gfc_drawing`; call `plan_to_batch_ops` for basic plans.
    """
    ops: List[Dict[str, Any]] = []

    # ── 0. Ensure all GFC layers ─────────────────────────────────
    for layer_name, color in ALL_GFC_LAYERS:
        ops.append({"tool": "create_layer",
                    "params": {"name": layer_name, "color": str(color)}})

    # ── 1. Site boundary (behind everything) ─────────────────────
    _draw_site_boundary(plan, ops)

    # ── 2. Base plan (walls, doors, windows, furniture, labels) ──
    _draw_base_plan(plan, ops)

    # ── 3. Column grid ────────────────────────────────────────────
    _draw_column_grid(plan, ops)

    # ── 4. Plumbing shafts ────────────────────────────────────────
    _draw_plumbing_shafts(plan, ops)

    # ── 5. Staircase ──────────────────────────────────────────────
    _draw_staircase(plan, ops)

    # ── 6. Electrical symbols ─────────────────────────────────────
    _draw_electrical(plan, ops)

    # ── 7. Section markers ────────────────────────────────────────
    _draw_section_markers(plan, ops)

    # ── 8. Wall hatch (after all geometry is placed) ─────────────
    _draw_wall_hatch(plan, ops)

    # ── 9. Title block ────────────────────────────────────────────
    _draw_title_block(plan, ops)

    # ── 10. Scale bar ─────────────────────────────────────────────
    _draw_scale_bar(plan, ops)

    # ── 11. Door & window schedule ───────────────────────────────
    _draw_schedule_table(plan, ops)

    return ops
