"""
AutoCAD Agentic MCP Package
===========================
Multi-agent architectural design and drafting engine exposed over Model Context Protocol (MCP).
Supports standard schematic floor plans and full Good-for-Construction (GFC) drawings.
"""

from .knowledge import BUILDING_CODES, FURNITURE_TEMPLATES, BHK_ROOM_CONFIGS, LAYOUT_TEMPLATES, GFC_LAYER_CONFIGS
from .spatial_planner import create_spatial_plan, create_gfc_plan, parse_brief
from .structural_validator import validate_plan
from .drafter import plan_to_batch_ops, gfc_plan_to_batch_ops
from .inspector import inspect_drawing
from .reviser import generate_fixes
from .orchestrator import DesignOrchestrator
from .server import AutoCADAgenticServer
from .gfc_parameters import GFC_DEFAULTS, GFCParams, merge_params, parse_gfc_overrides

__all__ = [
    "BUILDING_CODES",
    "FURNITURE_TEMPLATES",
    "BHK_ROOM_CONFIGS",
    "LAYOUT_TEMPLATES",
    "GFC_LAYER_CONFIGS",
    "create_spatial_plan",
    "create_gfc_plan",
    "parse_brief",
    "validate_plan",
    "plan_to_batch_ops",
    "gfc_plan_to_batch_ops",
    "inspect_drawing",
    "generate_fixes",
    "DesignOrchestrator",
    "AutoCADAgenticServer",
    "GFC_DEFAULTS",
    "GFCParams",
    "merge_params",
    "parse_gfc_overrides",
]
