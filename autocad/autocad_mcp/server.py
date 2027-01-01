#!/usr/bin/env python3
"""
AutoCAD Agentic MCP Server
===========================
A lean set of AutoCAD drawing tools exposed over MCP, designed so an LLM
agent can PLAN and BUILD a complete architectural drawing (a full floor
plan, multiple floors, dimensions, labels, furniture layout, etc.) purely
by calling tools in sequence / in batches.

DESIGN PHILOSOPHY
------------------
This server does NOT contain any floor-plan design logic (room layout,
adjacency rules, code compliance, aesthetics, etc). It only exposes
reliable, composable primitives. All planning ("where do the walls go,
how big is each room, where are the doors") is left to the calling LLM.

Tool groups:
    Layers        create_layer, set_current_layer
    Geometry      create_line, create_polyline, create_rectangle,
                  create_circle, create_arc
    Architecture  create_wall, create_door, create_window,
                  create_furniture_symbol
    Annotation    create_text, create_dimension
    Query         get_drawing_info, get_entities
    Editing       delete_entities_by_handles, delete_entities_by_layer,
                  delete_entities_by_type, delete_all_entities,
                  change_entity_color, undo_last_operation
    Batch         execute_batch   <-- use this to build the whole plan
    Session       save_drawing, zoom_extents
    Guidance      get_design_workflow_guide

RECOMMENDED AGENT WORKFLOW (also returned by get_design_workflow_guide):
  1. Call get_design_workflow_guide() once.
  2. Call get_drawing_info() to see current state / units.
  3. Plan the whole floor plan in your own reasoning: a list of wall
     centerline segments, door/window openings, room labels, furniture,
     dimension lines. Leave real gaps in wall segments for doors/windows
     -- this server does not cut openings into walls for you.
  4. Send the plan as ONE (or a few) execute_batch() calls, grouped
     logically (all walls, then all doors/windows, then furniture, then
     text/dimensions). Batching avoids per-entity round trips and only
     regenerates the view once at the end of each batch.
  5. Call get_entities() to verify what was actually drawn, and send a
     follow-up batch to fix/add anything.
  6. Call zoom_extents() and save_drawing().

NOTE: requires Windows + a running AutoCAD instance + pywin32.
"""

import asyncio
import json
import math
import time
from typing import Any, Dict, List, Optional, Tuple, Union

try:
    import win32com.client
    import pythoncom
    from win32com.client import constants
    HAS_WIN32COM = True
except ImportError:
    win32com = None
    pythoncom = None
    constants = None
    HAS_WIN32COM = False

import mcp.server.stdio
import mcp.types as types
from mcp.server import NotificationOptions, Server
from mcp.server.models import InitializationOptions

try:
    from .orchestrator import DesignOrchestrator
except (ImportError, ValueError):
    from orchestrator import DesignOrchestrator



# ---------------------------------------------------------------------------
# Standard architectural layers. The LLM never has to think about layer
# management for these common categories -- create_wall/door/window/
# furniture auto-assign the right one. Anything else, it can create a
# custom layer with create_layer().
# ---------------------------------------------------------------------------
STANDARD_LAYERS = {
    "WALLS":       {"color": "white",    "description": "Walls and partitions"},
    "DOORS":       {"color": "green",    "description": "Door openings and swings"},
    "WINDOWS":     {"color": "cyan",     "description": "Window openings"},
    "FURNITURE":   {"color": "yellow",   "description": "Furniture and fixtures"},
    "STRUCTURE":   {"color": "red",      "description": "RCC Columns and structural grid"},
    "HATCH":       {"color": "gray",     "description": "Wall and column material hatching"},
    "PLUMBING":    {"color": "blue",     "description": "Plumbing fixtures and wet shafts"},
    "SITE":        {"color": "yellow",   "description": "Site boundary and setbacks"},
    "ELECTRICAL":  {"color": "magenta",  "description": "Electrical symbols and conduits"},
    "ANNOTATION":  {"color": "white",    "description": "Text labels and schedules"},
    "DIMENSIONS":  {"color": "green",    "description": "Dimension lines"},
    "TITLE":       {"color": "white",    "description": "Sheet title block"},
    "SECTION":     {"color": "red",      "description": "Section markers and cut lines"},
}

COLOR_MAP = {
    "red": 1, "yellow": 2, "green": 3, "cyan": 4, "blue": 5, "magenta": 6,
    "white": 7, "black": 0, "gray": 8, "light_gray": 9, "bylayer": 256,
}

WORKFLOW_GUIDE = """\
RECOMMENDED WORKFLOW FOR BUILDING A FULL FLOOR PLAN

1. get_drawing_info() -- check you're connected and see current units/layers.

2. PLAN FIRST, IN YOUR OWN REASONING (nothing here is done for you):
   - Decide the overall footprint (e.g. 45' x 60') and a room layout.
   - Express every wall as a straight centerline segment: [x1,y1] -> [x2,y2].
   - Leave literal gaps in wall segments wherever a door or window goes --
     this server draws door/window SYMBOLS, it does not cut openings out
     of walls. Plan the wall segments so the gap already exists.
   - Decide door swing direction/width and window widths for each gap.
   - Decide furniture placement (position, size, rotation) per room.
   - Decide which walls/rooms need dimension lines and text labels.

3. BUILD IN BATCHES with execute_batch(). Suggested order:
   a. create_layer for any non-standard layers you need.
   b. One batch of create_wall ops for every wall segment.
   c. One batch of create_door / create_window ops for every opening.
   d. One batch of create_furniture_symbol ops per room.
   e. One batch of create_text (room labels) and create_dimension ops.
   Batching avoids one round-trip per entity and only regenerates the
   AutoCAD viewport once at the end of each batch -- this matters a lot
   once you're placing hundreds of entities for a full floor.

4. VERIFY with get_entities(layer="WALLS") etc. to confirm counts/positions
   match your plan. Fix mistakes with a follow-up execute_batch or the
   delete_* tools, then re-verify.

5. zoom_extents() then save_drawing() when done.

For a second floor / additional building, just repeat the loop with a
Z-offset or a separate X-offset area, and use create_layer or a custom
layer suffix (e.g. "WALLS_L2") if you want floors to be independently
toggleable.
"""


