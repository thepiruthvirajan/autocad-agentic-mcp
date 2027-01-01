"""
gfc_parameters.py — GFC (Good-For-Construction) Parameter System
=================================================================
Provides:
  - GFC_DEFAULTS: complete default values for every GFC parameter
  - parse_gfc_overrides(brief): regex-extract user-specified overrides
  - merge_params(defaults, overrides): final merged GFCParams dataclass

All linear dimensions are in FEET unless noted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Optional


# ─────────────────────────────────────────────────────────────────────────────
# Default GFC Values
# ─────────────────────────────────────────────────────────────────────────────

GFC_DEFAULTS: Dict[str, Any] = {

    # ── Wall Thicknesses (feet) ──────────────────────────────────────────────
    "wall_ext_thickness":   0.75,       # 9 inches  — exterior brick wall
    "wall_int_thickness":   0.375,      # 4.5 inches — interior brick wall
    "wall_partition_thick": 0.25,       # 3 inches   — partition / dry wall

    # ── Structural Columns ───────────────────────────────────────────────────
    "column_width":         0.75,       # 9 inches
    "column_depth":         1.0,        # 12 inches
    "column_max_span":      15.0,       # max spacing between columns (ft)
    "column_layer":         "STRUCTURE",

    # ── Setbacks (feet from plot boundary) ──────────────────────────────────
    "setback_front":        10.0,
    "setback_rear":          5.0,
    "setback_left":          3.0,
    "setback_right":         3.0,

    # ── Plot dimensions (feet) — computed from area if not given ─────────────
    "plot_width":           None,       # auto-computed if None
    "plot_depth":           None,

    # ── Floor count ─────────────────────────────────────────────────────────
    "floor_count":           1,
    "floor_to_floor_height": 10.0,      # ft, used for section views

    # ── Staircase (feet) ────────────────────────────────────────────────────
    "stair_width":           4.0,
    "stair_tread":           0.833,     # 10 inches
    "stair_riser":           0.542,     # 6.5 inches
    "stair_landing_depth":   4.0,

    # ── Plumbing Shafts ──────────────────────────────────────────────────────
    "plumbing_shaft_w":      2.0,
    "plumbing_shaft_d":      2.0,
    "plumbing_wet_rooms":    {"bathroom", "toilet", "kitchen", "utility",
                              "master_bath", "bath_2", "bath_3", "common_bath"},

    # ── Door Sizes (opening width, feet) ────────────────────────────────────
    "door_main_width":       3.5,
    "door_bedroom_width":    3.0,
    "door_bathroom_width":   2.5,
    "door_balcony_width":    5.0,
    "door_std_width":        3.0,
    "door_height":           7.0,

    # ── Window Sizes (opening width × height, feet) ──────────────────────────
    "window_living_width":   5.0,
    "window_bedroom_width":  4.0,
    "window_kitchen_width":  3.5,
    "window_bath_width":     2.0,
    "window_std_width":      3.5,
    "window_sill_height":    3.0,       # ft from finished floor
    "window_height":         4.0,

    # ── Hatch Patterns ───────────────────────────────────────────────────────
    "hatch_ext_pattern":     "ANSI31",
    "hatch_ext_scale":       0.5,
    "hatch_ext_angle":       45.0,
    "hatch_int_pattern":     "ANSI31",
    "hatch_int_scale":       0.25,
    "hatch_int_angle":       45.0,
    "hatch_column_pattern":  "SOLID",
    "hatch_column_scale":    1.0,

    # ── Title Block ──────────────────────────────────────────────────────────
    "title_project_name":    "RESIDENTIAL FLOOR PLAN",
    "title_client_name":     "CLIENT NAME",
    "title_architect":       "ARCHITECT NAME",
    "title_drawing_no":      "DR-01",
    "title_revision":        "R0",
    "title_scale":           "1:50",
    "title_sheet":           "SHEET 1 OF 1",

    # ── Scale Bar ────────────────────────────────────────────────────────────
    "scale_bar_length":      10.0,      # real-world feet shown per bar segment
    "scale_bar_segments":    4,

    # ── Electrical (optional) ────────────────────────────────────────────────
    "draw_electrical":       True,
    "electrical_light_rooms":{"living_room", "dining", "master_bedroom",
                              "bedroom", "bedroom_2", "bedroom_3", "bedroom_4",
                              "kitchen", "study"},
    "electrical_fan_rooms":  {"living_room", "master_bedroom", "bedroom",
                              "bedroom_2", "bedroom_3", "bedroom_4", "dining"},
    "electrical_outlet_rooms":{"living_room", "kitchen", "study",
                               "master_bedroom", "bedroom", "bedroom_2"},

    # ── Units ─────────────────────────────────────────────────────────────────
    "unit_system":           "imperial",   # "imperial" (ft) | "metric" (m)
}


# ─────────────────────────────────────────────────────────────────────────────
# GFCParams Dataclass
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class GFCParams:
    """Single flat namespace for all resolved GFC parameters."""

    # Walls
    wall_ext_thickness: float   = 0.75
    wall_int_thickness: float   = 0.375
    wall_partition_thick: float = 0.25

    # Columns
    column_width: float         = 0.75
    column_depth: float         = 1.0
    column_max_span: float      = 15.0
    column_layer: str           = "STRUCTURE"

    # Setbacks
    setback_front: float        = 10.0
    setback_rear: float         = 5.0
    setback_left: float         = 3.0
    setback_right: float        = 3.0

    # Plot
    plot_width: Optional[float] = None
    plot_depth: Optional[float] = None

    # Floors
    floor_count: int            = 1
    floor_to_floor_height: float = 10.0

    # Stairs
    stair_width: float          = 4.0
    stair_tread: float          = 0.833
    stair_riser: float          = 0.542
    stair_landing_depth: float  = 4.0

    # Plumbing
    plumbing_shaft_w: float     = 2.0
    plumbing_shaft_d: float     = 2.0
    plumbing_wet_rooms: set     = field(default_factory=lambda: {
        "bathroom", "toilet", "kitchen", "utility",
        "master_bath", "bath_2", "bath_3", "common_bath"
    })

    # Doors
    door_main_width: float      = 3.5
    door_bedroom_width: float   = 3.0
    door_bathroom_width: float  = 2.5
    door_balcony_width: float   = 5.0
    door_std_width: float       = 3.0
    door_height: float          = 7.0

    # Windows
    window_living_width: float  = 5.0
    window_bedroom_width: float = 4.0
    window_kitchen_width: float = 3.5
    window_bath_width: float    = 2.0
    window_std_width: float     = 3.5
    window_sill_height: float   = 3.0
    window_height: float        = 4.0

    # Hatch
    hatch_ext_pattern: str      = "ANSI31"
    hatch_ext_scale: float      = 0.5
    hatch_ext_angle: float      = 45.0
    hatch_int_pattern: str      = "ANSI31"
    hatch_int_scale: float      = 0.25
    hatch_int_angle: float      = 45.0
    hatch_column_pattern: str   = "SOLID"
    hatch_column_scale: float   = 1.0

    # Title block
    title_project_name: str     = "RESIDENTIAL FLOOR PLAN"
    title_client_name: str      = "CLIENT NAME"
    title_architect: str        = "ARCHITECT NAME"
    title_drawing_no: str       = "DR-01"
    title_revision: str         = "R0"
    title_scale: str            = "1:50"
    title_sheet: str            = "SHEET 1 OF 1"

    # Scale bar
    scale_bar_length: float     = 10.0
    scale_bar_segments: int     = 4

    # Electrical
    draw_electrical: bool       = True
    electrical_light_rooms: set = field(default_factory=lambda: {
        "living_room", "dining", "master_bedroom",
        "bedroom", "bedroom_2", "bedroom_3", "bedroom_4", "kitchen", "study"
    })
    electrical_fan_rooms: set   = field(default_factory=lambda: {
        "living_room", "master_bedroom", "bedroom",
        "bedroom_2", "bedroom_3", "bedroom_4", "dining"
    })
    electrical_outlet_rooms: set = field(default_factory=lambda: {
        "living_room", "kitchen", "study",
        "master_bedroom", "bedroom", "bedroom_2"
    })

    # Units
    unit_system: str            = "imperial"


# ─────────────────────────────────────────────────────────────────────────────
# Override Parser
# ─────────────────────────────────────────────────────────────────────────────

def _ft(val: float, unit: str) -> float:
    """Convert parsed number to feet based on unit keyword."""
    unit = unit.lower()
    if "mm" in unit:
        return val / 304.8
    if "cm" in unit:
        return val / 30.48
    if "inch" in unit or '"' in unit:
        return val / 12.0
    if "m" in unit and "mm" not in unit and "cm" not in unit:
        return val * 3.281
    # already feet
    return val


def parse_gfc_overrides(brief: str) -> Dict[str, Any]:
    """
    Parse user overrides from a natural-language brief.

    Supported patterns (case-insensitive):
      exterior wall <N> inch/feet/mm
      interior wall <N> inch/feet/mm
      partition <N> inch
      column <W>x<D> inch  |  column <N> inch
      setback front/rear/left/right <N> feet
      setback <N> feet        → all setbacks
      plot <W>x<D>            → plot dimensions in feet
      front setback <N>
      rear setback <N>
      <N> floor[s] / <N> storey[s]
      stair width <N>
      exterior wall 12 inch   → wall_ext_thickness = 1.0
      wall thickness <N>      → both ext and int
      electrical on/off
      metric / imperial
      scale 1:100 / scale 1:50
    """
    t = brief.lower()
    ov: Dict[str, Any] = {}

    # ── Wall thicknesses ─────────────────────────────────────────────────────
    m = re.search(r"ext(?:erior)?\s*wall[s]?\s+(\d+(?:\.\d+)?)\s*(inch(?:es)?|in\"|mm|cm|feet|ft|m\b)", t)
    if m:
        ov["wall_ext_thickness"] = round(_ft(float(m.group(1)), m.group(2)), 4)

    m = re.search(r"int(?:erior)?\s*wall[s]?\s+(\d+(?:\.\d+)?)\s*(inch(?:es)?|in\"|mm|cm|feet|ft|m\b)", t)
    if m:
        ov["wall_int_thickness"] = round(_ft(float(m.group(1)), m.group(2)), 4)

    m = re.search(r"partition\s+(\d+(?:\.\d+)?)\s*(inch(?:es)?|mm|cm|feet|ft|m\b)", t)
    if m:
        ov["wall_partition_thick"] = round(_ft(float(m.group(1)), m.group(2)), 4)

    # Generic "wall thickness N" → set both ext & int
    m = re.search(r"wall\s+thick(?:ness)?\s+(\d+(?:\.\d+)?)\s*(inch(?:es)?|mm|cm|feet|ft|m\b)", t)
    if m:
        v = round(_ft(float(m.group(1)), m.group(2)), 4)
        ov.setdefault("wall_ext_thickness", v)
        ov.setdefault("wall_int_thickness", v * 0.5)

    # ── Columns ──────────────────────────────────────────────────────────────
    m = re.search(r"column\s+(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*(inch(?:es)?|mm|cm|feet|ft)?", t)
    if m:
        unit = m.group(3) or "inch"
        ov["column_width"] = round(_ft(float(m.group(1)), unit), 4)
        ov["column_depth"] = round(_ft(float(m.group(2)), unit), 4)
    else:
        m = re.search(r"column\s+(\d+(?:\.\d+)?)\s*(inch(?:es)?|mm|cm|feet|ft|m\b)", t)
        if m:
            v = round(_ft(float(m.group(1)), m.group(2)), 4)
            ov["column_width"] = v
            ov["column_depth"] = v

    # ── Setbacks ─────────────────────────────────────────────────────────────
    for side in ("front", "rear", "back", "left", "right"):
        m = re.search(
            rf"(?:{side}\s+setback|setback\s+{side})\s+(\d+(?:\.\d+)?)\s*(feet|ft|m\b|mm)?", t
        )
        if m:
            unit = m.group(2) or "feet"
            val  = round(_ft(float(m.group(1)), unit), 2)
            key  = "setback_rear" if side == "back" else f"setback_{side}"
            ov[key] = val

    # Uniform setback: "setback 5 feet" (only if specific sides were not given)
    if not any(k.startswith("setback_") for k in ov):
        m = re.search(r"\bsetback\s+(\d+(?:\.\d+)?)\s*(feet|ft|m\b|mm)?", t)
        if m:
            prefix = t[:m.start()].strip().split()
            last_word = prefix[-1] if prefix else ""
            if last_word not in ("front", "rear", "back", "left", "right"):
                unit = m.group(2) or "feet"
                val  = round(_ft(float(m.group(1)), unit), 2)
                for k in ("setback_front", "setback_rear", "setback_left", "setback_right"):
                    ov[k] = val

    # ── Plot dimensions ───────────────────────────────────────────────────────
    m = re.search(r"plot\s+(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*(feet|ft|m\b)?", t)
    if m:
        unit = m.group(3) or "feet"
        ov["plot_width"] = round(_ft(float(m.group(1)), unit), 2)
        ov["plot_depth"] = round(_ft(float(m.group(2)), unit), 2)

    # ── Floor count ───────────────────────────────────────────────────────────
    m = re.search(r"(\d+)\s*(?:floor[s]?|stor(?:ey|y)[s]?)", t)
    if m:
        ov["floor_count"] = int(m.group(1))

    # ── Stair width ───────────────────────────────────────────────────────────
    m = re.search(r"stair(?:case)?\s+width\s+(\d+(?:\.\d+)?)\s*(feet|ft|inch(?:es)?)?", t)
    if m:
        unit = m.group(2) or "feet"
        ov["stair_width"] = round(_ft(float(m.group(1)), unit), 2)

    # ── Title block fields ────────────────────────────────────────────────────
    m = re.search(r"project\s+(?:name\s+)?[:\-]?\s*([A-Za-z0-9 ]+?)(?:\s*,|\s*\n|$)", brief)
    if m:
        ov["title_project_name"] = m.group(1).strip()

    m = re.search(r"client\s+(?:name\s+)?[:\-]?\s*([A-Za-z0-9 ]+?)(?:\s*,|\s*\n|$)", brief)
    if m:
        ov["title_client_name"] = m.group(1).strip()

    m = re.search(r"architect\s*[:\-]?\s*([A-Za-z0-9 ]+?)(?:\s*,|\s*\n|$)", brief)
    if m:
        ov["title_architect"] = m.group(1).strip()

    m = re.search(r"scale\s+1\s*[:/]\s*(\d+)", t)
    if m:
        ov["title_scale"] = f"1:{m.group(1)}"

    m = re.search(r"drawing\s+no\s*[:\-]?\s*([A-Za-z0-9\-]+)", t)
    if m:
        ov["title_drawing_no"] = m.group(1).strip()

    # ── Unit system ───────────────────────────────────────────────────────────
    if "metric" in t:
        ov["unit_system"] = "metric"
    elif "imperial" in t or " ft" in t or " feet" in t or " inch" in t:
        ov["unit_system"] = "imperial"

    # ── Electrical ────────────────────────────────────────────────────────────
    if "no electrical" in t or "without electrical" in t:
        ov["draw_electrical"] = False
    elif "with electrical" in t or "electrical layout" in t:
        ov["draw_electrical"] = True

    return ov


# ─────────────────────────────────────────────────────────────────────────────
# Merge
# ─────────────────────────────────────────────────────────────────────────────

def merge_params(overrides: Dict[str, Any]) -> GFCParams:
    """
    Merge GFC_DEFAULTS with user overrides to produce a GFCParams instance.
    Keys present in `overrides` win over defaults.
    """
    merged = dict(GFC_DEFAULTS)
    merged.update(overrides)

    # Build GFCParams, skipping set fields (they come from defaults in dataclass)
    kwargs = {}
    skip_sets = {"plumbing_wet_rooms", "electrical_light_rooms",
                 "electrical_fan_rooms", "electrical_outlet_rooms"}
    for f_name, default_val in GFC_DEFAULTS.items():
        if f_name in skip_sets:
            continue
        kwargs[f_name] = merged.get(f_name, default_val)

    return GFCParams(**kwargs)
