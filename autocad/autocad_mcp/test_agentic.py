"""
Test suite for the AutoCAD Agentic Multi-Agent System (including GFC upgrade).
Tests:
- Brief parsing (BHK, sqft, sqm, orientations, extras)
- Spatial planner for 1BHK, 2BHK, 3BHK, 4BHK
- Structural validator (codes, room sizes, clearances, coverage)
- Drafter (batch operation generation, layer mapping, entity counts)
- Inspector (simulated entity read-back, mismatch detection)
- Reviser (fix generation for missing entities/layers/labels)
- Orchestrator (mock AutoCAD server simulation)
- GFC Parameters (prompt override parsing & default merging)
- GFC Spatial Plan (column grid, plumbing shafts, setbacks, section markers, electrical)
- GFC Drafter (hatch, schedule table, title block, scale bar)
- GFC Orchestrator End-to-End
"""

import sys
import unittest
from pathlib import Path

# Ensure autocad_mcp is importable
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from autocad_mcp.knowledge import BUILDING_CODES, LAYOUT_TEMPLATES, BHK_ROOM_CONFIGS
from autocad_mcp.spatial_planner import parse_brief, create_spatial_plan, create_gfc_plan, compute_outer_dims
from autocad_mcp.structural_validator import validate_plan
from autocad_mcp.drafter import plan_to_batch_ops, gfc_plan_to_batch_ops
from autocad_mcp.inspector import inspect_drawing
from autocad_mcp.reviser import generate_fixes
from autocad_mcp.orchestrator import DesignOrchestrator
from autocad_mcp.gfc_parameters import parse_gfc_overrides, merge_params, GFC_DEFAULTS


class MockAutoCADServer:
    """Mock server to simulate AutoCAD COM interaction during tests."""
    def __init__(self):
        self.entities = []
        self.layers = {}
        self.connected = True
        self.handle_counter = 1000
        self.doc = type("Doc", (), {"Name": "MockDrawing.dwg"})()

    def ensure_connection(self):
        return True

    def delete_all_entities(self, confirm=True):
        self.entities.clear()
        return {"success": True, "deleted_count": 0}

    def execute_batch(self, operations):
        succeeded = 0
        results = []
        for op in operations:
            tool = op.get("tool")
            params = op.get("params", {})
            self.handle_counter += 1
            handle = hex(self.handle_counter)

            if tool == "create_layer":
                self.layers[params["name"]] = params.get("color", "white")
                results.append({"tool": tool, "result": {"success": True, "layer": params["name"]}})
                succeeded += 1
            elif tool in ("create_wall", "create_polyline"):
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbPolyline",
                    "layer": params.get("layer", "WALLS"),
                    "points": params.get("points") or [params.get("start"), params.get("end")],
                })
                results.append({"tool": tool, "result": {"success": True, "handle": handle}})
                succeeded += 1
            elif tool == "create_door":
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbLine",
                    "layer": params.get("layer", "DOORS"),
                })
                self.entities.append({
                    "handle": hex(self.handle_counter + 1),
                    "type": "AcDbArc",
                    "layer": params.get("layer", "DOORS"),
                })
                self.handle_counter += 1
                results.append({"tool": tool, "result": {"success": True, "handles": [handle]}})
                succeeded += 1
            elif tool == "create_window":
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbLine",
                    "layer": params.get("layer", "WINDOWS"),
                })
                results.append({"tool": tool, "result": {"success": True, "handles": [handle]}})
                succeeded += 1
            elif tool == "create_furniture_symbol":
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbPolyline",
                    "layer": params.get("layer", "FURNITURE"),
                })
                results.append({"tool": tool, "result": {"success": True, "handle": handle}})
                succeeded += 1
            elif tool == "create_text":
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbText",
                    "layer": params.get("layer", "ANNOTATION"),
                    "text": params.get("text", ""),
                })
                results.append({"tool": tool, "result": {"success": True, "handle": handle}})
                succeeded += 1
            elif tool == "create_dimension":
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbAlignedDimension",
                    "layer": params.get("layer", "DIMENSIONS"),
                })
                results.append({"tool": tool, "result": {"success": True, "handle": handle}})
                succeeded += 1
            elif tool == "create_rectangle":
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbPolyline",
                    "layer": params.get("layer", "0"),
                })
                results.append({"tool": tool, "result": {"success": True, "handle": handle}})
                succeeded += 1
            elif tool == "create_line":
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbLine",
                    "layer": params.get("layer", "0"),
                })
                results.append({"tool": tool, "result": {"success": True, "handle": handle}})
                succeeded += 1
            elif tool == "create_circle":
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbCircle",
                    "layer": params.get("layer", "0"),
                })
                results.append({"tool": tool, "result": {"success": True, "handle": handle}})
                succeeded += 1
            elif tool == "create_hatch":
                self.entities.append({
                    "handle": handle,
                    "type": "AcDbHatch",
                    "layer": params.get("layer", "HATCH"),
                })
                results.append({"tool": tool, "result": {"success": True, "handle": handle}})
                succeeded += 1
            else:
                results.append({"tool": tool, "result": {"success": True}})
                succeeded += 1

        return {"total_ops": len(operations), "succeeded": succeeded, "failed": 0, "results": results}

    def get_entities(self, max_entities=None, layer=None, entity_type=None):
        filtered = self.entities
        if layer:
            filtered = [e for e in filtered if e.get("layer") == layer]
        if entity_type:
            filtered = [e for e in filtered if e.get("type") == entity_type]

        by_layer = {}
        for e in filtered:
            l = e.get("layer", "0")
            by_layer[l] = by_layer.get(l, 0) + 1

        return {
            "total_in_drawing": len(filtered),
            "returned_count": len(filtered),
            "entities": filtered,
            "count_by_layer": by_layer,
        }

    def zoom_extents(self):
        return {"success": True}

    def save_drawing(self, path=None):
        return {"success": True, "path": path or "mock.dwg"}