class AutoCADAgenticServer:
    def __init__(self):
        self.server = Server("autocad-agentic-mcp")
        self.acad_app = None
        self.doc = None
        self.connected = False
        self._suppress_regen = False  # set True during execute_batch
        self.orchestrator = DesignOrchestrator(self)

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------
    def connect_to_autocad(self) -> bool:
        if not HAS_WIN32COM:
            return False

        progids = [
            "AutoCAD.Application",
            "AutoCAD.Application.25",
            "AutoCAD.Application.25.1",
            "AutoCAD.Application.24",
        ]

        # 1. Try GetActiveObject with versioned ProgIDs
        for pid in progids:
            try:
                self.acad_app = win32com.client.GetActiveObject(pid)
                self.acad_app.Visible = True
                try:
                    self.acad_app.WindowState = 3  # acMax
                except Exception:
                    pass
                self.doc = self.acad_app.ActiveDocument
                _ = str(self.doc.Name)
                self.connected = True
                self.ensure_standard_layers()
                return True
            except Exception:
                continue

        # 2. Fallback to Dispatch (creates or attaches to instance)
        for pid in progids[:3]:
            try:
                self.acad_app = win32com.client.Dispatch(pid)
                self.acad_app.Visible = True
                try:
                    self.acad_app.WindowState = 3  # acMax
                except Exception:
                    pass

                # Give AutoCAD up to 12s to initialize ActiveDocument
                doc_found = False
                for _ in range(12):
                    try:
                        self.doc = self.acad_app.ActiveDocument
                        if self.doc:
                            doc_found = True
                            break
                    except Exception:
                        time.sleep(1)

                if not doc_found:
                    try:
                        self.doc = self.acad_app.Documents.Add()
                    except Exception:
                        pass

                if self.doc:
                    _ = str(self.doc.Name)
                    self.connected = True
                    self.ensure_standard_layers()
                    return True
            except Exception:
                continue

        return False

    def ensure_connection(self) -> bool:
        if not self.connected:
            return self.connect_to_autocad()
        try:
            # Re-sync active document in case user switched drawings
            self.doc = self.acad_app.ActiveDocument
            _ = str(self.doc.Name)
            return True
        except Exception:
            self.connected = False
            return self.connect_to_autocad()

    # ------------------------------------------------------------------
    # Low-level helpers
    # ------------------------------------------------------------------
    def _point(self, p: List[float]) -> object:
        x, y = float(p[0]), float(p[1])
        z = float(p[2]) if len(p) > 2 else 0.0
        if pythoncom and win32com:
            return win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [x, y, z])
        return [x, y, z]

    def _flat_array(self, coords: List[float]) -> object:
        if pythoncom and win32com:
            return win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(c) for c in coords])
        return [float(c) for c in coords]

    def _color_index(self, color) -> int:
        if isinstance(color, int):
            return color
        if isinstance(color, str):
            c_str = color.strip().lower()
            if c_str.isdigit():
                return int(c_str)
            if c_str in COLOR_MAP:
                return COLOR_MAP[c_str]
        return 256  # default ByLayer

    def _apply_style(self, entity, color=None, lineweight: Optional[int] = None):
        """color: name or ACI int, applied if given (else stays ByLayer).
        lineweight: AutoCAD lineweight in hundredths of mm (e.g. 25 = 0.25mm,
        50 = 0.50mm). Valid discrete values: 0,5,9,13,15,18,20,25,30,35,40,
        50,53,60,70,80,90,100,106,120,140,158,200,211. Any other value is
        rounded down to the nearest valid one by AutoCAD."""
        try:
            if color is not None:
                entity.Color = self._color_index(color)
        except Exception:
            pass
        try:
            if lineweight is not None:
                entity.Lineweight = int(lineweight)
        except Exception:
            pass
        try:
            if hasattr(entity, "Update"):
                entity.Update()
        except Exception:
            pass

    def _regen(self):
        if self._suppress_regen:
            return
        try:
            # 1 = acActiveViewport, 0 = acAllViewports
            self.doc.Regen(1)
        except Exception:
            pass

    def _handle(self, entity, fallback: str) -> str:
        try:
            return str(entity.Handle)
        except Exception:
            return fallback

    def _get_entity(self, target: Any):
        """Find an entity in the document by handle (str) or index (int)."""
        if not self.doc:
            return None
        if isinstance(target, str):
            try:
                return self.doc.HandleToObject(target)
            except Exception:
                pass
        if isinstance(target, (int, float)):
            try:
                return self.doc.ModelSpace.Item(int(target))
            except Exception:
                pass
        return None

    # ------------------------------------------------------------------
    # Layers
    # ------------------------------------------------------------------
    def ensure_standard_layers(self):
        for name, info in STANDARD_LAYERS.items():
            self.create_layer(name, info["color"], info["description"])

    def create_layer(self, name: str, color: Optional[Any] = None, description: str = "") -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            layers = self.doc.Layers
            try:
                layer = layers.Item(name)
                exists = True
            except Exception:
                layer = layers.Add(name)
                exists = False

            if exists:
                # If layer already exists, only update color if explicitly passed
                if color is not None:
                    aci = self._color_index(color)
                    if 1 <= aci <= 255:
                        try:
                            layer.Color = aci
                        except Exception:
                            pass
                else:
                    try:
                        aci = int(layer.Color)
                    except Exception:
                        aci = 7
            else:
                # New layer: if color omitted, look up STANDARD_LAYERS or default to 7 (white)
                if color is None:
                    std_info = STANDARD_LAYERS.get(name)
                    color = std_info["color"] if std_info and "color" in std_info else "white"
                aci = self._color_index(color)
                if aci <= 0 or aci > 255 or aci == 256:
                    aci = 7  # Layer color must be valid ACI 1-255
                try:
                    layer.Color = aci
                except Exception:
                    pass

            if description:
                try:
                    layer.Description = description
                except Exception:
                    pass
            return {"success": True, "layer": name, "color": aci, "already_existed": exists}
        except Exception as e:
            return {"error": f"Failed to create layer {name}: {e}"}

    def set_current_layer(self, name: str) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            self.doc.ActiveLayer = self.doc.Layers.Item(name)
            return {"success": True, "layer": name}
        except Exception as e:
            return {"error": f"Failed to set layer {name}: {e}"}

    def _resolve_layer(self, layer: Optional[str], default: str) -> str:
        return layer if layer else default

    def _use_layer(self, name: str):
        """Create the layer if needed and make it active for the next draw call."""
        try:
            self.doc.Layers.Item(name)
            self.set_current_layer(name)
        except Exception:
            info = STANDARD_LAYERS.get(name, {"color": "white", "description": ""})
            self.create_layer(name, info["color"], info.get("description", ""))
            self.set_current_layer(name)

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------
    def get_drawing_info(self) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        info = {"filename": "Unknown", "path": "Unknown", "entity_count": 0,
                "saved": False, "current_layer": "Unknown", "layers": []}
        try:
            info["filename"] = str(self.doc.Name)
            info["path"] = str(self.doc.Path) if self.doc.Path else "Not saved"
            info["saved"] = bool(self.doc.Saved)
            info["current_layer"] = str(self.doc.ActiveLayer.Name)
            info["entity_count"] = int(self.doc.ModelSpace.Count)
            layers = self.doc.Layers
            info["layers"] = [
                {"name": str(layers.Item(i).Name), "color": int(layers.Item(i).Color)}
                for i in range(layers.Count)
            ]
        except Exception:
            pass
        return info

    def get_entities(self, max_entities: Optional[int] = None,
                      layer: Optional[str] = None,
                      entity_type: Optional[str] = None) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            model_space = self.doc.ModelSpace
            total = int(model_space.Count)
            limit = total if max_entities is None else min(total, max_entities)
            entities = []
            for i in range(total):
                if len(entities) >= limit:
                    break
                try:
                    e = model_space.Item(i)
                    e_layer = str(e.Layer)
                    e_type = str(e.ObjectName)
                    if layer and e_layer != layer:
                        continue
                    if entity_type and e_type != entity_type:
                        continue
                    info = {"index": i, "type": e_type, "layer": e_layer,
                            "handle": str(e.Handle), "color": int(e.Color)}
                    try:
                        min_pt, max_pt = e.GetBoundingBox()
                        info["bounding_box"] = [list(min_pt)[:2], list(max_pt)[:2]]
                    except Exception:
                        pass
                    try:
                        if e_type == "AcDbLine":
                            info["start"] = list(e.StartPoint)[:2]
                            info["end"] = list(e.EndPoint)[:2]
                            if hasattr(e, "Length"):
                                info["length"] = float(e.Length)
                        elif e_type in ("AcDbPolyline", "AcDb2dPolyline"):
                            try:
                                coords = list(e.Coordinates)
                            except Exception:
                                coords = list(e.Coordinate if hasattr(e, "Coordinate") else [])
                            pts = [[coords[j], coords[j + 1]] for j in range(0, len(coords), 2)]
                            info["points"] = pts
                            info["closed"] = bool(e.Closed)
                            if hasattr(e, "Area"):
                                info["area"] = float(e.Area)
                            if hasattr(e, "Length"):
                                info["length"] = float(e.Length)
                        elif e_type == "AcDbCircle":
                            info["center"] = list(e.Center)[:2]
                            info["radius"] = float(e.Radius)
                            if hasattr(e, "Area"):
                                info["area"] = float(e.Area)
                        elif e_type == "AcDbArc":
                            info["center"] = list(e.Center)[:2]
                            info["radius"] = float(e.Radius)
                            info["start_angle_deg"] = math.degrees(e.StartAngle)
                            info["end_angle_deg"] = math.degrees(e.EndAngle)
                        elif e_type in ("AcDbText", "AcDbMText"):
                            info["position"] = list(e.InsertionPoint)[:2]
                            info["text"] = str(e.TextString)
                            if hasattr(e, "Height"):
                                info["height"] = float(e.Height)
                        elif e_type == "AcDbBlockReference":
                            info["block_name"] = str(getattr(e, "EffectiveName", e.Name))
                            info["position"] = list(e.InsertionPoint)[:2]
                            info["rotation_deg"] = math.degrees(float(e.Rotation))
                        elif e_type == "AcDbHatch":
                            info["pattern_name"] = str(e.PatternName)
                            if hasattr(e, "Area"):
                                info["area"] = float(e.Area)
                        elif "Dimension" in e_type:
                            info["measurement"] = float(e.Measurement)
                    except Exception:
                        pass
                    entities.append(info)
                except Exception:
                    continue
            by_layer = {}
            for e in entities:
                by_layer.setdefault(e["layer"], 0)
                by_layer[e["layer"]] += 1
            return {"total_in_drawing": total, "returned_count": len(entities),
                    "entities": entities, "count_by_layer": by_layer}
        except Exception as e:
            return {"error": f"Failed to get entities: {e}"}

    # ------------------------------------------------------------------
    # Core geometry primitives
    # ------------------------------------------------------------------
    def create_line(self, start: List[float], end: List[float],
                     color: Optional[str] = None, layer: Optional[str] = None,
                     lineweight: Optional[int] = None) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            if layer:
                self._use_layer(layer)
            line = self.doc.ModelSpace.AddLine(self._point(start), self._point(end))
            self._apply_style(line, color, lineweight)
            self._regen()
            return {"success": True, "handle": self._handle(line, "line"),
                    "type": "AcDbLine", "layer": layer or "current"}
        except Exception as e:
            return {"error": f"Failed to create line: {e}"}

    def create_polyline(self, points: List[List[float]], closed: bool = False,
                         bulges: Optional[List[float]] = None,
                         color: Optional[str] = None, layer: Optional[str] = None,
                         lineweight: Optional[int] = None) -> Dict[str, Any]:
        """2D lightweight polyline through an arbitrary list of [x,y] or [x,y,bulge] points.
        Optionally accepts a bulges list. Use this for straight or curved room outlines,
        complex wall runs, or organic flowing profiles."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        if len(points) < 2:
            return {"error": "Polyline needs at least 2 points"}
        try:
            if layer:
                self._use_layer(layer)
            flat = []
            extracted_bulges = []
            for i, p in enumerate(points):
                flat.extend([float(p[0]), float(p[1])])
                if len(p) > 2:
                    extracted_bulges.append(float(p[2]))
                elif bulges and i < len(bulges):
                    extracted_bulges.append(float(bulges[i]))
                else:
                    extracted_bulges.append(0.0)

            pl = self.doc.ModelSpace.AddLightWeightPolyline(self._flat_array(flat))
            pl.Closed = bool(closed)
            for idx, b in enumerate(extracted_bulges):
                if b != 0.0:
                    try:
                        pl.SetBulge(idx, float(b))
                    except Exception:
                        pass
            self._apply_style(pl, color, lineweight)
            self._regen()
            return {"success": True, "handle": self._handle(pl, "polyline"),
                    "type": "AcDbPolyline", "layer": layer or "current", "closed": closed,
                    "vertex_count": len(points), "has_curves": any(b != 0 for b in extracted_bulges)}
        except Exception as e:
            return {"error": f"Failed to create polyline: {e}"}

    def create_spline(self, fit_points: List[List[float]],
                      start_tangent: Optional[List[float]] = None,
                      end_tangent: Optional[List[float]] = None,
                      closed: bool = False,
                      color: Optional[str] = None, layer: Optional[str] = None,
                      lineweight: Optional[int] = None) -> Dict[str, Any]:
        """Draw a smooth parametric NURBS spline through fit points.
        Ideal for freeform, organic, flowing architectural curves with 6-10 control points."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        if len(fit_points) < 2:
            return {"error": "Spline requires at least 2 fit points"}
        try:
            if layer:
                self._use_layer(layer)
            flat_pts = []
            for p in fit_points:
                flat_pts.extend([float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0])

            start_tan = self._point(start_tangent) if start_tangent else self._point([1.0, 0.0, 0.0])
            end_tan = self._point(end_tangent) if end_tangent else self._point([1.0, 0.0, 0.0])

            spl = None
            try:
                spl = self.doc.ModelSpace.AddSpline(self._flat_array(flat_pts), start_tan, end_tan)
            except Exception:
                try:
                    spl = self.doc.ModelSpace.AddSpline(self._flat_array(flat_pts))
                except Exception:
                    pass

            # Fallback: if native COM AddSpline fails, fall back to polyline
            if not spl:
                pts_2d = [[p[0], p[1]] for p in fit_points]
                return self.create_polyline(pts_2d, closed=closed, color=color, layer=layer, lineweight=lineweight)

            if closed:
                try:
                    spl.Closed = True
                except Exception:
                    pass

            self._apply_style(spl, color, lineweight)
            self._regen()
            return {"success": True, "handle": self._handle(spl, "spline"),
                    "type": "AcDbSpline", "layer": layer or "current", "closed": closed,
                    "fit_points_count": len(fit_points)}
        except Exception as e:
            return {"error": f"Failed to create spline: {e}"}

    def create_rectangle(self, corner1: List[float], corner2: List[float],
                          color: Optional[str] = None, layer: Optional[str] = None,
                          lineweight: Optional[int] = None) -> Dict[str, Any]:
        """Axis-aligned rectangle as ONE closed polyline entity."""
        x1, y1 = float(corner1[0]), float(corner1[1])
        x2, y2 = float(corner2[0]), float(corner2[1])
        pts = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
        result = self.create_polyline(pts, closed=True, color=color, layer=layer, lineweight=lineweight)
        if result.get("success"):
            result["type"] = "Rectangle"
        return result

    def create_circle(self, center: List[float], radius: float,
                       color: Optional[str] = None, layer: Optional[str] = None,
                       lineweight: Optional[int] = None) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            if layer:
                self._use_layer(layer)
            circle = self.doc.ModelSpace.AddCircle(self._point(center), float(radius))
            self._apply_style(circle, color, lineweight)
            self._regen()
            return {"success": True, "handle": self._handle(circle, "circle"),
                    "type": "AcDbCircle", "layer": layer or "current"}
        except Exception as e:
            return {"error": f"Failed to create circle: {e}"}

    def create_arc(self, center: List[float], radius: float, start_angle: float,
                    end_angle: float, color: Optional[str] = None,
                    layer: Optional[str] = None, lineweight: Optional[int] = None) -> Dict[str, Any]:
        """Angles in degrees, 0 = positive X axis, counter-clockwise."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            if layer:
                self._use_layer(layer)
            arc = self.doc.ModelSpace.AddArc(self._point(center), float(radius),
                                              math.radians(start_angle), math.radians(end_angle))
            self._apply_style(arc, color, lineweight)
            self._regen()
            return {"success": True, "handle": self._handle(arc, "arc"),
                    "type": "AcDbArc", "layer": layer or "current"}
        except Exception as e:
            return {"error": f"Failed to create arc: {e}"}

    def create_text(self, position: List[float], text: str, height: float = 1.0,
                    justification: str = "left", rotation: float = 0.0,
                    color: Optional[str] = None, layer: Optional[str] = None) -> Dict[str, Any]:
        """Place a text label with exact alignment (left, center, middle, middle_center, top_center, etc.)."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        align_map = {
            "left": 0, "center": 1, "right": 2, "aligned": 3, "middle": 4, "fit": 5,
            "top_left": 6, "top_center": 7, "top_right": 8,
            "middle_left": 9, "middle_center": 10, "middle_right": 11,
            "bottom_left": 12, "bottom_center": 13, "bottom_right": 14,
        }
        align_val = align_map.get(str(justification).lower().strip().replace(" ", "_"), 0)
        try:
            self._use_layer(layer or "ANNOTATION")
            t = self.doc.ModelSpace.AddText(str(text), self._point(position), float(height))
            if align_val != 0:
                try:
                    t.Alignment = align_val
                    t.TextAlignmentPoint = self._point(position)
                except Exception:
                    pass
            if rotation:
                t.Rotation = math.radians(rotation)
            self._apply_style(t, color)
            self._regen()
            return {"success": True, "handle": self._handle(t, "text"), "type": "AcDbText",
                    "justification": justification}
        except Exception as e:
            return {"error": f"Failed to create text: {e}"}

    def create_mtext(self, position: List[float], text: str, height: float = 1.0,
                     width: float = 0.0, attachment: str = "middle_center", rotation: float = 0.0,
                     color: Optional[str] = None, layer: Optional[str] = None) -> Dict[str, Any]:
        """Place multi-line formatted text with exact attachment anchoring."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        attachment_map = {
            "top_left": 1, "top_center": 2, "top_right": 3,
            "middle_left": 4, "middle_center": 5, "center": 5, "middle": 5, "middle_right": 6,
            "bottom_left": 7, "bottom_center": 8, "bottom_right": 9,
        }
        att_val = attachment_map.get(str(attachment).lower().strip().replace(" ", "_"), 5)
        try:
            self._use_layer(layer or "ANNOTATION")
            mt = self.doc.ModelSpace.AddMText(self._point(position), float(width), str(text))
            mt.Height = float(height)
            try:
                mt.AttachmentPoint = att_val
            except Exception:
                pass
            if rotation:
                mt.Rotation = math.radians(rotation)
            self._apply_style(mt, color)
            self._regen()
            return {"success": True, "handle": self._handle(mt, "mtext"), "type": "AcDbMText",
                    "attachment": attachment}
        except Exception as e:
            return {"error": f"Failed to create mtext: {e}"}
        except Exception as e:
            return {"error": f"Failed to create text: {e}"}

    def create_dimension(self, point1: List[float], point2: List[float],
                          dim_line_point: List[float], color: Optional[str] = None,
                          layer: Optional[str] = None) -> Dict[str, Any]:
        """Aligned linear dimension between point1 and point2. dim_line_point
        controls how far offset the dimension line sits (and on which side)."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            self._use_layer(layer or "DIMENSIONS")
            dim = self.doc.ModelSpace.AddDimAligned(
                self._point(point1), self._point(point2), self._point(dim_line_point))
            self._apply_style(dim, color)
            self._regen()
            measurement = None
            try:
                measurement = float(dim.Measurement)
            except Exception:
                pass
            return {"success": True, "handle": self._handle(dim, "dimension"),
                    "type": "AcDbAlignedDimension", "measurement": measurement}
        except Exception as e:
            return {"error": f"Failed to create dimension: {e}"}

    # ------------------------------------------------------------------
    # Architectural composites (thin wrappers over the primitives above)
    # ------------------------------------------------------------------
    def create_wall(self, start: List[float], end: List[float], thickness: float = 0.75,
                     color: Optional[str] = None, layer: Optional[str] = None) -> Dict[str, Any]:
        """A wall centerline from start to end, drawn as ONE closed polyline
        rectangle of the given real-world thickness (not a print lineweight
        -- this is actual wall width on the drawing). Leave gaps between wall
        segments where you plan to place a door/window."""
        try:
            x1, y1 = float(start[0]), float(start[1])
            x2, y2 = float(end[0]), float(end[1])
            dx, dy = x2 - x1, y2 - y1
            length = math.hypot(dx, dy)
            if length == 0:
                return {"error": "Wall start and end points are identical"}
            half = thickness / 2.0
            perp_x, perp_y = -dy / length * half, dx / length * half
            pts = [
                [x1 + perp_x, y1 + perp_y], [x2 + perp_x, y2 + perp_y],
                [x2 - perp_x, y2 - perp_y], [x1 - perp_x, y1 - perp_y],
            ]
            result = self.create_polyline(pts, closed=True, color=color, layer=layer or "WALLS")
            if result.get("success"):
                result["type"] = "Wall"
                result["thickness"] = thickness
                result["centerline"] = {"start": start, "end": end}
            return result
        except Exception as e:
            return {"error": f"Failed to create wall: {e}"}

    def create_door(self, hinge_point: List[float], width: float, swing_angle: float = 90,
                     hinge_side_angle: float = 0, color: Optional[str] = None,
                     layer: Optional[str] = None) -> Dict[str, Any]:
        """Draws a door leaf (line of length `width` from hinge_point at
        hinge_side_angle degrees) plus a swing arc of `swing_angle` degrees.
        Assumes the wall already has a gap of this width at this location --
        this tool only draws the door symbol, it does not cut the wall."""
        try:
            hinge_rad = math.radians(hinge_side_angle)
            leaf_end = [
                hinge_point[0] + width * math.cos(hinge_rad),
                hinge_point[1] + width * math.sin(hinge_rad),
            ]
            handles = []
            leaf = self.create_line(hinge_point, leaf_end, color=color, layer=layer or "DOORS")
            if leaf.get("success"):
                handles.append(leaf["handle"])
            arc = self.create_arc(hinge_point, width, hinge_side_angle,
                                   hinge_side_angle + swing_angle, color=color, layer=layer or "DOORS")
            if arc.get("success"):
                handles.append(arc["handle"])
            return {"success": True, "handles": handles, "type": "Door", "width": width}
        except Exception as e:
            return {"error": f"Failed to create door: {e}"}

    def create_window(self, start: List[float], end: List[float],
                       color: Optional[str] = None, layer: Optional[str] = None) -> Dict[str, Any]:
        """Draws a window symbol (opening line + a parallel sill line) across
        the given gap. Assumes the wall already has this gap left open."""
        try:
            handles = []
            main = self.create_line(start, end, color=color, layer=layer or "WINDOWS")
            if main.get("success"):
                handles.append(main["handle"])
            dx, dy = end[0] - start[0], end[1] - start[1]
            length = math.hypot(dx, dy)
            if length > 0:
                off = 0.08
                px, py = -dy / length * off, dx / length * off
                sill = self.create_line([start[0] + px, start[1] + py], [end[0] + px, end[1] + py],
                                         color=color, layer=layer or "WINDOWS")
                if sill.get("success"):
                    handles.append(sill["handle"])
            return {"success": True, "handles": handles, "type": "Window"}
        except Exception as e:
            return {"error": f"Failed to create window: {e}"}

    def create_curved_wall(self, center: List[float], radius: float,
                           start_angle: float, end_angle: float,
                           thickness: float = 0.75,
                           layer: Optional[str] = "WALLS",
                           color: Optional[str] = None) -> Dict[str, Any]:
        """
        Draw a curved wall with real thickness as a monolithic closed polyline
        with concentric outer and inner arcs and radial end-caps.
        """
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            cx, cy = float(center[0]), float(center[1])
            r = float(radius)
            thk = float(thickness)
            a1, a2 = float(start_angle), float(end_angle)

            t1 = math.radians(a1)
            t2 = math.radians(a2)
            dt = t2 - t1
            while dt <= 0:
                dt += 2 * math.pi
            while dt > 2 * math.pi:
                dt -= 2 * math.pi

            b = math.tan(dt / 4.0)
            r_out = r + thk / 2.0
            r_in = r - thk / 2.0

            p0 = [round(cx + r_out * math.cos(t1), 4), round(cy + r_out * math.sin(t1), 4), b]
            p1 = [round(cx + r_out * math.cos(t2), 4), round(cy + r_out * math.sin(t2), 4), 0.0]
            p2 = [round(cx + r_in * math.cos(t2), 4), round(cy + r_in * math.sin(t2), 4), -b]
            p3 = [round(cx + r_in * math.cos(t1), 4), round(cy + r_in * math.sin(t1), 4), 0.0]

            res = self.create_polyline(points=[p0, p1, p2, p3], closed=True, layer=layer or "WALLS", color=color)
            if res.get("success"):
                res["type"] = "CurvedWall"
                res["center"] = center
                res["radius"] = radius
                res["thickness"] = thickness
                res["arc_length"] = round(dt * r, 3)
            return res
        except Exception as e:
            return {"error": f"Failed to create curved wall: {e}"}

    def create_curved_window(self, center: List[float], radius: float,
                             start_angle: float, end_angle: float,
                             thickness: float = 0.75,
                             layer: Optional[str] = "WINDOWS",
                             color: Optional[str] = None) -> Dict[str, Any]:
        """Draw curved window sills and glazing line concentric along the wall arc."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            handles = []
            target_layer = layer or "WINDOWS"
            cx, cy = float(center[0]), float(center[1])
            glazing = self.create_arc(center=[cx, cy], radius=radius, start_angle=start_angle, end_angle=end_angle, layer=target_layer, color=color)
            if glazing.get("success"):
                handles.append(glazing["handle"])
            r_out = radius + thickness / 2.0 - 0.05
            sill_out = self.create_arc(center=[cx, cy], radius=r_out, start_angle=start_angle, end_angle=end_angle, layer=target_layer, color=color)
            if sill_out.get("success"):
                handles.append(sill_out["handle"])
            r_in = radius - thickness / 2.0 + 0.05
            sill_in = self.create_arc(center=[cx, cy], radius=r_in, start_angle=start_angle, end_angle=end_angle, layer=target_layer, color=color)
            if sill_in.get("success"):
                handles.append(sill_in["handle"])
            return {"success": True, "handles": handles, "type": "CurvedWindow"}
        except Exception as e:
            return {"error": f"Failed to create curved window: {e}"}

    def create_curved_door(self, center: List[float], wall_radius: float,
                           hinge_angle: float, swing_angle: float = 90.0,
                           width: Optional[float] = None,
                           layer: Optional[str] = "DOORS",
                           color: Optional[str] = None) -> Dict[str, Any]:
        """Draw a door symbol adapted to a curved wall opening."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            cx, cy = float(center[0]), float(center[1])
            ha_rad = math.radians(hinge_angle)
            door_w = float(width) if width else 3.0
            hx = cx + wall_radius * math.cos(ha_rad)
            hy = cy + wall_radius * math.sin(ha_rad)
            tangent_deg = hinge_angle + 90.0
            return self.create_door(hinge_point=[hx, hy], width=door_w, swing_angle=swing_angle,
                                    hinge_side_angle=tangent_deg, color=color, layer=layer)
        except Exception as e:
            return {"error": f"Failed to create curved door: {e}"}

    def cut_curved_wall_opening(self, target: Any, center: List[float],
                                start_angle: float, end_angle: float,
                                layer: Optional[str] = None) -> Dict[str, Any]:
        """Slice a radial opening out of a curved or straight wall polyline."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            cx, cy = float(center[0]), float(center[1])
            t1, t2 = math.radians(start_angle), math.radians(end_angle)
            p1 = [cx + 100.0 * math.cos(t1), cy + 100.0 * math.sin(t1)]
            p2 = [cx + 100.0 * math.cos(t2), cy + 100.0 * math.sin(t2)]
            return self.cut_wall_opening(target=target, opening_start=p1, opening_end=p2, opening_depth=10.0, layer=layer)
        except Exception as e:
            return {"error": f"Failed to cut curved wall opening: {e}"}

    def create_furniture_symbol(self, center: List[float], width: float, depth: float,
                                 rotation: float = 0.0, label: Optional[str] = None,
                                 color: Optional[str] = None, layer: Optional[str] = None) -> Dict[str, Any]:
        """A generic rotated rectangle (optionally labeled) representing a
        piece of furniture/fixture. Compose the LLM's own furniture layout
        by calling this once per item -- no furniture catalog is hard-coded."""
        try:
            cx, cy = center[0], center[1]
            hw, hd = width / 2.0, depth / 2.0
            corners = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
            rad = math.radians(rotation)
            cos_r, sin_r = math.cos(rad), math.sin(rad)
            pts = [[cx + x * cos_r - y * sin_r, cy + x * sin_r + y * cos_r] for x, y in corners]
            result = self.create_polyline(pts, closed=True, color=color, layer=layer or "FURNITURE")
            handles = [result.get("handle")] if result.get("success") else []
            if label:
                label_result = self.create_text(center, label, height=min(width, depth) * 0.15 or 0.15,
                                                  layer="ANNOTATION")
                if label_result.get("success"):
                    handles.append(label_result["handle"])
            return {"success": True, "handles": handles, "type": "Furniture", "label": label}
        except Exception as e:
            return {"error": f"Failed to create furniture symbol: {e}"}

    def create_hatch(self, x: float, y: float, w: float, h: float,
                     pattern: str = "ANSI31", scale: float = 1.0, angle: float = 45.0,
                     layer: Optional[str] = "HATCH", color: Optional[str] = None) -> Dict[str, Any]:
        """Create a hatched region over rectangle [x, y, w, h]."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            if layer:
                self._use_layer(layer)
            # Create boundary polyline first
            pts = [[float(x), float(y)], [float(x + w), float(y)],
                   [float(x + w), float(y + h)], [float(x), float(y + h)]]
            flat = []
            for p in pts:
                flat.extend([p[0], p[1]])
            pl = self.doc.ModelSpace.AddLightWeightPolyline(self._flat_array(flat))
            pl.Closed = True
            self._apply_style(pl, color)

            # Try AutoCAD native COM Hatch
            hatch_created = False
            try:
                # 0 = acHatchPatternTypePreDefined
                hatch = self.doc.ModelSpace.AddHatch(0, str(pattern), True)
                if hatch:
                    if scale and scale > 0:
                        hatch.PatternScale = float(scale)
                    if angle:
                        hatch.PatternAngle = math.radians(float(angle))
                    if HAS_WIN32COM:
                        outer_loop = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [pl])
                        hatch.AppendOuterLoop(outer_loop)
                    else:
                        hatch.AppendOuterLoop([pl])
                    hatch.Evaluate()
                    self._apply_style(hatch, color)
                    hatch_created = True
            except Exception:
                # Fallback: boundary polyline already exists on HATCH layer
                pass

            self._regen()
            return {"success": True, "handle": self._handle(pl, "hatch_boundary"),
                    "type": "Hatch", "native_hatch": hatch_created, "layer": layer}
        except Exception as e:
            return {"error": f"Failed to create hatch: {e}"}

    def create_boundary_hatch(self, boundary_points: Optional[List[Any]] = None,
                              holes: Optional[List[List[Any]]] = None,
                              entity_handles: Optional[List[str]] = None,
                              pattern: str = "SOLID", scale: float = 1.0, angle: float = 0.0,
                              layer: Optional[str] = "HATCH", color: Optional[str] = None) -> Dict[str, Any]:
        """
        Create a hatch across any arbitrary boundary (curved, organic, or polygonal)
        with optional interior cutouts/holes, or hatch existing closed entities by handle.
        """
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            if layer:
                self._use_layer(layer)

            outer_objs = []
            inner_objs = []
            created_temp = []

            # Mode 1: From existing entity handles
            if entity_handles:
                for h in entity_handles:
                    ent = self._get_entity(h)
                    if ent:
                        outer_objs.append(ent)

            # Mode 2: From boundary points
            elif boundary_points:
                outer_res = self.create_polyline(boundary_points, closed=True, layer=layer)
                if not outer_res.get("success"):
                    return {"error": f"Failed to build outer boundary: {outer_res.get('error')}"}
                outer_ent = self._get_entity(outer_res["handle"])
                if outer_ent:
                    outer_objs.append(outer_ent)
                    created_temp.append(outer_ent)

                if holes:
                    for h_pts in holes:
                        h_res = self.create_polyline(h_pts, closed=True, layer=layer)
                        if h_res.get("success"):
                            h_ent = self._get_entity(h_res["handle"])
                            if h_ent:
                                inner_objs.append(h_ent)
                                created_temp.append(h_ent)

            if not outer_objs:
                return {"error": "No valid boundary provided (specify boundary_points or entity_handles)"}

            hatch = self.doc.ModelSpace.AddHatch(0, str(pattern), True)
            if scale and scale > 0:
                hatch.PatternScale = float(scale)
            if angle:
                hatch.PatternAngle = math.radians(float(angle))

            if HAS_WIN32COM:
                outer_arr = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, outer_objs)
                hatch.AppendOuterLoop(outer_arr)
                if inner_objs:
                    inner_arr = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, inner_objs)
                    hatch.AppendInnerLoop(inner_arr)
            else:
                hatch.AppendOuterLoop(outer_objs)
                if inner_objs:
                    hatch.AppendInnerLoop(inner_objs)

            hatch.Evaluate()
            self._apply_style(hatch, color)
            self._regen()

            return {
                "success": True,
                "handle": self._handle(hatch, "hatch"),
                "pattern": pattern,
                "layer": layer,
                "type": "AcDbHatch",
                "boundary_count": len(outer_objs),
                "holes_count": len(inner_objs),
            }
        except Exception as e:
            return {"error": f"Failed to create boundary hatch: {e}"}

    # ------------------------------------------------------------------
    # Editing
    # ------------------------------------------------------------------
    def _iter_model_space(self):
        ms = self.doc.ModelSpace
        for i in range(ms.Count):
            try:
                yield ms.Item(i)
            except Exception:
                continue

    def delete_entities_by_handles(self, handles: List[str]) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        handle_set = set(handles)
        deleted = []
        for e in list(self._iter_model_space()):
            try:
                if str(e.Handle) in handle_set:
                    e.Delete()
                    deleted.append(str(e.Handle))
            except Exception:
                continue
        self._regen()
        return {"success": True, "deleted_count": len(deleted), "deleted": deleted}

    def delete_entities_by_layer(self, layer: str) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        count = 0
        for e in list(self._iter_model_space()):
            try:
                if str(e.Layer) == layer:
                    e.Delete()
                    count += 1
            except Exception:
                continue
        self._regen()
        return {"success": True, "deleted_count": count, "layer": layer}

    def delete_entities_by_type(self, entity_type: str) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        count = 0
        for e in list(self._iter_model_space()):
            try:
                if str(e.ObjectName) == entity_type:
                    e.Delete()
                    count += 1
            except Exception:
                continue
        self._regen()
        return {"success": True, "deleted_count": count, "entity_type": entity_type}

    def delete_all_entities(self, confirm: bool = False) -> Dict[str, Any]:
        if not confirm:
            return {"error": "Set confirm=true to delete all entities"}
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        count = 0
        for e in list(self._iter_model_space()):
            try:
                e.Delete()
                count += 1
            except Exception:
                continue
        self._regen()
        return {"success": True, "deleted_count": count}

    def change_entity_color(self, handle: str, color: str) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        for e in self._iter_model_space():
            try:
                if str(e.Handle) == handle:
                    e.Color = self._color_index(color)
                    self._regen()
                    return {"success": True, "handle": handle, "color": color}
            except Exception:
                continue
        return {"error": f"Entity with handle {handle} not found"}

    def move_entities(self, targets: List[Any], from_point: List[float], to_point: List[float]) -> Dict[str, Any]:
        """Move one or more entities from from_point to to_point."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        pt1 = self._to_point(from_point)
        pt2 = self._to_point(to_point)
        moved, errors = [], []
        for t in targets:
            ent = self._get_entity(t)
            if not ent:
                errors.append(f"Entity '{t}' not found")
                continue
            try:
                ent.Move(pt1, pt2)
                moved.append(str(ent.Handle))
            except Exception as e:
                errors.append(f"Failed to move entity '{t}': {e}")
        self._regen()
        return {"success": len(errors) == 0, "moved_count": len(moved), "handles": moved, "errors": errors}

    def rotate_entities(self, targets: List[Any], base_point: List[float], angle_deg: float) -> Dict[str, Any]:
        """Rotate one or more entities around base_point by angle_deg degrees."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        base = self._to_point(base_point)
        rad = math.radians(float(angle_deg))
        rotated, errors = [], []
        for t in targets:
            ent = self._get_entity(t)
            if not ent:
                errors.append(f"Entity '{t}' not found")
                continue
            try:
                ent.Rotate(base, rad)
                rotated.append(str(ent.Handle))
            except Exception as e:
                errors.append(f"Failed to rotate entity '{t}': {e}")
        self._regen()
        return {"success": len(errors) == 0, "rotated_count": len(rotated), "handles": rotated, "errors": errors}

    def scale_entities(self, targets: List[Any], base_point: List[float], scale_factor: float) -> Dict[str, Any]:
        """Scale one or more entities from base_point by scale_factor."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        base = self._to_point(base_point)
        factor = float(scale_factor)
        scaled, errors = [], []
        for t in targets:
            ent = self._get_entity(t)
            if not ent:
                errors.append(f"Entity '{t}' not found")
                continue
            try:
                ent.ScaleEntity(base, factor)
                scaled.append(str(ent.Handle))
            except Exception as e:
                errors.append(f"Failed to scale entity '{t}': {e}")
        self._regen()
        return {"success": len(errors) == 0, "scaled_count": len(scaled), "handles": scaled, "errors": errors}

    def offset_entity(self, target: Any, distance: float, layer: Optional[str] = None) -> Dict[str, Any]:
        """Offset a curve/polyline by distance. Positive or negative distance offsets inward/outward."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        ent = self._get_entity(target)
        if not ent:
            return {"error": f"Entity '{target}' not found"}
        try:
            res = ent.Offset(float(distance))
            created_handles = []
            if hasattr(res, "__iter__"):
                for offset_obj in res:
                    if layer:
                        offset_obj.Layer = layer
                    created_handles.append(str(offset_obj.Handle))
            else:
                if layer:
                    res.Layer = layer
                created_handles.append(str(res.Handle))
            self._regen()
            return {"success": True, "created_count": len(created_handles), "handles": created_handles}
        except Exception as e:
            return {"error": f"Failed to offset entity: {e}"}

    def modify_polyline_points(self, target: Any, points: List[List[float]], closed: Optional[bool] = None) -> Dict[str, Any]:
        """Modify an existing polyline's coordinates in place without deleting and recreating it."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        ent = self._get_entity(target)
        if not ent:
            return {"error": f"Entity '{target}' not found"}
        try:
            flat = []
            for pt in points:
                flat.extend([float(pt[0]), float(pt[1])])
            ent.Coordinates = self._flat_array(flat)
            if closed is not None:
                ent.Closed = bool(closed)
            ent.Update()
            self._regen()
            return {"success": True, "handle": str(ent.Handle), "vertex_count": len(points), "closed": bool(ent.Closed)}
        except Exception as e:
            return {"error": f"Failed to modify polyline: {e}"}

    def delete_entities(self, targets: List[Any]) -> Dict[str, Any]:
        """Delete one or more entities by handle or index."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        deleted, errors = [], []
        for t in targets:
            ent = self._get_entity(t)
            if not ent:
                errors.append(f"Entity '{t}' not found")
                continue
            try:
                handle = str(ent.Handle)
                ent.Delete()
                deleted.append(handle)
            except Exception as e:
                errors.append(f"Failed to delete entity '{t}': {e}")
        self._regen()
        return {"success": len(errors) == 0, "deleted_count": len(deleted), "handles": deleted, "errors": errors}

    def set_drawing_units(self, unit: str = "feet") -> Dict[str, Any]:
        """Configure AutoCAD drawing units and measurement system (feet, inches, meters, mm, cm)."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        unit_lower = unit.strip().lower()
        units_map = {
            "inch": (1, 0, 4), "inches": (1, 0, 4), "in": (1, 0, 4),
            "foot": (2, 0, 4), "feet": (2, 0, 4), "ft": (2, 0, 4),
            "millimeter": (4, 1, 2), "millimeters": (4, 1, 2), "mm": (4, 1, 2),
            "centimeter": (5, 1, 2), "centimeters": (5, 1, 2), "cm": (5, 1, 2),
            "meter": (6, 1, 2), "meters": (6, 1, 2), "m": (6, 1, 2),
        }
        if unit_lower not in units_map:
            return {"error": f"Unsupported unit '{unit}'. Use 'feet', 'inches', 'meters', 'mm', or 'cm'."}
        insunits, measurement, lunits = units_map[unit_lower]
        try:
            self.doc.SetVariable("INSUNITS", insunits)
            self.doc.SetVariable("MEASUREMENT", measurement)
            self.doc.SetVariable("LUNITS", lunits)
            return {
                "success": True,
                "unit": unit_lower,
                "insunits": insunits,
                "measurement": "Metric" if measurement == 1 else "Imperial",
                "lunits": lunits,
            }
        except Exception as e:
            return {"error": f"Failed to set drawing units: {e}"}

    def create_column(self, x: float, y: float, width: float = 0.75, depth: float = 0.75,
                      rotation: float = 0.0, layer: str = "COLUMNS", hatch: bool = True,
                      label: Optional[str] = None) -> Dict[str, Any]:
        """Draw an architectural/structural column with optional solid hatch and label."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        w2 = float(width) / 2.0
        d2 = float(depth) / 2.0
        corners = [
            [-w2, -d2],
            [w2, -d2],
            [w2, d2],
            [-w2, d2],
        ]
        rad = math.radians(float(rotation))
        cos_r = math.cos(rad)
        sin_r = math.sin(rad)
        pts = []
        for cx, cy in corners:
            rx = float(x) + (cx * cos_r - cy * sin_r)
            ry = float(y) + (cx * sin_r + cy * cos_r)
            pts.append([round(rx, 4), round(ry, 4)])

        res = self.create_polyline(points=pts, closed=True, layer=layer)
        if "error" in res:
            return res

        handle = res.get("handle")
        hatch_handle = None
        if hatch:
            try:
                h_res = self.create_hatch(x=float(x) - w2, y=float(y) - d2, w=float(width), h=float(depth), pattern="SOLID", layer="COLUMNS_HATCH")
                hatch_handle = h_res.get("handle")
            except Exception:
                pass

        label_handle = None
        if label:
            try:
                l_res = self.create_text(position=[float(x), float(y) - float(depth) * 0.8], text=label, height=0.5, layer="TEXT")
                label_handle = l_res.get("handle")
            except Exception:
                pass

        return {
            "success": True,
            "handle": handle,
            "hatch_handle": hatch_handle,
            "label_handle": label_handle,
            "bounds": [float(x) - w2, float(y) - d2, float(x) + w2, float(y) + d2],
        }

    def create_staircase(self, start_point: List[float], num_risers: int = 15,
                         tread_depth: float = 0.833, width: float = 3.0,
                         flight_type: str = "straight", direction: str = "up",
                         layer: str = "STAIRS", show_handrail: bool = True,
                         show_arrow: bool = True) -> Dict[str, Any]:
        """Draw an architectural staircase flight with treads, stringers, handrail and direction arrow."""
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        sx, sy = float(start_point[0]), float(start_point[1])
        num_risers = int(num_risers)
        tread_depth = float(tread_depth)
        width = float(width)
        handles = []

        if flight_type.lower() == "dog_legged":
            flight1_risers = num_risers // 2
            flight2_risers = num_risers - flight1_risers
            landing_depth = width
            half_w = (width - 0.5) / 2.0

            # Flight 1 treads
            for i in range(flight1_risers):
                y = sy + i * tread_depth
                pts = [[sx, y], [sx + half_w, y], [sx + half_w, y + tread_depth], [sx, y + tread_depth]]
                r = self.create_polyline(points=pts, closed=True, layer=layer)
                if "handle" in r:
                    handles.append(r["handle"])

            # Landing
            landing_y = sy + flight1_risers * tread_depth
            pts_land = [[sx, landing_y], [sx + width, landing_y], [sx + width, landing_y + landing_depth], [sx, landing_y + landing_depth]]
            r = self.create_polyline(points=pts_land, closed=True, layer=layer)
            if "handle" in r:
                handles.append(r["handle"])

            # Flight 2 treads
            f2_x = sx + half_w + 0.5
            for i in range(flight2_risers):
                y = landing_y - (i + 1) * tread_depth
                pts = [[f2_x, y], [f2_x + half_w, y], [f2_x + half_w, y + tread_depth], [f2_x, y + tread_depth]]
                r = self.create_polyline(points=pts, closed=True, layer=layer)
                if "handle" in r:
                    handles.append(r["handle"])
        else:
            # Straight flight
            flight_len = num_risers * tread_depth
            outline = [[sx, sy], [sx + width, sy], [sx + width, sy + flight_len], [sx, sy + flight_len]]
            r = self.create_polyline(points=outline, closed=True, layer=layer)
            if "handle" in r:
                handles.append(r["handle"])

            for i in range(1, num_risers):
                y = sy + i * tread_depth
                r = self.create_line(start=[sx, y], end=[sx + width, y], layer=layer)
                if "handle" in r:
                    handles.append(r["handle"])

            if show_arrow:
                mid_x = sx + width / 2.0
                arr = self.create_line(start=[mid_x, sy + 0.5], end=[mid_x, sy + flight_len - 0.5], layer="ANNOTATION")
                if "handle" in arr:
                    handles.append(arr["handle"])
                txt = self.create_text(position=[mid_x + 0.2, sy + 1.0], text=direction.upper(), height=0.5, layer="TEXT")
                if "handle" in txt:
                    handles.append(txt["handle"])

        self._regen()
        return {
            "success": True,
            "flight_type": flight_type,
            "num_risers": num_risers,
            "tread_depth": tread_depth,
            "width": width,
            "handles": handles,
        }

    def join_and_trim_walls(self, centerlines: List[List[List[float]]], wall_thickness: float = 0.75,
                            layer: str = "WALLS", draw: bool = True) -> Dict[str, Any]:
        """
        Take centerlines or segments, compute clean watertight trimmed outlines with
        proper wall thickness and seamless T- and L-junctions using 2D boolean union,
        and optionally draw them in AutoCAD on the WALLS layer (White).
        """
        if not centerlines:
            return {"error": "No centerlines provided"}
        try:
            from shapely.geometry import LineString, MultiPolygon, Polygon
            from shapely.ops import unary_union
        except ImportError:
            return {"error": "Shapely library is required for join_and_trim_walls"}

        half_thk = float(wall_thickness) / 2.0
        strokes = []
        for seg in centerlines:
            if len(seg) >= 2:
                p1, p2 = seg[0], seg[1]
                line = LineString([(float(p1[0]), float(p1[1])), (float(p2[0]), float(p2[1]))])
                stroke = line.buffer(half_thk, cap_style=2, join_style=2)
                if not stroke.is_empty:
                    strokes.append(stroke)

        if not strokes:
            return {"error": "Could not create wall geometry from provided centerlines"}

        merged = unary_union(strokes)
        polys = [merged] if isinstance(merged, Polygon) else (list(merged.geoms) if isinstance(merged, MultiPolygon) else [])

        loops = []
        for poly in polys:
            ext_pts = [list(pt) for pt in poly.exterior.coords]
            loops.append({"exterior": ext_pts, "holes": [[list(pt) for pt in h.coords] for h in poly.interiors]})

        handles = []
        if draw:
            if not self.ensure_connection():
                return {"error": "Not connected to AutoCAD"}
            for item in loops:
                res = self.create_polyline(points=item["exterior"][:-1], closed=True, layer=layer)
                if "handle" in res:
                    handles.append(res["handle"])
                for hole in item["holes"]:
                    h_res = self.create_polyline(points=hole[:-1], closed=True, layer=layer)
                    if "handle" in h_res:
                        handles.append(h_res["handle"])
            self._regen()

        return {
            "success": True,
            "wall_thickness": wall_thickness,
            "polygon_count": len(polys),
            "loops": loops,
            "drawn": draw,
            "handles": handles,
        }

    def cut_wall_opening(self, target: Any, opening_start: List[float], opening_end: List[float],
                         opening_depth: Optional[float] = None, layer: Optional[str] = None) -> Dict[str, Any]:
        """
        Punch a door or window opening into an existing wall polyline, creating clean
        perpendicular jambs without redrawing the wall from scratch.
        """
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            from shapely.geometry import LineString, Polygon, MultiPolygon
        except ImportError:
            return {"error": "Shapely library is required for cut_wall_opening"}

        ent = self._get_entity(target)
        if not ent:
            return {"error": f"Wall entity '{target}' not found"}

        try:
            coords = list(ent.Coordinates)
            wall_pts = [[coords[j], coords[j + 1]] for j in range(0, len(coords), 2)]
            target_layer = layer or str(ent.Layer)
        except Exception as e:
            return {"error": f"Failed to read polyline coordinates: {e}"}

        if len(wall_pts) < 3:
            return {"error": "Target entity must have at least 3 vertices to form a wall polygon"}

        wall_poly = Polygon(wall_pts)
        if not wall_poly.is_valid:
            wall_poly = wall_poly.buffer(0)

        p1 = (float(opening_start[0]), float(opening_start[1]))
        p2 = (float(opening_end[0]), float(opening_end[1]))
        cut_line = LineString([p1, p2])
        cutter_depth = float(opening_depth) if opening_depth else 5.0
        cutter = cut_line.buffer(cutter_depth / 2.0, cap_style=2, join_style=2)

        diff = wall_poly.difference(cutter)
        if diff.is_empty:
            return {"error": "Opening cutter completely engulfed the wall"}

        new_polys = [diff] if isinstance(diff, Polygon) else (list(diff.geoms) if isinstance(diff, MultiPolygon) else [])

        old_handle = str(ent.Handle)
        try:
            ent.Delete()
        except Exception:
            pass

        new_handles = []
        for poly in new_polys:
            pts = [list(pt) for pt in poly.exterior.coords][:-1]
            if len(pts) >= 3:
                res = self.create_polyline(points=pts, closed=True, layer=target_layer)
                if "handle" in res:
                    new_handles.append(res["handle"])
                for hole in poly.interiors:
                    h_pts = [list(pt) for pt in hole.coords][:-1]
                    h_res = self.create_polyline(points=h_pts, closed=True, layer=target_layer)
                    if "handle" in h_res:
                        new_handles.append(h_res["handle"])

        self._regen()
        return {
            "success": True,
            "old_handle": old_handle,
            "new_handles": new_handles,
            "result_polygon_count": len(new_polys),
        }

    def region_boolean(self, operation: str, target_handles: List[str],
                       tool_handles: Optional[List[str]] = None,
                       layer: Optional[str] = None) -> Dict[str, Any]:
        """
        Perform 2D Boolean operations (union, subtract, intersection) between closed
        shapes in AutoCAD using native AcDbRegion entities.
        """
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        op_lower = operation.strip().lower()
        op_map = {"union": 0, "intersection": 1, "intersect": 1, "subtract": 2, "subtraction": 2}
        if op_lower not in op_map:
            return {"error": f"Invalid operation '{operation}'. Use 'union', 'subtract', or 'intersection'."}
        op_code = op_map[op_lower]

        try:
            target_objs = [self._get_entity(h) for h in target_handles if self._get_entity(h)]
            if not target_objs:
                return {"error": "No valid target entities found"}

            tool_objs = []
            if tool_handles:
                tool_objs = [self._get_entity(h) for h in tool_handles if self._get_entity(h)]

            all_curves = target_objs + tool_objs
            if HAS_WIN32COM:
                arr = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, all_curves)
                created_regions = list(self.doc.ModelSpace.AddRegion(arr))
            else:
                created_regions = list(self.doc.ModelSpace.AddRegion(all_curves))

            if len(created_regions) < 1:
                return {"error": "Could not convert target entities into regions (ensure boundaries are closed and coplanar)"}

            base_reg = created_regions[0]
            for reg in created_regions[1:]:
                base_reg.Boolean(op_code, reg)

            if layer:
                base_reg.Layer = layer

            self._regen()
            return {
                "success": True,
                "operation": op_lower,
                "handle": str(base_reg.Handle),
                "area": float(base_reg.Area),
                "perimeter": float(base_reg.Perimeter),
                "centroid": list(base_reg.Centroid)[:2],
            }
        except Exception as e:
            return {"error": f"Region boolean operation failed: {e}"}

    def query_shape_properties(self, targets: List[Any]) -> Dict[str, Any]:
        """
        Inspect exact geometric properties of closed shapes (polylines, splines, circles, regions, hatches):
        returns area (sq ft & sq m), perimeter/length, centroid, and bounding box.
        """
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        results = []
        total_area = 0.0
        for t in targets:
            ent = self._get_entity(t)
            if not ent:
                results.append({"target": t, "error": "Entity not found"})
                continue
            e_type = str(ent.ObjectName)
            prop = {"target": t, "handle": str(ent.Handle), "type": e_type, "layer": str(ent.Layer)}
            try:
                if hasattr(ent, "Area"):
                    a = float(ent.Area)
                    prop["area"] = round(a, 4)
                    prop["area_sq_m"] = round(a * 0.092903, 3)
                    total_area += a
                if hasattr(ent, "Length"):
                    prop["length"] = round(float(ent.Length), 4)
                elif hasattr(ent, "Perimeter"):
                    prop["length"] = round(float(ent.Perimeter), 4)

                if hasattr(ent, "Centroid"):
                    prop["centroid"] = [round(float(c), 4) for c in list(ent.Centroid)[:2]]

                min_pt, max_pt = ent.GetBoundingBox()
                prop["bounding_box"] = [[round(float(c), 4) for c in min_pt[:2]], [round(float(c), 4) for c in max_pt[:2]]]
                if "centroid" not in prop:
                    prop["centroid"] = [round((min_pt[0] + max_pt[0]) / 2.0, 4), round((min_pt[1] + max_pt[1]) / 2.0, 4)]
            except Exception as e:
                prop["warning"] = str(e)

            results.append(prop)

        return {
            "success": True,
            "total_queried": len(targets),
            "total_area": round(total_area, 2),
            "total_area_sq_m": round(total_area * 0.092903, 2),
            "shapes": results,
        }

    def run_autocad_command(self, command: str, escape_first: bool = True) -> Dict[str, Any]:
        """
        Execute raw AutoCAD commands or AutoLISP directly in the active AutoCAD drawing.
        Cancels active prompts, detects newly created entities, and returns handles and feedback.
        """
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        if not command or not command.strip():
            return {"error": "Command string cannot be empty"}

        cmd_clean = command.strip()
        try:
            before_count = int(self.doc.ModelSpace.Count)

            if escape_first:
                try:
                    self.doc.SendCommand("\x1b\x1b")
                except Exception:
                    pass

            cmd_to_send = cmd_clean if cmd_clean.endswith("\n") else cmd_clean + "\n"
            self.doc.SendCommand(cmd_to_send)
            self._regen()

            after_count = int(self.doc.ModelSpace.Count)
            created_entities = []
            if after_count > before_count:
                for i in range(before_count, after_count):
                    try:
                        ent = self.doc.ModelSpace.Item(i)
                        created_entities.append({
                            "index": i,
                            "handle": str(ent.Handle),
                            "type": str(ent.ObjectName),
                            "layer": str(ent.Layer),
                        })
                    except Exception:
                        pass

            return {
                "success": True,
                "command": cmd_clean,
                "entities_before": before_count,
                "entities_after": after_count,
                "created_count": len(created_entities),
                "created_entities": created_entities,
            }
        except Exception as e:
            return {"error": f"Failed to execute AutoCAD command: {e}", "command": cmd_clean}

    def eval_lisp(self, code: str) -> Dict[str, Any]:
        """Evaluate an AutoLISP expression directly in AutoCAD."""
        clean_code = code.strip()
        if not clean_code.startswith("(") or not clean_code.endswith(")"):
            clean_code = f"({clean_code})"
        return self.run_autocad_command(clean_code, escape_first=False)

    def import_geometry_file(self, file_path: str, format: Optional[str] = "auto",
                             layer: Optional[str] = None, scale: float = 1.0,
                             insertion_point: Optional[List[float]] = None) -> Dict[str, Any]:
        """
        Import drawing geometry directly from a local DXF, SVG, or JSON file.
        Avoids sending huge coordinate lists through the LLM context window.
        """
        import os
        if not os.path.isfile(file_path):
            return {"error": f"File '{file_path}' does not exist"}

        fmt = format.lower() if format and format != "auto" else os.path.splitext(file_path)[1].lower().lstrip(".")
        ins_pt = insertion_point or [0.0, 0.0]

        if fmt == "json":
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                ops = data if isinstance(data, list) else data.get("operations", [])
                if not ops:
                    return {"error": "No operations found in JSON file"}
                return self.execute_batch(ops)
            except Exception as e:
                return {"error": f"Failed to parse or execute JSON file: {e}"}

        elif fmt == "dxf":
            if not self.ensure_connection():
                return {"error": "Not connected to AutoCAD"}
            norm_path = os.path.abspath(file_path).replace("\\", "/")
            cmd = f'_-INSERT "{norm_path}" {ins_pt[0]},{ins_pt[1]} {scale} {scale} 0'
            res = self.run_autocad_command(cmd)
            res["imported_format"] = "dxf"
            res["file_path"] = norm_path
            return res

        elif fmt == "svg":
            if not self.ensure_connection():
                return {"error": "Not connected to AutoCAD"}
            import xml.etree.ElementTree as ET
            try:
                tree = ET.parse(file_path)
                root = tree.getroot()
                ops = []
                for elem in root.iter():
                    tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
                    if tag == "rect":
                        x = (float(elem.attrib.get("x", 0.0)) + ins_pt[0]) * scale
                        y = (float(elem.attrib.get("y", 0.0)) + ins_pt[1]) * scale
                        w = float(elem.attrib.get("width", 0.0)) * scale
                        h = float(elem.attrib.get("height", 0.0)) * scale
                        ops.append({"tool": "create_rectangle", "params": {"corner1": [x, y], "corner2": [x + w, y + h], "layer": layer}})
                    elif tag == "circle":
                        cx = (float(elem.attrib.get("cx", 0.0)) + ins_pt[0]) * scale
                        cy = (float(elem.attrib.get("cy", 0.0)) + ins_pt[1]) * scale
                        r = float(elem.attrib.get("r", 0.0)) * scale
                        ops.append({"tool": "create_circle", "params": {"center": [cx, cy], "radius": r, "layer": layer}})
                    elif tag == "line":
                        x1 = (float(elem.attrib.get("x1", 0.0)) + ins_pt[0]) * scale
                        y1 = (float(elem.attrib.get("y1", 0.0)) + ins_pt[1]) * scale
                        x2 = (float(elem.attrib.get("x2", 0.0)) + ins_pt[0]) * scale
                        y2 = (float(elem.attrib.get("y2", 0.0)) + ins_pt[1]) * scale
                        ops.append({"tool": "create_line", "params": {"start": [x1, y1], "end": [x2, y2], "layer": layer}})
                    elif tag in ("polyline", "polygon"):
                        pts_str = elem.attrib.get("points", "").strip()
                        if pts_str:
                            raw = [float(val) for val in pts_str.replace(",", " ").split() if val]
                            pts = [[(raw[k] + ins_pt[0]) * scale, (raw[k+1] + ins_pt[1]) * scale] for k in range(0, len(raw) - 1, 2)]
                            if len(pts) >= 2:
                                ops.append({"tool": "create_polyline", "params": {"points": pts, "closed": (tag == "polygon"), "layer": layer}})

                if ops:
                    return self.execute_batch(ops)
                return {"success": True, "message": "SVG parsed but no basic vector elements found", "ops_count": 0}
            except Exception as e:
                return {"error": f"Failed to parse SVG file: {e}"}

        return {"error": f"Unsupported format '{fmt}'. Supported: dxf, svg, json."}

    def undo_last_operation(self) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            self.doc.SendCommand("_.UNDO\n1\n")
            return {"success": True}
        except Exception as e:
            return {"error": f"Undo failed: {e}"}

    # ------------------------------------------------------------------
    # Session
    # ------------------------------------------------------------------
    def zoom_extents(self) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            self.acad_app.Visible = True
            try:
                self.acad_app.WindowState = 3  # Maximize
            except Exception:
                pass
            self.acad_app.ZoomExtents()
            self._regen()
            return {"success": True}
        except Exception as e:
            return {"error": f"Zoom failed: {e}"}

    def save_drawing(self, path: Optional[str] = None) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        try:
            if path:
                self.doc.SaveAs(path)
            else:
                self.doc.Save()
            return {"success": True, "path": path or str(self.doc.FullName)}
        except Exception as e:
            return {"error": f"Save failed: {e}"}

    def get_design_workflow_guide(self) -> Dict[str, Any]:
        return {"guide": WORKFLOW_GUIDE}

    # ------------------------------------------------------------------
    # Agentic Floor Plan & Universal Design Methods
    # ------------------------------------------------------------------
    def plan_and_design(self, brief: str, custom_rooms: Optional[List[dict]] = None,
                        is_gfc: bool = False, detail_level: str = "full",
                        units: Optional[str] = None, clear_first: bool = False,
                        execute_draw: bool = True) -> Dict[str, Any]:
        """
        Universal architectural design and drafting engine.
        Supports any typology (houses, offices, clinics, studios) or custom room arrangements.
        Supports concept floor plans and contractor-ready GFC drawings.
        """
        if units:
            self.set_drawing_units(units)

        brief_lower = brief.lower()
        if any(k in brief_lower for k in ["gfc", "working drawing", "construction drawing", "structural"]):
            is_gfc = True

        if not execute_draw:
            if is_gfc:
                return self.orchestrator.get_gfc_plan(brief, custom_rooms=custom_rooms)
            else:
                return self.orchestrator.get_spatial_plan(brief, custom_rooms=custom_rooms)

        return self.orchestrator.plan_and_design(
            brief=brief,
            custom_rooms=custom_rooms,
            is_gfc=is_gfc,
            clear_first=clear_first,
            units=units,
        )

    def design_floor_plan(self, brief: str, clear_first: bool = True) -> Dict[str, Any]:
        """Run the end-to-end agentic design pipeline (backward compatible alias to plan_and_design)."""
        return self.plan_and_design(brief=brief, is_gfc=False, clear_first=clear_first)

    def design_gfc_drawing(self, brief: str, clear_first: bool = True) -> Dict[str, Any]:
        """Run the full Good-for-Construction (GFC) pipeline (backward compatible alias to plan_and_design)."""
        return self.plan_and_design(brief=brief, is_gfc=True, clear_first=clear_first)

    def get_gfc_plan(self, brief: str) -> Dict[str, Any]:
        """Generate a complete Good-for-Construction (GFC) plan without drawing."""
        return self.plan_and_design(brief=brief, is_gfc=True, execute_draw=False)

    def get_spatial_plan(self, brief: str) -> Dict[str, Any]:
        """Generate a complete spatial plan without drawing."""
        return self.plan_and_design(brief=brief, is_gfc=False, execute_draw=False)

    def validate_plan(self, brief: str) -> Dict[str, Any]:
        """Validate a spatial plan against building codes without drawing."""
        return self.orchestrator.validate_only(brief)

    def get_room_templates(self) -> Dict[str, Any]:
        """Retrieve standard room configurations, furniture templates, and building codes."""
        return self.orchestrator.get_room_templates()

    # ------------------------------------------------------------------
    # Batch execution -- THE key tool for building a full floor plan
    # efficiently. Runs a list of {"tool": name, "params": {...}} ops
    # against the same dispatch table used by the MCP handler, suppressing
    # per-entity regen and doing exactly one at the end.
    # ------------------------------------------------------------------
    def _dispatch_table(self) -> Dict[str, Any]:
        return {
            "create_layer": self.create_layer,
            "set_current_layer": self.set_current_layer,
            "create_line": self.create_line,
            "create_polyline": self.create_polyline,
            "create_spline": self.create_spline,
            "create_rectangle": self.create_rectangle,
            "create_circle": self.create_circle,
            "create_arc": self.create_arc,
            "create_text": self.create_text,
            "create_mtext": self.create_mtext,
            "create_dimension": self.create_dimension,
            "create_wall": self.create_wall,
            "create_curved_wall": self.create_curved_wall,
            "create_door": self.create_door,
            "create_curved_door": self.create_curved_door,
            "create_window": self.create_window,
            "create_curved_window": self.create_curved_window,
            "create_furniture_symbol": self.create_furniture_symbol,
            "create_hatch": self.create_hatch,
            "create_boundary_hatch": self.create_boundary_hatch,
            "create_column": self.create_column,
            "create_staircase": self.create_staircase,
            "join_and_trim_walls": self.join_and_trim_walls,
            "cut_wall_opening": self.cut_wall_opening,
            "cut_curved_wall_opening": self.cut_curved_wall_opening,
            "move_entities": self.move_entities,
            "rotate_entities": self.rotate_entities,
            "scale_entities": self.scale_entities,
            "offset_entity": self.offset_entity,
            "modify_polyline_points": self.modify_polyline_points,
            "region_boolean": self.region_boolean,
            "query_shape_properties": self.query_shape_properties,
            "run_autocad_command": self.run_autocad_command,
            "eval_lisp": self.eval_lisp,
            "import_geometry_file": self.import_geometry_file,
            "delete_entities": self.delete_entities,
            "delete_entities_by_handles": self.delete_entities_by_handles,
            "delete_entities_by_layer": self.delete_entities_by_layer,
            "delete_entities_by_type": self.delete_entities_by_type,
            "change_entity_color": self.change_entity_color,
            "set_drawing_units": self.set_drawing_units,
            "plan_and_design": self.plan_and_design,
        }

    def execute_batch(self, operations: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not self.ensure_connection():
            return {"error": "Not connected to AutoCAD"}
        table = self._dispatch_table()
        results = []
        self._suppress_regen = True
        try:
            for idx, op in enumerate(operations):
                tool = op.get("tool")
                params = op.get("params", {})
                fn = table.get(tool)
                if fn is None:
                    results.append({"index": idx, "tool": tool, "error": f"Unknown batch tool: {tool}"})
                    continue
                try:
                    result = fn(**params)
                except TypeError as e:
                    result = {"error": f"Bad params for {tool}: {e}"}
                except Exception as e:
                    result = {"error": f"{tool} failed: {e}"}
                results.append({"index": idx, "tool": tool, "result": result})
        finally:
            self._suppress_regen = False
            self._regen()
            try:
                self.acad_app.ZoomExtents()
            except Exception:
                pass
        succeeded = sum(1 for r in results if r.get("result", {}).get("success"))
        return {"total_ops": len(operations), "succeeded": succeeded,
                "failed": len(operations) - succeeded, "results": results}

    # ------------------------------------------------------------------
    # MCP tool registration
    # ------------------------------------------------------------------
    def setup_tools(self):

        def pt_schema(desc):
            return {"type": "array", "items": {"type": "number"}, "description": desc}

        color_schema = {"type": "string", "description": "Color name (red, blue, green, yellow, "
                        "cyan, magenta, white, black, gray, light_gray) or ACI number. Omit to use "
                        "the layer's default color."}
        layer_schema = {"type": "string", "description": "Layer name. Omit to use the tool's "
                        "default standard layer (e.g. walls default to WALLS)."}

        @self.server.list_tools()
        async def handle_list_tools() -> List[types.Tool]:
            return [
                types.Tool(name="plan_and_design",
                    description="Universal senior architect planning and design tool. Generates complete floor plans, "
                                 "structural layouts, and working/GFC drawings in AutoCAD for ANY typology (houses, "
                                 "offices, clinics, studios, villas) or user-specified custom room layouts.",
                    inputSchema={"type": "object", "properties": {
                        "brief": {"type": "string", "description": "Design brief describing the building or requirements."},
                        "custom_rooms": {
                            "type": "array",
                            "description": "Optional list of fixed/custom room definitions [{'name': 'living', 'x': 0, 'y': 0, 'w': 20, 'd': 15, 'type': 'living'}, ...]. If provided, overrides template placement.",
                            "items": {"type": "object", "properties": {
                                "name": {"type": "string"},
                                "label": {"type": "string"},
                                "x": {"type": "number"},
                                "y": {"type": "number"},
                                "w": {"type": "number"},
                                "d": {"type": "number"},
                                "type": {"type": "string"},
                            }, "required": ["name", "x", "y", "w", "d"]}
                        },
                        "is_gfc": {"type": "boolean", "default": False, "description": "Whether to generate full Good-for-Construction annotations, columns, plumbing, schedules, and title block."},
                        "units": {"type": "string", "description": "Drawing units: 'feet', 'inches', 'meters', 'mm', or 'cm'."},
                        "clear_first": {"type": "boolean", "default": False, "description": "Whether to clear model space before drawing."},
                        "execute_draw": {"type": "boolean", "default": True, "description": "If False, returns spatial plan specification without drawing."},
                    }, "required": ["brief"]}),

                types.Tool(name="design_gfc_drawing",
                    description="Autonomous Good-for-Construction (GFC) floor plan designer. Generates a "
                                 "contractor-ready drawing in AutoCAD directly from a natural-language brief. "
                                 "Includes structural column grid, brick wall hatching, plumbing shafts, "
                                 "door/window schedule table, professional title block, scale bar, section markers, "
                                 "and electrical layout with intelligent defaults and prompt-based parameter overrides.",
                    inputSchema={"type": "object", "properties": {
                        "brief": {"type": "string", "description": "Design brief with optional overrides (e.g. '3BHK 1200 sqft north facing, exterior wall 12 inch, front setback 10 feet')."},
                        "clear_first": {"type": "boolean", "default": True, "description": "Whether to clear existing drawing canvas before starting."},
                    }, "required": ["brief"]}),

                types.Tool(name="get_gfc_plan",
                    description="Generate a full Good-for-Construction (GFC) plan specification (columns, "
                                 "plumbing shafts, staircase, setbacks, electrical, schedules) without drawing.",
                    inputSchema={"type": "object", "properties": {
                        "brief": {"type": "string", "description": "Natural-language design brief with optional overrides."},
                    }, "required": ["brief"]}),

                types.Tool(name="design_floor_plan",
                    description="Autonomous agentic floor plan designer. Orchestrates the Architect, "
                                 "Structural Validator, Drafter, Inspector, and Reviser agents to plan, "
                                 "validate, batch-draw, inspect, and self-correct a complete architectural "
                                 "floor plan in AutoCAD. Example brief: '3BHK, 1200 sqft, north-facing'.",
                    inputSchema={"type": "object", "properties": {
                        "brief": {"type": "string", "description": "Natural-language design brief (e.g. '3BHK, 1200 sqft, north facing')."},
                        "clear_first": {"type": "boolean", "default": True, "description": "Whether to clear existing entities before drawing."},
                    }, "required": ["brief"]}),

                types.Tool(name="get_design_status",
                    description="Query current status and logs of the design orchestrator and agents.",
                    inputSchema={"type": "object", "properties": {}, "required": []}),

                types.Tool(name="revise_design",
                    description="Provide feedback to revise the active floor plan design and re-run the pipeline.",
                    inputSchema={"type": "object", "properties": {
                        "feedback": {"type": "string", "description": "Feedback or changes requested (e.g. 'add a pooja room', 'make balcony wider')."},
                    }, "required": ["feedback"]}),

                types.Tool(name="get_spatial_plan",
                    description="Generate a complete spatial plan (rooms, walls, doors, windows, furniture, "
                                 "labels, dimensions) without drawing it in AutoCAD.",
                    inputSchema={"type": "object", "properties": {
                        "brief": {"type": "string", "description": "Natural-language design brief."},
                    }, "required": ["brief"]}),

                types.Tool(name="validate_plan",
                    description="Run the Structural Validator agent against building codes on a spatial plan without drawing.",
                    inputSchema={"type": "object", "properties": {
                        "brief": {"type": "string", "description": "Natural-language design brief."},
                    }, "required": ["brief"]}),

                types.Tool(name="get_room_templates",
                    description="Retrieve standard BHK room configs, furniture templates, and building code rules.",
                    inputSchema={"type": "object", "properties": {}, "required": []}),

                types.Tool(name="get_design_workflow_guide",
                    description="Returns the recommended step-by-step strategy for planning and "
                                 "building a full floor plan with this tool set. Call this first.",
                    inputSchema={"type": "object", "properties": {}, "required": []}),

                types.Tool(name="get_drawing_info",
                    description="Get info about the current drawing: filename, entity count, "
                                 "current layer, all layers.",
                    inputSchema={"type": "object", "properties": {}, "required": []}),

                types.Tool(name="get_entities",
                    description="Query entities currently in the drawing, optionally filtered by "
                                 "layer and/or entity type. Use this to verify what you've built.",
                    inputSchema={"type": "object", "properties": {
                        "max_entities": {"type": "integer", "minimum": 1},
                        "layer": {"type": "string"},
                        "entity_type": {"type": "string", "description": "e.g. AcDbLine, AcDbPolyline, AcDbCircle, AcDbArc, AcDbText"},
                    }, "required": []}),

                types.Tool(name="create_layer",
                    description="Create (or no-op if it already exists) a layer with a color.",
                    inputSchema={"type": "object", "properties": {
                        "name": {"type": "string"}, "color": color_schema,
                        "description": {"type": "string"},
                    }, "required": ["name"]}),

                types.Tool(name="set_current_layer",
                    description="Set the active layer for subsequent manual AutoCAD interaction.",
                    inputSchema={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}),

                types.Tool(name="create_line",
                    description="Draw a single straight line.",
                    inputSchema={"type": "object", "properties": {
                        "start": pt_schema("[x,y]"), "end": pt_schema("[x,y]"),
                        "color": color_schema, "layer": layer_schema,
                        "lineweight": {"type": "integer", "description": "Print lineweight in hundredths of mm, e.g. 25 = 0.25mm."},
                    }, "required": ["start", "end"]}),

                types.Tool(name="create_polyline",
                    description="Draw a multi-segment polyline (optionally closed) through an "
                                 "arbitrary list of [x,y] or [x,y,bulge] points. Optionally pass bulges "
                                 "for arc segments. Use for straight or organic curved room outlines.",
                    inputSchema={"type": "object", "properties": {
                        "points": {"type": "array", "description": "Array of [x,y] or [x,y,bulge] coordinates", "minItems": 2},
                        "closed": {"type": "boolean", "default": False},
                        "bulges": {"type": "array", "items": {"type": "number"}, "description": "Optional list of segment bulges (tan(included_angle/4))."},
                        "color": color_schema, "layer": layer_schema,
                        "lineweight": {"type": "integer"},
                    }, "required": ["points"]}),

                types.Tool(name="create_spline",
                    description="Draw a smooth parametric NURBS spline through fit points. "
                                 "Ideal for freeform, organic, flowing architectural curves with 6-10 control points.",
                    inputSchema={"type": "object", "properties": {
                        "fit_points": {"type": "array", "items": pt_schema("[x,y] or [x,y,z]"), "minItems": 2},
                        "start_tangent": pt_schema("[x,y,z] start tangent vector"),
                        "end_tangent": pt_schema("[x,y,z] end tangent vector"),
                        "closed": {"type": "boolean", "default": False},
                        "color": color_schema, "layer": layer_schema,
                        "lineweight": {"type": "integer"},
                    }, "required": ["fit_points"]}),

                types.Tool(name="create_rectangle",
                    description="Axis-aligned rectangle as one closed polyline entity.",
                    inputSchema={"type": "object", "properties": {
                        "corner1": pt_schema("[x,y]"), "corner2": pt_schema("[x,y]"),
                        "color": color_schema, "layer": layer_schema, "lineweight": {"type": "integer"},
                    }, "required": ["corner1", "corner2"]}),

                types.Tool(name="create_circle",
                    description="Draw a circle.",
                    inputSchema={"type": "object", "properties": {
                        "center": pt_schema("[x,y]"), "radius": {"type": "number"},
                        "color": color_schema, "layer": layer_schema, "lineweight": {"type": "integer"},
                    }, "required": ["center", "radius"]}),

                types.Tool(name="create_arc",
                    description="Draw an arc. Angles in degrees, 0 = +X axis, counter-clockwise.",
                    inputSchema={"type": "object", "properties": {
                        "center": pt_schema("[x,y]"), "radius": {"type": "number"},
                        "start_angle": {"type": "number"}, "end_angle": {"type": "number"},
                        "color": color_schema, "layer": layer_schema, "lineweight": {"type": "integer"},
                    }, "required": ["center", "radius", "start_angle", "end_angle"]}),

                types.Tool(name="create_text",
                    description="Place a text label with exact alignment (left, center, middle, middle_center, top_center, etc.).",
                    inputSchema={"type": "object", "properties": {
                        "position": pt_schema("[x,y]"), "text": {"type": "string"},
                        "height": {"type": "number", "default": 1.0},
                        "justification": {"type": "string", "default": "left", "description": "'left', 'center', 'right', 'middle', 'middle_center', 'top_center', etc."},
                        "color": color_schema, "layer": layer_schema,
                        "rotation": {"type": "number", "description": "Degrees", "default": 0},
                    }, "required": ["position", "text"]}),

                types.Tool(name="create_mtext",
                    description="Place multi-line formatted text with exact attachment anchoring (middle_center, top_center, etc.) and width bounds.",
                    inputSchema={"type": "object", "properties": {
                        "position": pt_schema("[x,y]"), "text": {"type": "string"},
                        "height": {"type": "number", "default": 1.0},
                        "width": {"type": "number", "default": 0.0, "description": "Bounding width for text wrap (0 for no wrap)."},
                        "attachment": {"type": "string", "default": "middle_center", "description": "'middle_center', 'top_left', 'top_center', 'bottom_center', etc."},
                        "color": color_schema, "layer": layer_schema,
                        "rotation": {"type": "number", "description": "Degrees", "default": 0},
                    }, "required": ["position", "text"]}),

                types.Tool(name="create_dimension",
                    description="Aligned linear dimension between two points, with a third point "
                                 "controlling where the dimension line sits.",
                    inputSchema={"type": "object", "properties": {
                        "point1": pt_schema("[x,y]"), "point2": pt_schema("[x,y]"),
                        "dim_line_point": pt_schema("[x,y] -- offset location for the dimension line"),
                        "color": color_schema, "layer": layer_schema,
                    }, "required": ["point1", "point2", "dim_line_point"]}),

                types.Tool(name="create_wall",
                    description="Draw a wall as a solid rectangular polyline of real thickness "
                                 "between two centerline points. Leave gaps between wall segments "
                                 "for planned doors/windows -- this tool does not cut openings.",
                    inputSchema={"type": "object", "properties": {
                        "start": pt_schema("[x,y] centerline start"), "end": pt_schema("[x,y] centerline end"),
                        "thickness": {"type": "number", "default": 0.75},
                        "color": color_schema, "layer": layer_schema,
                    }, "required": ["start", "end"]}),

                types.Tool(name="create_door",
                    description="Draw a door symbol (leaf + swing arc) at a wall opening you've "
                                 "already left a gap for. hinge_side_angle is the direction (deg, "
                                 "0=+X) the closed leaf points from the hinge before swinging.",
                    inputSchema={"type": "object", "properties": {
                        "hinge_point": pt_schema("[x,y]"), "width": {"type": "number"},
                        "swing_angle": {"type": "number", "default": 90},
                        "hinge_side_angle": {"type": "number", "default": 0},
                        "color": color_schema, "layer": layer_schema,
                    }, "required": ["hinge_point", "width"]}),

                types.Tool(name="create_window",
                    description="Draw a window symbol across a wall opening you've already left "
                                 "a gap for.",
                    inputSchema={"type": "object", "properties": {
                        "start": pt_schema("[x,y]"), "end": pt_schema("[x,y]"),
                        "color": color_schema, "layer": layer_schema,
                    }, "required": ["start", "end"]}),

                types.Tool(name="create_furniture_symbol",
                    description="Draw a generic rotated rectangle (optionally labeled) for a "
                                 "furniture/fixture item. No furniture catalog is built in -- pick "
                                 "your own width/depth/rotation/label per item.",
                    inputSchema={"type": "object", "properties": {
                        "center": pt_schema("[x,y]"), "width": {"type": "number"}, "depth": {"type": "number"},
                        "rotation": {"type": "number", "default": 0}, "label": {"type": "string"},
                        "color": color_schema, "layer": layer_schema,
                    }, "required": ["center", "width", "depth"]}),

                types.Tool(name="create_hatch",
                    description="Create a hatch pattern over a rectangular region [x, y, w, h].",
                    inputSchema={"type": "object", "properties": {
                        "x": {"type": "number"}, "y": {"type": "number"},
                        "w": {"type": "number"}, "h": {"type": "number"},
                        "pattern": {"type": "string", "default": "ANSI31"},
                        "scale": {"type": "number", "default": 1.0},
                        "angle": {"type": "number", "default": 45.0},
                        "layer": layer_schema, "color": color_schema,
                    }, "required": ["x", "y", "w", "h"]}),

                types.Tool(name="delete_entities_by_handles",
                    description="Delete specific entities by handle (from get_entities).",
                    inputSchema={"type": "object", "properties": {
                        "handles": {"type": "array", "items": {"type": "string"}},
                    }, "required": ["handles"]}),

                types.Tool(name="delete_entities_by_layer",
                    description="Delete every entity on a layer.",
                    inputSchema={"type": "object", "properties": {"layer": {"type": "string"}}, "required": ["layer"]}),

                types.Tool(name="delete_entities_by_type",
                    description="Delete every entity of a given AutoCAD type (e.g. AcDbCircle).",
                    inputSchema={"type": "object", "properties": {"entity_type": {"type": "string"}}, "required": ["entity_type"]}),

                types.Tool(name="delete_all_entities",
                    description="Delete everything in the drawing. Requires confirm=true.",
                    inputSchema={"type": "object", "properties": {"confirm": {"type": "boolean", "default": False}}, "required": ["confirm"]}),

                types.Tool(name="change_entity_color",
                    description="Change an existing entity's color by handle.",
                    inputSchema={"type": "object", "properties": {
                        "handle": {"type": "string"}, "color": {"type": "string"},
                    }, "required": ["handle", "color"]}),

                types.Tool(name="undo_last_operation",
                    description="Undo the last AutoCAD operation (Ctrl+Z equivalent).",
                    inputSchema={"type": "object", "properties": {}, "required": []}),

                types.Tool(name="zoom_extents",
                    description="Zoom the viewport to fit all drawn objects.",
                    inputSchema={"type": "object", "properties": {}, "required": []}),

                types.Tool(name="save_drawing",
                    description="Save the drawing (Save, or Save As if a path is given).",
                    inputSchema={"type": "object", "properties": {"path": {"type": "string"}}, "required": []}),

                types.Tool(name="join_and_trim_walls",
                    description="Wall synthesis and clean-up tool. Takes a list of wall centerlines or segments, "
                                 "and computes clean, watertight trimmed outlines with proper thickness, "
                                 "resolving all overlapping L-corners and T-junctions seamlessly via 2D boolean union.",
                    inputSchema={"type": "object", "properties": {
                        "centerlines": {
                            "type": "array",
                            "description": "List of centerline segments [[[x1, y1], [x2, y2]], ...]",
                            "items": {"type": "array", "items": pt_schema("[x,y]"), "minItems": 2}
                        },
                        "wall_thickness": {"type": "number", "default": 0.75, "description": "Wall thickness in drawing units (default 0.75 ft / 9 inches)."},
                        "layer": {"type": "string", "default": "WALLS", "description": "Layer name (defaults to WALLS in white)."},
                        "draw": {"type": "boolean", "default": True, "description": "Whether to draw the resulting polylines in AutoCAD."},
                    }, "required": ["centerlines"]}),

                types.Tool(name="cut_wall_opening",
                    description="Punch a door or window opening directly into an existing wall polyline, "
                                 "generating clean perpendicular jambs without redrawing the wall from scratch.",
                    inputSchema={"type": "object", "properties": {
                        "target": {"type": "string", "description": "Wall entity handle or index to cut."},
                        "opening_start": pt_schema("[x,y] opening start point"),
                        "opening_end": pt_schema("[x,y] opening end point"),
                        "opening_depth": {"type": "number", "description": "Cutter depth across the wall (defaults to 5.0 units)."},
                        "layer": {"type": "string", "description": "Layer for resulting wall segments (defaults to existing wall layer)."},
                    }, "required": ["target", "opening_start", "opening_end"]}),

                types.Tool(name="move_entities",
                    description="Move one or more entities in-place from a base point to a destination point.",
                    inputSchema={"type": "object", "properties": {
                        "targets": {"type": "array", "items": {"type": "string"}, "description": "List of entity handles to move."},
                        "from_point": pt_schema("[x,y] base point"),
                        "to_point": pt_schema("[x,y] target point"),
                    }, "required": ["targets", "from_point", "to_point"]}),

                types.Tool(name="rotate_entities",
                    description="Rotate one or more entities in-place around a base point by an angle in degrees.",
                    inputSchema={"type": "object", "properties": {
                        "targets": {"type": "array", "items": {"type": "string"}, "description": "List of entity handles to rotate."},
                        "base_point": pt_schema("[x,y] rotation center"),
                        "angle_deg": {"type": "number", "description": "Rotation angle in degrees (counter-clockwise)."},
                    }, "required": ["targets", "base_point", "angle_deg"]}),

                types.Tool(name="scale_entities",
                    description="Scale one or more entities in-place from a base point by a scale factor.",
                    inputSchema={"type": "object", "properties": {
                        "targets": {"type": "array", "items": {"type": "string"}, "description": "List of entity handles to scale."},
                        "base_point": pt_schema("[x,y] scale origin"),
                        "scale_factor": {"type": "number", "description": "Scale factor (e.g. 2.0 to double, 0.5 to halve)."},
                    }, "required": ["targets", "base_point", "scale_factor"]}),

                types.Tool(name="offset_entity",
                    description="Offset a polyline or curve by a given distance. Positive/negative values offset outward/inward.",
                    inputSchema={"type": "object", "properties": {
                        "target": {"type": "string", "description": "Entity handle to offset."},
                        "distance": {"type": "number", "description": "Offset distance in drawing units."},
                        "layer": layer_schema,
                    }, "required": ["target", "distance"]}),

                types.Tool(name="modify_polyline_points",
                    description="Modify an existing polyline's vertex coordinates in-place without deleting and recreating it.",
                    inputSchema={"type": "object", "properties": {
                        "target": {"type": "string", "description": "Polyline entity handle."},
                        "points": {"type": "array", "items": pt_schema("[x,y]"), "description": "New array of [x, y] vertex coordinates."},
                        "closed": {"type": "boolean", "description": "Whether the polyline should be closed."},
                    }, "required": ["target", "points"]}),

                types.Tool(name="delete_entities",
                    description="Delete one or more specific entities by handle or index.",
                    inputSchema={"type": "object", "properties": {
                        "targets": {"type": "array", "items": {"type": "string"}, "description": "List of entity handles to delete."},
                    }, "required": ["targets"]}),

                types.Tool(name="create_column",
                    description="Draw an architectural/structural column with solid hatch and optional label.",
                    inputSchema={"type": "object", "properties": {
                        "x": {"type": "number", "description": "Center X coordinate."},
                        "y": {"type": "number", "description": "Center Y coordinate."},
                        "width": {"type": "number", "default": 0.75, "description": "Column width (default 0.75 ft / 9 inches)."},
                        "depth": {"type": "number", "default": 0.75, "description": "Column depth (default 0.75 ft / 9 inches)."},
                        "rotation": {"type": "number", "default": 0.0, "description": "Rotation angle in degrees."},
                        "layer": {"type": "string", "default": "COLUMNS", "description": "Layer name."},
                        "hatch": {"type": "boolean", "default": True, "description": "Whether to add solid hatch inside the column."},
                        "label": {"type": "string", "description": "Optional label text (e.g. 'C1')."},
                    }, "required": ["x", "y"]}),

                types.Tool(name="create_staircase",
                    description="Draw a staircase flight (straight or dog-legged) with treads, landing, handrail, and direction arrow.",
                    inputSchema={"type": "object", "properties": {
                        "start_point": pt_schema("[x,y] bottom-left start coordinate"),
                        "num_risers": {"type": "integer", "default": 15, "description": "Total number of risers/steps."},
                        "tread_depth": {"type": "number", "default": 0.833, "description": "Depth of each tread (default 10 inches / 0.833 ft)."},
                        "width": {"type": "number", "default": 3.0, "description": "Flight width (default 3.0 ft)."},
                        "flight_type": {"type": "string", "default": "straight", "description": "'straight' or 'dog_legged'."},
                        "direction": {"type": "string", "default": "up", "description": "'up' or 'down'."},
                        "layer": {"type": "string", "default": "STAIRS"},
                        "show_handrail": {"type": "boolean", "default": True},
                        "show_arrow": {"type": "boolean", "default": True},
                    }, "required": ["start_point"]}),

                types.Tool(name="set_drawing_units",
                    description="Configure AutoCAD drawing units and measurement system (feet, inches, meters, mm, cm).",
                    inputSchema={"type": "object", "properties": {
                        "unit": {"type": "string", "description": "'feet', 'inches', 'meters', 'mm', or 'cm'."},
                    }, "required": ["unit"]}),

                types.Tool(name="create_boundary_hatch",
                    description="Create a hatch across any arbitrary boundary (curved, organic, or polygonal) with optional interior cutout holes, or hatch existing closed entities by handle.",
                    inputSchema={"type": "object", "properties": {
                        "boundary_points": {"type": "array", "description": "Outer boundary points [[x,y] or [x,y,bulge], ...]"},
                        "holes": {"type": "array", "description": "List of cutout hole polygons [[[x,y], ...], ...]"},
                        "entity_handles": {"type": "array", "items": {"type": "string"}, "description": "Handles of existing closed entities to hatch."},
                        "pattern": {"type": "string", "default": "SOLID", "description": "Hatch pattern ('SOLID', 'ANSI31', 'AR-CONC', etc.)."},
                        "scale": {"type": "number", "default": 1.0},
                        "angle": {"type": "number", "default": 0.0},
                        "layer": layer_schema, "color": color_schema,
                    }}),

                types.Tool(name="create_curved_wall",
                    description="Draw a curved wall with real thickness as a monolithic closed polyline with concentric outer and inner arcs and radial end-caps.",
                    inputSchema={"type": "object", "properties": {
                        "center": pt_schema("[x,y] arc center point"),
                        "radius": {"type": "number", "description": "Centerline radius of the wall."},
                        "start_angle": {"type": "number", "description": "Start angle in degrees (0 = +X axis)."},
                        "end_angle": {"type": "number", "description": "End angle in degrees."},
                        "thickness": {"type": "number", "default": 0.75, "description": "Wall thickness."},
                        "layer": layer_schema, "color": color_schema,
                    }, "required": ["center", "radius", "start_angle", "end_angle"]}),

                types.Tool(name="create_curved_window",
                    description="Draw curved window sills and glazing line concentric along a wall arc.",
                    inputSchema={"type": "object", "properties": {
                        "center": pt_schema("[x,y] arc center point"),
                        "radius": {"type": "number", "description": "Centerline radius of the window."},
                        "start_angle": {"type": "number", "description": "Start angle in degrees."},
                        "end_angle": {"type": "number", "description": "End angle in degrees."},
                        "thickness": {"type": "number", "default": 0.75},
                        "layer": layer_schema, "color": color_schema,
                    }, "required": ["center", "radius", "start_angle", "end_angle"]}),

                types.Tool(name="create_curved_door",
                    description="Draw a door symbol adapted to a curved wall opening.",
                    inputSchema={"type": "object", "properties": {
                        "center": pt_schema("[x,y] arc center point of the wall"),
                        "wall_radius": {"type": "number", "description": "Centerline radius of the wall."},
                        "hinge_angle": {"type": "number", "description": "Angular position of the hinge in degrees."},
                        "swing_angle": {"type": "number", "default": 90.0, "description": "Swing opening angle in degrees."},
                        "width": {"type": "number", "default": 3.0, "description": "Door width."},
                        "layer": layer_schema, "color": color_schema,
                    }, "required": ["center", "wall_radius", "hinge_angle"]}),

                types.Tool(name="cut_curved_wall_opening",
                    description="Slice a radial opening out of a curved or straight wall polyline.",
                    inputSchema={"type": "object", "properties": {
                        "target": {"type": "string", "description": "Wall entity handle to cut."},
                        "center": pt_schema("[x,y] arc center point"),
                        "start_angle": {"type": "number", "description": "Opening start angle in degrees."},
                        "end_angle": {"type": "number", "description": "Opening end angle in degrees."},
                        "layer": layer_schema,
                    }, "required": ["target", "center", "start_angle", "end_angle"]}),

                types.Tool(name="region_boolean",
                    description="Perform 2D Boolean operations (union, subtract, intersection) between closed shapes in AutoCAD using native AcDbRegion entities.",
                    inputSchema={"type": "object", "properties": {
                        "operation": {"type": "string", "description": "'union', 'subtract', or 'intersection'."},
                        "target_handles": {"type": "array", "items": {"type": "string"}, "description": "Primary shape handles to modify."},
                        "tool_handles": {"type": "array", "items": {"type": "string"}, "description": "Optional secondary tool shape handles (for subtract/intersection)."},
                        "layer": layer_schema,
                    }, "required": ["operation", "target_handles"]}),

                types.Tool(name="query_shape_properties",
                    description="Inspect exact geometric properties of closed shapes (polylines, splines, circles, regions, hatches): returns area (sq ft & sq m), perimeter/length, centroid, and bounding box.",
                    inputSchema={"type": "object", "properties": {
                        "targets": {"type": "array", "items": {"type": "string"}, "description": "List of entity handles to inspect."},
                    }, "required": ["targets"]}),

                types.Tool(name="run_autocad_command",
                    description="Execute raw AutoCAD commands or AutoLISP directly in the active AutoCAD drawing. Cancels active prompts, detects newly created entities, and returns handles and feedback.",
                    inputSchema={"type": "object", "properties": {
                        "command": {"type": "string", "description": "AutoCAD command or AutoLISP string (e.g. '_.REGION ALL ', '(setvar \"CLAYER\" \"WALLS\")')."},
                        "escape_first": {"type": "boolean", "default": True, "description": "Whether to send Escape first to clear active commands."},
                    }, "required": ["command"]}),

                types.Tool(name="eval_lisp",
                    description="Evaluate an AutoLISP expression directly in AutoCAD and return status and feedback.",
                    inputSchema={"type": "object", "properties": {
                        "code": {"type": "string", "description": "AutoLISP code expression (e.g. '(getvar \"TEXTSIZE\")')."},
                    }, "required": ["code"]}),

                types.Tool(name="import_geometry_file",
                    description="Import drawing geometry directly from a local DXF, SVG, or JSON file. Avoids sending huge coordinate lists through the LLM context window.",
                    inputSchema={"type": "object", "properties": {
                        "file_path": {"type": "string", "description": "Absolute path to local .dxf, .svg, or .json file."},
                        "format": {"type": "string", "default": "auto", "description": "'auto', 'dxf', 'svg', or 'json'."},
                        "layer": layer_schema,
                        "scale": {"type": "number", "default": 1.0},
                        "insertion_point": pt_schema("[x,y] origin offset"),
                    }, "required": ["file_path"]}),

                types.Tool(name="execute_batch",
                    description="Run a list of operations in ONE round trip. This is the primary "
                                 "way to build a full floor plan -- send all wall ops together, then "
                                 "all door/window ops, then all furniture, then text/dimensions. "
                                 "Only regenerates the AutoCAD view once at the end, so it's far "
                                 "faster than one tool call per entity. Each operation is "
                                 "{\"tool\": \"<one of the tool names above, minus get_/query tools>\", "
                                 "\"params\": {...matching that tool's inputSchema...}}. A failure in "
                                 "one operation does not stop the rest of the batch.",
                    inputSchema={"type": "object", "properties": {
                        "operations": {
                            "type": "array",
                            "items": {"type": "object", "properties": {
                                "tool": {"type": "string"}, "params": {"type": "object"},
                            }, "required": ["tool", "params"]},
                        },
                    }, "required": ["operations"]}),
            ]

        @self.server.call_tool()
        async def handle_call_tool(name: str, arguments: Dict[str, Any]) -> List[types.TextContent]:
            arguments = arguments or {}
            try:
                if name == "plan_and_design":
                    result = self.plan_and_design(
                        brief=arguments["brief"],
                        custom_rooms=arguments.get("custom_rooms"),
                        is_gfc=arguments.get("is_gfc", False),
                        detail_level=arguments.get("detail_level", "full"),
                        units=arguments.get("units"),
                        clear_first=arguments.get("clear_first", False),
                        execute_draw=arguments.get("execute_draw", True),
                    )
                elif name == "design_gfc_drawing":
                    result = self.design_gfc_drawing(arguments["brief"], arguments.get("clear_first", True))
                elif name == "get_gfc_plan":
                    result = self.get_gfc_plan(arguments["brief"])
                elif name == "design_floor_plan":
                    result = self.design_floor_plan(arguments["brief"], arguments.get("clear_first", True))
                elif name == "get_design_status":
                    result = self.get_design_status()
                elif name == "revise_design":
                    result = self.revise_design(arguments["feedback"])
                elif name == "get_spatial_plan":
                    result = self.get_spatial_plan(arguments["brief"])
                elif name == "validate_plan":
                    result = self.validate_plan(arguments["brief"])
                elif name == "get_room_templates":
                    result = self.get_room_templates()
                elif name == "get_design_workflow_guide":
                    result = self.get_design_workflow_guide()
                elif name == "get_drawing_info":
                    result = self.get_drawing_info()
                elif name == "get_entities":
                    result = self.get_entities(arguments.get("max_entities"), arguments.get("layer"),
                                                arguments.get("entity_type"))
                elif name == "create_layer":
                    result = self.create_layer(arguments["name"], arguments.get("color"),
                                                arguments.get("description", ""))
                elif name == "set_current_layer":
                    result = self.set_current_layer(arguments["name"])
                elif name == "delete_all_entities":
                    result = self.delete_all_entities(arguments.get("confirm", False))
                elif name == "zoom_extents":
                    result = self.zoom_extents()
                elif name == "save_drawing":
                    result = self.save_drawing(arguments.get("path"))
                elif name == "undo_last_operation":
                    result = self.undo_last_operation()
                elif name == "execute_batch":
                    result = self.execute_batch(arguments["operations"])
                else:
                    table = self._dispatch_table()
                    fn = table.get(name)
                    if fn is None:
                        result = {"error": f"Unknown tool: {name}"}
                    else:
                        result = fn(**arguments)
                return [types.TextContent(type="text", text=json.dumps(result, indent=2))]
            except Exception as e:
                return [types.TextContent(type="text", text=json.dumps({"error": f"Error calling tool {name}: {e}"}))]


async def main():
    autocad_server = AutoCADAgenticServer()
    autocad_server.connect_to_autocad()
    autocad_server.setup_tools()
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await autocad_server.server.run(
            read_stream, write_stream,
            InitializationOptions(
                server_name="autocad-agentic-mcp",
                server_version="1.0.0",
                capabilities=autocad_server.server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )


if __name__ == "__main__":
    asyncio.run(main())