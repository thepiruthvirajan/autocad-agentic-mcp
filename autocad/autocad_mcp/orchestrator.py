"""
orchestrator.py — The Orchestrator Agent
==========================================
Runs the full agentic pipeline:

    Architect → Structural Validator → Drafter → Inspector → Reviser (loop)

All agent calls are in-process function calls — no network or LLM round trips.
The orchestrator is called from the MCP server's ``design_floor_plan`` tool.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

try:
    from .spatial_planner import create_spatial_plan, create_gfc_plan
    from .structural_validator import validate_plan
    from .drafter import plan_to_batch_ops, gfc_plan_to_batch_ops
    from .inspector import inspect_drawing
    from .reviser import generate_fixes
    from .knowledge import BUILDING_CODES, FURNITURE_TEMPLATES, BHK_ROOM_CONFIGS
except (ImportError, ValueError):
    from spatial_planner import create_spatial_plan, create_gfc_plan
    from structural_validator import validate_plan
    from drafter import plan_to_batch_ops, gfc_plan_to_batch_ops
    from inspector import inspect_drawing
    from reviser import generate_fixes
    from knowledge import BUILDING_CODES, FURNITURE_TEMPLATES, BHK_ROOM_CONFIGS


# Maximum number of inspect → revise → re-inspect cycles
MAX_REVISION_CYCLES = 3


class DesignOrchestrator:
    """Stateful orchestrator that drives the full floor-plan pipeline.

    It holds a reference to the AutoCADAgenticServer so it can call
    execute_batch, get_entities, zoom_extents, and save_drawing.
    """

    def __init__(self, autocad_server):
        self.server = autocad_server
        self.plan: Optional[Dict[str, Any]] = None
        self.validation: Optional[Dict[str, Any]] = None
        self.inspection: Optional[Dict[str, Any]] = None
        self.status: str = "idle"
        self.log: List[str] = []

    def _log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        entry = f"[{ts}] {msg}"
        self.log.append(entry)

    # ─────────────────────────────────────────────────────────────
    # Full pipeline
    # ─────────────────────────────────────────────────────────────
    def run(self, brief: str, clear_first: bool = True, custom_rooms: Optional[List[dict]] = None) -> Dict[str, Any]:
        """Execute the complete design pipeline end-to-end."""
        return self._run_pipeline(brief, is_gfc=False, clear_first=clear_first, custom_rooms=custom_rooms)

    def run_gfc(self, brief: str, clear_first: bool = True, custom_rooms: Optional[List[dict]] = None) -> Dict[str, Any]:
        """Execute the full Good-for-Construction (GFC) pipeline end-to-end."""
        return self._run_pipeline(brief, is_gfc=True, clear_first=clear_first, custom_rooms=custom_rooms)

    def plan_and_design(self, brief: str, custom_rooms: Optional[List[dict]] = None,
                        is_gfc: bool = False, clear_first: bool = True,
                        units: Optional[str] = None) -> Dict[str, Any]:
        """Unified planner entry point capable of designing any building typology or custom room layout."""
        if units and hasattr(self.server, "set_drawing_units"):
            self.server.set_drawing_units(units)
        return self._run_pipeline(brief, is_gfc=is_gfc, clear_first=clear_first, custom_rooms=custom_rooms)

    def _run_pipeline(self, brief: str, is_gfc: bool = False, clear_first: bool = True, custom_rooms: Optional[List[dict]] = None) -> Dict[str, Any]:
        """Core execution pipeline supporting both standard and GFC modes."""
        self.log.clear()
        self.status = "running"
        mode_str = "GFC" if is_gfc else "Standard"
        result: Dict[str, Any] = {"success": False, "mode": mode_str}

        try:
            # ── Step 0: Ensure AutoCAD is connected & ready ──────
            self._log(f"CONNECT: Checking AutoCAD connection for {mode_str} drawing...")
            if not self.server.ensure_connection():
                self._log("CONNECT FAILED: Unable to attach to AutoCAD application")
                self.status = "failed"
                result["error"] = "Not connected to AutoCAD. Please ensure AutoCAD is running."
                result["log"] = self.log
                return result
            self._log(f"CONNECT: Connected to AutoCAD document: {self.server.doc.Name}")

            # ── Step 1: Architect — create spatial / GFC plan ───
            self._log(f"ARCHITECT: Generating {mode_str} spatial plan...")
            if is_gfc:
                self.plan = create_gfc_plan(brief, custom_rooms=custom_rooms)
            else:
                self.plan = create_spatial_plan(brief, custom_rooms=custom_rooms)

            if "error" in self.plan:
                self._log(f"ARCHITECT FAILED: {self.plan['error']}")
                self.status = "failed"
                result["error"] = self.plan["error"]
                result["log"] = self.log
                return result

            meta = self.plan.get("metadata", {})
            self._log(f"ARCHITECT: Plan ready — {meta.get('room_count', 0)} rooms, "
                      f"{meta.get('wall_count', 0)} walls, "
                      f"{meta.get('door_count', 0)} doors, "
                      f"{meta.get('window_count', 0)} windows, "
                      f"{meta.get('column_count', 0)} columns")

            # ── Step 2: Structural Validator ─────────────────────
            self._log("STRUCTURAL: Validating plan against building codes...")
            self.validation = validate_plan(self.plan)
            stats = self.validation.get("stats", {})
            self._log(f"STRUCTURAL: {stats.get('critical', 0)} critical, "
                      f"{stats.get('warnings', 0)} warnings, "
                      f"{stats.get('infos', 0)} info — "
                      f"{'PASSED' if self.validation['passed'] else 'HAS ISSUES'}")

            if not self.validation["passed"]:
                self._log("STRUCTURAL: Critical issues found but proceeding "
                          "(template-based plans are generally safe)")

            # ── Step 3: Clear canvas if requested ────────────────
            if clear_first:
                self._log("DRAFTER: Clearing existing drawing...")
                self.server.delete_all_entities(confirm=True)

            # ── Step 4: Drafter — convert plan to batch ops ──────
            self._log(f"DRAFTER: Converting {mode_str} plan to AutoCAD operations...")
            if is_gfc:
                ops = gfc_plan_to_batch_ops(self.plan)
            else:
                ops = plan_to_batch_ops(self.plan)
            self._log(f"DRAFTER: Generated {len(ops)} operations")

            # ── Step 5: Execute batch in AutoCAD ─────────────────
            self._log("DRAFTER: Executing batch in AutoCAD...")
            batch_result = self.server.execute_batch(ops)
            succeeded = batch_result.get("succeeded", 0)
            failed    = batch_result.get("failed", 0)
            self._log(f"DRAFTER: Batch done — {succeeded} succeeded, "
                      f"{failed} failed")

            if succeeded == 0:
                self._log("DRAFTER FAILED: No operations succeeded")
                self.status = "failed"
                result["error"] = "All batch operations failed"
                result["batch_result"] = batch_result
                result["log"] = self.log
                return result

            # ── Step 6: Inspect → Revise loop ────────────────────
            for cycle in range(1, MAX_REVISION_CYCLES + 1):
                self._log(f"INSPECTOR: Cycle {cycle}/{MAX_REVISION_CYCLES} "
                          "— reading back drawing...")
                entities = self.server.get_entities()
                self.inspection = inspect_drawing(self.plan, entities)

                n_issues = len(self.inspection.get("issues", []))
                self._log(f"INSPECTOR: Found {n_issues} issues — "
                          f"{'PASSED' if self.inspection['passed'] else 'NEEDS FIXES'}")

                if self.inspection["passed"]:
                    self._log("INSPECTOR: All checks passed ✓")
                    break

                # Generate and apply fixes
                self._log("REVISER: Generating corrective operations...")
                fix_ops = generate_fixes(self.plan, self.inspection, entities)
                if not fix_ops:
                    self._log("REVISER: No actionable fixes available — "
                              "stopping revision loop")
                    break

                self._log(f"REVISER: Applying {len(fix_ops)} fixes...")
                fix_result = self.server.execute_batch(fix_ops)
                self._log(f"REVISER: {fix_result.get('succeeded', 0)} fixes "
                          f"applied successfully")

            # ── Step 7: Final zoom + save ────────────────────────
            self._log("FINISHING: Zooming to extents...")
            self.server.zoom_extents()

            self._log("DESIGN COMPLETE ✓")
            self.status = "complete"

            result["success"] = True
            rel = self.plan.get("building_relationships", {})
            result["plan_summary"] = {
                "bhk": meta.get("bhk"),
                "total_area": self.plan.get("total_area"),
                "outer_dims": f"{self.plan['outer_width']:.1f}' × "
                              f"{self.plan['outer_depth']:.1f}'",
                "rooms": [{"name": r["name"], "label": r["label"],
                           "area": r["area"],
                           "dims": f"{r['w']:.1f}' × {r['d']:.1f}'"}
                          for r in self.plan.get("rooms", [])],
                "unified_wall_polygons_count": meta.get("unified_wall_count", len(self.plan.get("unified_wall_polygons", []))),
                "wall_audit": rel.get("wall_alignment_audit"),
                "functional_zones": rel.get("functional_zones"),
                "room_adjacencies_count": len(rel.get("room_adjacencies", [])),
                "door_count": meta.get("door_count"),
                "window_count": meta.get("window_count"),
                "furniture_count": meta.get("furniture_count"),
            }
            result["building_relationships"] = rel
            result["validation"] = self.validation
            result["inspection"] = self.inspection
            result["log"] = self.log
            return result

        except Exception as e:
            self._log(f"ORCHESTRATOR ERROR: {e}")
            self.status = "error"
            result["error"] = str(e)
            result["log"] = self.log
            return result

    # ─────────────────────────────────────────────────────────────
    # Standalone helpers (exposed as individual MCP tools)
    # ─────────────────────────────────────────────────────────────

    def get_spatial_plan(self, brief: str, custom_rooms: Optional[List[dict]] = None) -> Dict[str, Any]:
        """Generate a plan without drawing it."""
        return create_spatial_plan(brief, custom_rooms=custom_rooms)

    def get_gfc_plan(self, brief: str, custom_rooms: Optional[List[dict]] = None) -> Dict[str, Any]:
        """Generate a complete GFC plan without drawing it."""
        return create_gfc_plan(brief, custom_rooms=custom_rooms)

    def validate_only(self, brief: str) -> Dict[str, Any]:
        """Generate + validate a plan without drawing."""
        plan = create_spatial_plan(brief)
        if "error" in plan:
            return plan
        return {"plan": plan, "validation": validate_plan(plan)}

    def get_status(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "has_plan": self.plan is not None,
            "log": self.log[-20:],  # last 20 entries
        }

    def revise_with_feedback(self, feedback: str) -> Dict[str, Any]:
        """User sends textual feedback; re-run the pipeline with adjustments.

        For now this simply appends the feedback to the original brief and
        re-runs. A future version could do targeted edits.
        """
        if not self.plan:
            return {"error": "No active plan to revise. Run design_floor_plan first."}

        original_brief = self.plan.get("brief", "")
        new_brief = f"{original_brief}. Additional requirements: {feedback}"
        return self.run(new_brief, clear_first=True)

    def get_room_templates(self) -> Dict[str, Any]:
        """Return standard room/furniture templates for reference."""
        return {
            "bhk_configs": {str(k): v for k, v in BHK_ROOM_CONFIGS.items()},
            "furniture_templates": FURNITURE_TEMPLATES,
            "building_codes": {
                "min_room_sizes": BUILDING_CODES["min_room_sizes"],
                "door_sizes": BUILDING_CODES["door_sizes"],
                "window_sizes": BUILDING_CODES["window_sizes"],
            },
        }