class TestAgenticFloorPlan(unittest.TestCase):

    def test_brief_parser(self):
        p1 = parse_brief("Spacious 3BHK luxury apartment, 1500 sqft, north facing with pooja room")
        self.assertEqual(p1["num_bedrooms"], 3)
        self.assertEqual(p1["total_area"], 1500.0)
        self.assertEqual(p1["orientation"], "north")
        self.assertIn("pooja", p1["extras"])

        p2 = parse_brief("1 bed 50 sqm east facing")
        self.assertEqual(p2["num_bedrooms"], 1)
        self.assertAlmostEqual(p2["total_area"], 50 * 10.764, places=1)
        self.assertEqual(p2["orientation"], "east")

    def test_all_bhk_layouts(self):
        for bhk in (1, 2, 3, 4):
            brief = f"{bhk}BHK apartment"
            plan = create_spatial_plan(brief)
            self.assertNotIn("error", plan, f"Failed for {bhk}BHK")
            self.assertGreater(len(plan["rooms"]), 0)
            self.assertGreater(len(plan["walls"]), 0)
            self.assertGreater(len(plan["doors"]), 0)
            self.assertGreater(len(plan["windows"]), 0)
            self.assertGreater(len(plan["furniture"]), 0)
            self.assertGreater(len(plan["labels"]), 0)

            # Validate structural rules
            val = validate_plan(plan)
            # Critical errors must be 0
            self.assertTrue(val["passed"], f"Structural validation failed for {bhk}BHK: {val['issues']}")

    def test_drafter_batch_ops(self):
        plan = create_spatial_plan("3BHK 1200 sqft")
        ops = plan_to_batch_ops(plan)
        self.assertGreater(len(ops), 50)

        # Check operation tools
        tools = {op["tool"] for op in ops}
        self.assertTrue("create_polyline" in tools or "create_wall" in tools)
        self.assertIn("create_door", tools)
        self.assertIn("create_window", tools)
        self.assertIn("create_furniture_symbol", tools)
        self.assertIn("create_text", tools)
        self.assertIn("create_dimension", tools)

    def test_inspector_and_reviser(self):
        plan = create_spatial_plan("2BHK 850 sqft")
        mock_server = MockAutoCADServer()
        ops = plan_to_batch_ops(plan)
        mock_server.execute_batch(ops)

        # Run inspector
        entities = mock_server.get_entities()
        inspection = inspect_drawing(plan, entities)
        self.assertTrue(inspection["passed"], f"Inspection failed: {inspection['issues']}")

        # Simulate missing labels
        inspection_broken = {
            "passed": False,
            "issues": [
                {"category": "missing_labels", "expected": ["Living Room"], "actual": []}
            ]
        }
        fixes = generate_fixes(plan, inspection_broken, entities)
        self.assertGreater(len(fixes), 0)
        self.assertEqual(fixes[0]["tool"], "create_text")
        self.assertEqual(fixes[0]["params"]["text"], "Living Room")

    def test_orchestrator_end_to_end(self):
        mock_server = MockAutoCADServer()
        orchestrator = DesignOrchestrator(mock_server)
        res = orchestrator.run("3BHK apartment 1200 sqft north facing")

        self.assertTrue(res["success"])
        self.assertEqual(orchestrator.status, "complete")
        self.assertGreater(len(mock_server.entities), 40)
        self.assertIn("plan_summary", res)
        self.assertEqual(res["plan_summary"]["bhk"], 3)

    # ─────────────────────────────────────────────────────────────
    # GFC Upgrade Tests
    # ─────────────────────────────────────────────────────────────

    def test_gfc_parameters_parsing_and_defaults(self):
        # 1. Test defaults
        params = merge_params({})
        self.assertEqual(params.wall_ext_thickness, GFC_DEFAULTS["wall_ext_thickness"])
        self.assertEqual(params.column_width, 0.75)
        self.assertEqual(params.column_depth, 1.0)
        self.assertEqual(params.setback_front, 10.0)

        # 2. Test overrides
        brief = "3BHK 1200 sqft, exterior wall 12 inch, interior wall 6 inch, front setback 15 feet, column 12x12 inch, 2 floors"
        overrides = parse_gfc_overrides(brief)
        self.assertEqual(overrides["wall_ext_thickness"], 1.0)      # 12 inches = 1.0 ft
        self.assertEqual(overrides["wall_int_thickness"], 0.5)      # 6 inches = 0.5 ft
        self.assertEqual(overrides["setback_front"], 15.0)
        self.assertEqual(overrides["column_width"], 1.0)
        self.assertEqual(overrides["column_depth"], 1.0)
        self.assertEqual(overrides["floor_count"], 2)

        merged = merge_params(overrides)
        self.assertEqual(merged.wall_ext_thickness, 1.0)
        self.assertEqual(merged.setback_front, 15.0)
        self.assertEqual(merged.floor_count, 2)
        # Unspecified should retain default
        self.assertEqual(merged.setback_rear, 5.0)

    def test_gfc_spatial_plan(self):
        brief = "3BHK 1200 sqft north facing, exterior wall 12 inch, 2 floors"
        plan = create_gfc_plan(brief)

        self.assertNotIn("error", plan)
        self.assertTrue(plan["metadata"].get("gfc_complete"))
        self.assertGreater(len(plan["columns"]), 0)
        self.assertGreater(len(plan["grid_axes"]), 0)
        self.assertGreater(len(plan["plumbing_shafts"]), 0)
        self.assertIsNotNone(plan["staircase"])
        self.assertIsNotNone(plan["site"])
        self.assertGreater(len(plan["section_markers"]), 0)
        self.assertGreater(len(plan["electrical"]), 0)

        # Check door IDs assigned
        for d in plan["doors"]:
            self.assertTrue(d.get("id", "").startswith("D"))

        # Validation
        val = validate_plan(plan)
        self.assertTrue(val["passed"], f"GFC Validation failed: {val['issues']}")

    def test_gfc_drafter_batch_ops(self):
        plan = create_gfc_plan("3BHK 1200 sqft north facing, 2 floors")
        ops = gfc_plan_to_batch_ops(plan)
        self.assertGreater(len(ops), 100)

        tools = {op["tool"] for op in ops}
        self.assertTrue("create_polyline" in tools or "create_wall" in tools)
        self.assertIn("create_door", tools)
        self.assertIn("create_window", tools)
        self.assertIn("create_furniture_symbol", tools)
        self.assertIn("create_text", tools)
        self.assertIn("create_dimension", tools)
        self.assertIn("create_rectangle", tools)
        self.assertIn("create_line", tools)
        self.assertIn("create_circle", tools)
        self.assertIn("create_hatch", tools)

        # Verify schedule text operations exist
        texts = [op["params"].get("text", "") for op in ops if op["tool"] == "create_text"]
        self.assertTrue(any("DOOR SCHEDULE" in t for t in texts))
        self.assertTrue(any("WINDOW SCHEDULE" in t for t in texts))
        self.assertTrue(any("SCALE BAR" in t for t in texts))
        self.assertTrue(any("ROAD / STREET" in t for t in texts))

    def test_gfc_orchestrator_end_to_end(self):
        mock_server = MockAutoCADServer()
        orchestrator = DesignOrchestrator(mock_server)
        res = orchestrator.run_gfc("3BHK apartment 1200 sqft north facing, exterior wall 12 inch, front setback 15 feet")

        self.assertTrue(res["success"])
        self.assertEqual(res["mode"], "GFC")
        self.assertEqual(orchestrator.status, "complete")
        self.assertGreater(len(mock_server.entities), 80)
        self.assertIn("plan_summary", res)

    def test_unified_wall_network_and_relationships(self):
        plan = create_spatial_plan("3BHK 1200 sqft")
        self.assertIn("unified_wall_polygons", plan)
        self.assertGreater(len(plan["unified_wall_polygons"]), 0)

        # Check relationships graph
        rel = plan.get("building_relationships")
        self.assertIsNotNone(rel)
        self.assertIn("functional_zones", rel)
        self.assertIn("room_adjacencies", rel)
        self.assertIn("building_envelope", rel)
        self.assertIn("wall_alignment_audit", rel)

        audit = rel["wall_alignment_audit"]
        self.assertEqual(audit["status"], "PASS")
        self.assertTrue(audit["wall_alignment_verified"])
        self.assertTrue(audit["overlapping_rectangles_trimmed"])

        # Check batch ops use create_polyline on WALLS
        ops = plan_to_batch_ops(plan)
        wall_ops = [op for op in ops if op.get("params", {}).get("layer") == "WALLS"]
        self.assertGreater(len(wall_ops), 0)
        self.assertTrue(all(op["tool"] == "create_polyline" for op in wall_ops))

    def test_create_layer_preserve_existing_color(self):
        from server import AutoCADAgenticServer
        srv = AutoCADAgenticServer()
        class MockLayer:
            def __init__(self, name, color=4): # Cyan = 4
                self.Name = name
                self.Color = color
                self.Description = ""
        class MockLayers:
            def __init__(self):
                self._layers = {"WALLS_INNER": MockLayer("WALLS_INNER", color=4)}
            def Item(self, name):
                if name in self._layers:
                    return self._layers[name]
                raise Exception("Not found")
            def Add(self, name):
                l = MockLayer(name, color=7)
                self._layers[name] = l
                return l

        srv.doc = type("MockDoc", (), {"Name": "MockDrawing.dwg", "Layers": MockLayers()})()
        srv.acad_app = type("MockApp", (), {"ActiveDocument": srv.doc})()
        srv.connected = True

        # Calling create_layer without specifying color must NOT change existing cyan (4)
        res = srv.create_layer("WALLS_INNER")
        self.assertTrue(res["success"])
        self.assertTrue(res["already_existed"])
        self.assertEqual(res["color"], 4)
        self.assertEqual(srv.doc.Layers.Item("WALLS_INNER").Color, 4)

        # Calling create_layer with explicit color white (7) updates it
        res2 = srv.create_layer("WALLS_INNER", color="white")
        self.assertTrue(res2["success"])
        self.assertEqual(res2["color"], 7)
        self.assertEqual(srv.doc.Layers.Item("WALLS_INNER").Color, 7)

    def test_join_and_trim_walls(self):
        from server import AutoCADAgenticServer
        srv = AutoCADAgenticServer()
        # Define T-junction: two segments meeting at (10, 10)
        centerlines = [
            [[0, 10], [20, 10]],
            [[10, 0], [10, 10]],
        ]
        res = srv.join_and_trim_walls(centerlines, wall_thickness=0.75, draw=False)
        self.assertTrue(res["success"])
        self.assertEqual(res["polygon_count"], 1)
        self.assertEqual(len(res["loops"]), 1)
        # Verify seamless outer boundary (exterior loop has more than 4 points and welds seamlessly)
        self.assertGreater(len(res["loops"][0]["exterior"]), 6)

    def test_in_place_editing_dispatch_table(self):
        from server import AutoCADAgenticServer
        srv = AutoCADAgenticServer()
        table = srv._dispatch_table()
        required_tools = [
            "move_entities", "rotate_entities", "scale_entities",
            "offset_entity", "modify_polyline_points", "delete_entities",
            "create_column", "create_staircase", "join_and_trim_walls",
            "cut_wall_opening", "set_drawing_units", "plan_and_design",
        ]
        for tool in required_tools:
            self.assertIn(tool, table, f"Missing tool in dispatch table: {tool}")

    def test_custom_rooms_plan(self):
        from spatial_planner import create_spatial_plan
        custom = [
            {"name": "living", "label": "MAIN HALL", "x": 0, "y": 0, "w": 25, "d": 18, "type": "living"},
            {"name": "office", "label": "EXECUTIVE OFFICE", "x": 25, "y": 0, "w": 15, "d": 18, "type": "office"},
            {"name": "storage", "label": "STORAGE", "x": 0, "y": 18, "w": 40, "d": 8, "type": "utility"},
        ]
        plan = create_spatial_plan("Custom Commercial Workspace", custom_rooms=custom)
        self.assertEqual(len(plan["rooms"]), 3)
        self.assertEqual(plan["outer_width"], 40.0)
        self.assertEqual(plan["outer_depth"], 26.0)
        self.assertIn("unified_wall_polygons", plan)
        self.assertGreater(len(plan["unified_wall_polygons"]), 0)

    def test_plan_and_design_all_typologies(self):
        from spatial_planner import create_spatial_plan
        for typo, expected in [
            ("modern studio loft", "studio"),
            ("dental clinic with 3 operatory rooms", "clinic"),
            ("corporate tech office", "office"),
            ("luxury 5bhk penthouse villa", "5bhk"),
        ]:
            plan = create_spatial_plan(typo)
            self.assertEqual(plan["metadata"]["template"], expected)
            self.assertGreater(len(plan["rooms"]), 1)
            self.assertGreater(len(plan["unified_wall_polygons"]), 0)

    def test_cut_wall_opening_column_staircase_units(self):
        from server import AutoCADAgenticServer
        srv = AutoCADAgenticServer()
        created_lines = []
        created_polys = []

        class MockEntity:
            def __init__(self, handle, coords, layer="WALLS"):
                self.Handle = handle
                self.Coordinates = coords
                self.Layer = layer
                self.Closed = True
                self.deleted = False
            def Delete(self):
                self.deleted = True
            def Update(self):
                pass

        mock_wall = MockEntity("H100", [0.0, 0.0, 20.0, 0.0, 20.0, 1.0, 0.0, 1.0])

        srv._get_entity = lambda target: mock_wall if target == "H100" else None
        srv.ensure_connection = lambda: True
        srv._regen = lambda: None
        srv.create_polyline = lambda points, closed=True, layer="WALLS": (
            created_polys.append((points, layer)), {"success": True, "handle": f"POLY_{len(created_polys)}"}
        )[1]
        srv.create_line = lambda start, end, layer="STAIRS": (
            created_lines.append((start, end, layer)), {"success": True, "handle": f"LINE_{len(created_lines)}"}
        )[1]
        srv.create_text = lambda position, text, height=0.5, layer="TEXT": {"success": True, "handle": "TXT_1"}
        srv.create_hatch = lambda x, y, w, h, pattern="SOLID", layer="COLUMNS_HATCH": {"success": True, "handle": "HATCH_1"}

        # 1. Test cut_wall_opening
        cut_res = srv.cut_wall_opening("H100", opening_start=[8.0, 0.0], opening_end=[12.0, 0.0], opening_depth=3.0)
        self.assertTrue(cut_res["success"])
        self.assertTrue(mock_wall.deleted)
        self.assertEqual(cut_res["result_polygon_count"], 2)
        self.assertEqual(len(cut_res["new_handles"]), 2)

        # 2. Test create_column
        col_res = srv.create_column(x=15.0, y=10.0, width=1.0, depth=1.0, label="C1")
        self.assertTrue(col_res["success"])
        self.assertIsNotNone(col_res["handle"])
        self.assertEqual(col_res["bounds"], [14.5, 9.5, 15.5, 10.5])

        # 3. Test create_staircase
        stair_res = srv.create_staircase(start_point=[0.0, 0.0], num_risers=10, tread_depth=0.833, width=3.0)
        self.assertTrue(stair_res["success"])
        self.assertEqual(stair_res["num_risers"], 10)
        self.assertGreater(len(stair_res["handles"]), 0)

        # 4. Test set_drawing_units
        vars_set = {}
        srv.doc = type("MockDoc", (), {"SetVariable": lambda self_inst, var, val: vars_set.update({var: val})})()
        srv.set_drawing_units("feet")
        self.assertEqual(vars_set["INSUNITS"], 2)
        srv.set_drawing_units("meters")
        self.assertEqual(vars_set["INSUNITS"], 6)

    def test_spline_and_bulge_polyline(self):
        from server import AutoCADAgenticServer
        srv = AutoCADAgenticServer()
        created_bulges = []
        created_splines = []

        class MockPolyline:
            def __init__(self, coords):
                self.Handle = "POLY_BULGE_1"
                self.Coordinates = coords
                self.Closed = False
                self.bulges = {}
            def SetBulge(self, idx, b):
                self.bulges[idx] = b
                created_bulges.append((idx, b))

        class MockSpline:
            def __init__(self, pts):
                self.Handle = "SPLINE_1"
                self.Closed = False
                created_splines.append(pts)

        srv.doc = type("MockDoc", (), {
            "ModelSpace": type("MockMS", (), {
                "AddLightWeightPolyline": lambda self_inst, coords: MockPolyline(coords),
                "AddSpline": lambda self_inst, pts, t1=None, t2=None: MockSpline(pts),
            })()
        })()
        srv.connected = True
        srv.ensure_connection = lambda: True
        srv._regen = lambda: None

        # 1. Polyline with bulges
        pts = [[0, 0, 0.5], [10, 0], [10, 10, -0.5], [0, 10]]
        res = srv.create_polyline(pts, closed=True)
        self.assertTrue(res["success"])
        self.assertTrue(res["has_curves"])
        self.assertEqual(len(created_bulges), 2)
        self.assertEqual(created_bulges[0], (0, 0.5))

        # 2. Spline
        fit_pts = [[0, 0], [5, 10], [10, 0], [15, 10]]
        s_res = srv.create_spline(fit_pts)
        self.assertTrue(s_res["success"])
        self.assertEqual(s_res["type"], "AcDbSpline")
        self.assertEqual(len(created_splines), 1)

    def test_text_justification_and_mtext(self):
        from server import AutoCADAgenticServer
        srv = AutoCADAgenticServer()
        alignments = []

        class MockText:
            def __init__(self, text, pos, ht):
                self.Handle = "TXT_1"
                self.Text = text
                self.Alignment = 0
                self.TextAlignmentPoint = pos
                self.Rotation = 0

        class MockMText:
            def __init__(self, pos, w, text):
                self.Handle = "MTXT_1"
                self.AttachmentPoint = 1
                self.Height = 1.0
                self.Rotation = 0

        srv.doc = type("MockDoc", (), {
            "ModelSpace": type("MockMS", (), {
                "AddText": lambda self_inst, txt, pos, ht: (MockText(txt, pos, ht)),
                "AddMText": lambda self_inst, pos, w, txt: (MockMText(pos, w, txt)),
            })()
        })()
        srv.connected = True
        srv.ensure_connection = lambda: True
        srv._regen = lambda: None
        srv._use_layer = lambda layer: None

        # 1. Text with middle_center
        res = srv.create_text([10, 10], "ROOM 1", justification="middle_center")
        self.assertTrue(res["success"])
        self.assertEqual(res["justification"], "middle_center")

        # 2. MText with attachment
        m_res = srv.create_mtext([15, 20], "Line 1\\PLine 2", attachment="center")
        self.assertTrue(m_res["success"])
        self.assertEqual(m_res["attachment"], "center")

    def test_curved_architecture_tools(self):
        from server import AutoCADAgenticServer
        srv = AutoCADAgenticServer()
        polys_drawn = []
        arcs_drawn = []

        srv.create_polyline = lambda points, closed=True, layer="WALLS", color=None: (
            polys_drawn.append((points, closed, layer)),
            {"success": True, "handle": f"CWALL_{len(polys_drawn)}"}
        )[1]
        srv.create_arc = lambda center, radius, start_angle, end_angle, layer=None, color=None: (
            arcs_drawn.append((center, radius, start_angle, end_angle, layer)),
            {"success": True, "handle": f"ARC_{len(arcs_drawn)}"}
        )[1]
        srv.ensure_connection = lambda: True

        # 1. Curved wall
        cw = srv.create_curved_wall(center=[0, 0], radius=15.0, start_angle=0, end_angle=90, thickness=0.75)
        self.assertTrue(cw["success"])
        self.assertEqual(cw["type"], "CurvedWall")
        self.assertEqual(len(polys_drawn), 1)
        # Check that bulges were generated for concentric arcs
        pts = polys_drawn[0][0]
        self.assertEqual(len(pts), 4)
        self.assertNotEqual(pts[0][2], 0.0) # outer bulge
        self.assertNotEqual(pts[2][2], 0.0) # inner bulge

        # 2. Curved window
        cw_win = srv.create_curved_window(center=[0, 0], radius=15.0, start_angle=30, end_angle=60)
        self.assertTrue(cw_win["success"])
        self.assertEqual(len(arcs_drawn), 3) # glazing, outer sill, inner sill

    def test_run_command_and_file_import(self):
        import os
        import json
        from server import AutoCADAgenticServer
        srv = AutoCADAgenticServer()
        sent_commands = []

        srv.doc = type("MockDoc", (), {
            "SendCommand": lambda self_inst, cmd: sent_commands.append(cmd),
            "ModelSpace": type("MockMS", (), {"Count": 5})(),
        })()
        srv.connected = True
        srv.ensure_connection = lambda: True
        srv._regen = lambda: None

        # 1. run_autocad_command
        cmd_res = srv.run_autocad_command("_.REGION ALL")
        self.assertTrue(cmd_res["success"])
        self.assertEqual(len(sent_commands), 2) # escape + command

        # 2. eval_lisp
        lisp_res = srv.eval_lisp("(getvar \"CLAYER\")")
        self.assertTrue(lisp_res["success"])

        # 3. import_geometry_file JSON
        tmp_json = "test_ops_tmp.json"
        try:
            with open(tmp_json, "w") as f:
                json.dump({"operations": [{"tool": "create_line", "params": {"start": [0, 0], "end": [5, 5]}}]}, f)
            executed = []
            srv.execute_batch = lambda ops: {"success": True, "total_ops": len(ops), "succeeded": len(ops)}
            imp_res = srv.import_geometry_file(tmp_json)
            self.assertTrue(imp_res["success"])
            self.assertEqual(imp_res["total_ops"], 1)
        finally:
            if os.path.exists(tmp_json):
                os.remove(tmp_json)


if __name__ == "__main__":
    unittest.main()
