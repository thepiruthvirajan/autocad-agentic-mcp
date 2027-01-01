# AutoCAD Agentic MCP Server

A Python Model Context Protocol (MCP) server that gives LLM agents direct, structured control over **AutoCAD** on Windows via COM automation (`pywin32`) — combining parametric architectural drafting tools, Shapely-powered wall geometry, curved architecture, file import, native AutoCAD command/AutoLISP execution, and a built-in multi-agent floor-plan & GFC (Good-for-Construction) pipeline.

> **58 MCP tools** exposed over `stdio` transport (`autocad-agentic-mcp` v1.0.0).

---

## Quick Start (Step-by-Step)

Follow these 6 steps to get this running on your computer with **Claude Desktop** and **AutoCAD**.

### 1. What You Need
- **Windows** (required — AutoCAD automation uses Windows COM)
- **Autodesk AutoCAD** installed on your PC
- **Python 3.10 or newer** — download from [python.org](https://www.python.org/downloads/) (check **"Add Python to PATH"** during install)
- **Claude Desktop** (or any MCP-compatible client such as Cursor or Antigravity)

### 2. Download & Install the Python Packages
Open **PowerShell** and run:

```powershell
# Clone this repo (or download & extract it to C:\autocad)
git clone <your-repo-url> C:\autocad
cd C:\autocad

# Create a virtual environment (recommended)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install the required packages
pip install mcp pywin32 shapely
```

Only **3 packages** are needed:
- `mcp` — runs the Model Context Protocol server
- `pywin32` — connects Python to AutoCAD on Windows
- `shapely` — handles clean wall joining, offsetting, and trimming math

### 3. Connect It to Claude Desktop
1. Open the Claude Desktop config file in Notepad:
   - Press `Win + R`, paste the line below, and press **Enter**:
     ```text
     %APPDATA%\Claude\claude_desktop_config.json
     ```
   - *(If the file does not exist yet, create it at that location.)*
2. Add the `autocad` entry inside `"mcpServers"`:
   ```json
   {
     "mcpServers": {
       "autocad": {
         "command": "C:\\autocad\\.venv\\Scripts\\python.exe",
         "args": ["C:\\autocad\\autocad_mcp\\server.py"]
       }
     }
   }
   ```
   - Note the **double backslashes** (`\\`) — JSON requires them on Windows.
   - If you cloned the project to a different folder, update both paths to match.
   - If you installed the packages globally instead of inside `.venv`, set `"command"` to `"python"`.
3. **Save** the file, then **fully quit and reopen Claude Desktop** (close it from the system tray too, not just the `X` button).

> **Using another MCP client?** Point it to the same `command` and `args` above using `stdio` transport.

### 4. Open AutoCAD
1. Launch **AutoCAD** and open a **blank drawing** (e.g. `Drawing1.dwg`).
2. Wait until the workspace finishes loading and **close any popup dialogs** or active commands (press `Esc` once or twice).

*(Tip: The server can also attach to or launch AutoCAD automatically, and re-syncs if you switch drawings — opening AutoCAD first is simply fastest.)*

### 5. Check the Connection
1. In Claude Desktop, open a new chat and check that the **autocad** MCP server/tools are enabled.
2. Send this quick check prompt:
   > Check my AutoCAD connection using `get_drawing_info` and tell me the active drawing name, entity count, and layers.
3. If it replies with your open drawing name (like `Drawing1.dwg`) and standard layers (`WALLS`, `DOORS`, `WINDOWS`, etc.), **you are connected!**

*(Optional — quick test before opening AutoCAD: run `python C:\autocad\autocad_mcp\server.py` in PowerShell to confirm there are no missing-package errors. Press `Ctrl + C` to exit.)*

### 6. Try Your First Prompt
Start simple to watch it draw live in AutoCAD:

> Using `execute_batch`, draw a 20 ft × 15 ft room in AutoCAD with 0.75 ft thick walls, leave a 3 ft door opening with a door symbol on the bottom wall, add a centered label `"Living Room"` inside, then call `zoom_extents`.

Or ask for a full plan:

> Set units to feet. Plan and draw a 2BHK floor plan (40 ft × 30 ft) using `join_and_trim_walls` / `execute_batch`, verify the room areas with `query_shape_properties`, and zoom extents.

---

## Features

- **Batch Drafting Engine (`execute_batch`)** — Send an entire floor plan or group of drawing operations in a single round trip with one viewport regeneration.
- **Exact Readback & Self-Verification** — `get_entities` and `query_shape_properties` return handles, layers, coordinates, areas (sq ft & sq m), perimeters, centroids, and bounding boxes as structured JSON.
- **Clean Wall Synthesis & Openings** — `join_and_trim_walls` computes watertight, trimmed wall outlines from centerlines using **Shapely**; `cut_wall_opening` and `cut_curved_wall_opening` punch clean openings with jambs directly into existing walls.
- **Curved & Organic Architecture** — Fit-point NURBS splines (`create_spline`), bulge-arc polylines (`create_polyline`), concentric curved walls (`create_curved_wall`), curved windows (`create_curved_window`), and curved doors (`create_curved_door`).
- **Hatching & 2D Booleans** — Arbitrary boundary hatches with interior cutout islands (`create_boundary_hatch`) and native `AcDbRegion` boolean operations (`region_boolean`: union, subtract, intersect).
- **Exact Text Alignment** — Single-line `create_text` with full AutoCAD justification support (`left`, `center`, `middle`, `middle_center`, `top_center`, etc.) and formatted multi-line `create_mtext`.
- **In-Place Editing** — `move_entities`, `rotate_entities`, `scale_entities`, `offset_entity`, `modify_polyline_points`, `change_entity_color`, and handle/layer/type deletions.
- **Bulk Geometry Import** — `import_geometry_file` loads local **DXF**, **SVG**, or **JSON** files directly into AutoCAD without bloating the LLM context window.
- **Command Line & AutoLISP Bridge** — `run_autocad_command` and `eval_lisp` cancel active prompts before execution, run native AutoCAD commands/LISP, and report entity count diffs.
- **Autonomous Floor-Plan & GFC Pipeline** — Built-in multi-agent orchestrator (`Architect` → `Structural Validator` → `Drafter` → `Inspector` → `Reviser`) supporting custom room layouts and GFC parameters.

---

## Architecture

```mermaid
flowchart LR
    LLM["LLM Client (MCP)"] -- "stdio / JSON" --> Server["server.py (58 Tools)"]
    Server -- "COM (pywin32)" --> AutoCAD["Running AutoCAD Instance"]
    Server -- "Wall union & trim" --> Shapely["Shapely Geometry Engine"]
    Server -- "Planning & GFC" --> Orch["orchestrator.py"]
    Orch --> Planner["spatial_planner.py"]
    Orch --> Validator["structural_validator.py"]
    Orch --> Drafter["drafter.py"]
    Orch --> Inspector["inspector.py"]
    Orch --> Reviser["reviser.py"]
    Planner --> Knowledge["knowledge.py"]
    Planner --> GFC["gfc_parameters.py"]
```

---

## Project Structure

```text
C:\autocad\
├── README.md
└── autocad_mcp\
    ├── __init__.py              # Package exports
    ├── server.py                # Main MCP server (58 tools, COM & Shapely ops)
    ├── orchestrator.py          # Multi-agent design pipeline coordinator
    ├── spatial_planner.py       # Architect Agent (room layouts, GFC specs, custom rooms)
    ├── gfc_parameters.py        # GFC parameter defaults and override parser
    ├── knowledge.py             # Building codes, room templates, furniture definitions
    ├── structural_validator.py  # Structural & code-compliance validator agent
    ├── drafter.py               # Plan / GFC spec -> execute_batch operations converter
    ├── inspector.py             # Drawing inspection agent
    ├── reviser.py               # Automated fix/revision agent
    ├── test_agentic.py          # Unit test suite (20 tests)
    └── docs\
        └── ARCHITECTURE_AUDIT.md
```

---

## Tool Reference (58 Tools)

### Batch & File Import
| Tool | Description |
| :--- | :--- |
| `execute_batch` | Run a list of drawing operations in **one** round trip (primary way to build full plans). |
| `import_geometry_file` | Import drawing geometry directly from a local **DXF**, **SVG**, or **JSON** file. |

### 2D Geometry & Curves
| Tool | Description |
| :--- | :--- |
| `create_line` | Draw a single straight line. |
| `create_polyline` | Draw a polyline (open or closed) from `[x, y]` or `[x, y, bulge]` points, or pass a separate `bulges` list for arc segments. |
| `create_spline` | Draw a smooth parametric NURBS spline through fit points. |
| `create_rectangle` | Draw an axis-aligned rectangle as a single closed polyline. |
| `create_circle` | Draw a circle. |
| `create_arc` | Draw an arc (angles in degrees, `0` = `+X`, counter-clockwise). |

### Architectural Drafting
| Tool | Description |
| :--- | :--- |
| `create_wall` | Draw a solid rectangular wall polyline with real thickness between two centerline points. |
| `join_and_trim_walls` | Synthesize clean, watertight, trimmed wall outlines from overlapping centerlines/segments. |
| `cut_wall_opening` | Cut a door or window opening into an existing straight wall polyline with perpendicular jambs. |
| `create_curved_wall` | Draw a curved wall with real thickness as a closed polyline with concentric arcs and radial end-caps. |
| `cut_curved_wall_opening` | Slice a radial opening out of a curved or straight wall polyline. |
| `create_door` | Draw a door symbol (leaf + swing arc) at a wall opening. |
| `create_curved_door` | Draw a door symbol adapted to a curved wall opening. |
| `create_window` | Draw a window symbol across a wall opening. |
| `create_curved_window` | Draw curved window sills and glazing lines concentric along a wall arc. |
| `create_column` | Draw an architectural/structural column with solid hatch and optional label. |
| `create_staircase` | Draw a straight or dog-legged staircase flight with treads, landing, handrail, and arrow. |
| `create_furniture_symbol` | Draw a rotated rectangular furniture/fixture symbol with optional label. |

### Hatching & Booleans
| Tool | Description |
| :--- | :--- |
| `create_hatch` | Create a hatch pattern over a rectangular region `[x, y, w, h]`. |
| `create_boundary_hatch` | Hatch an arbitrary curved, organic, or polygonal boundary (with optional cutout holes) or existing closed entity handles. |
| `region_boolean` | Perform 2D `union`, `subtract`, or `intersection` between closed shapes using native `AcDbRegion` entities. |

### Annotation & Dimensions
| Tool | Description |
| :--- | :--- |
| `create_text` | Place single-line text with exact AutoCAD alignment (`left`, `center`, `middle`, `middle_center`, `top_center`, etc.). |
| `create_mtext` | Place multi-line formatted text with attachment anchoring and width bounds. |
| `create_dimension` | Draw an aligned linear dimension between two points. |

### In-Place Editing & Deletion
| Tool | Description |
| :--- | :--- |
| `move_entities` | Move entities in-place from a base point to a destination point. |
| `rotate_entities` | Rotate entities in-place around a base point by degrees. |
| `scale_entities` | Scale entities in-place from a base point by a scale factor. |
| `offset_entity` | Offset a polyline or curve inward/outward by distance. |
| `modify_polyline_points` | Update an existing polyline's vertices in-place. |
| `change_entity_color` | Change an entity's color by handle. |
| `delete_entities` | Delete specific entities by handle or index. |
| `delete_entities_by_handles` | Delete specific entities by handle (from `get_entities`). |
| `delete_entities_by_layer` | Delete all entities on a given layer. |
| `delete_entities_by_type` | Delete all entities of a given AutoCAD type (e.g., `AcDbCircle`). |
| `delete_all_entities` | Delete everything in the drawing (requires `confirm=true`). |
| `undo_last_operation` | Undo the last AutoCAD operation. |

### Layers, Units & Session
| Tool | Description |
| :--- | :--- |
| `create_layer` | Create a layer with a color (preserves existing layer color without overwriting). |
| `set_current_layer` | Set the active layer. |
| `set_drawing_units` | Configure drawing units (`feet`, `inches`, `meters`, `mm`, `cm`). |
| `zoom_extents` | Zoom the viewport to fit all drawn geometry. |
| `save_drawing` | Save the active drawing (Save, or Save As with `path`). |

### Query & Inspection
| Tool | Description |
| :--- | :--- |
| `get_drawing_info` | Get filename, entity count, current layer, and all layers. |
| `get_entities` | List entities with filtering by `layer`, `entity_type`, and `max_entities`. |
| `query_shape_properties` | Return exact area (sq ft & sq m), perimeter, centroid, and bounding box of closed shapes. |
| `get_design_workflow_guide` | Return the recommended step-by-step drafting strategy. |

### Raw Command & AutoLISP Bridge
| Tool | Description |
| :--- | :--- |
| `run_autocad_command` | Send raw AutoCAD commands or AutoLISP (cancels active prompts first and reports newly created entities). |
| `eval_lisp` | Evaluate an AutoLISP expression directly and return status/feedback. |

### Autonomous Planning & GFC Pipeline
| Tool | Description |
| :--- | :--- |
| `plan_and_design` | Universal architect planning tool for floor plans, structural layouts, and working/GFC drawings. |
| `design_floor_plan` | Autonomous multi-agent floor plan designer (Architect → Validator → Drafter → Inspector → Reviser). |
| `design_gfc_drawing` | Autonomous Good-for-Construction (GFC) floor plan generator from a natural-language brief. |
| `get_gfc_plan` | Generate a GFC plan specification (columns, shafts, staircase, setbacks, electrical, schedules) without drawing. |
| `get_spatial_plan` | Generate a spatial plan JSON (rooms, walls, doors, windows, furniture, labels, dimensions) without drawing. |
| `validate_plan` | Validate a spatial plan against building codes without drawing. |
| `revise_design` | Feed revision instructions back into the active design and re-run the pipeline. |
| `get_design_status` | Query current status and logs of the design orchestrator. |
| `get_room_templates` | Retrieve standard BHK room configs, furniture templates, and building code rules. |

---

## Standard Architectural Layers

Layers are auto-assigned by architectural tools and created on demand with `create_layer`:

| Layer | Default Color | Purpose |
| :--- | :--- | :--- |
| `WALLS` | `white` | Walls and partitions |
| `DOORS` | `green` | Door openings and swings |
| `WINDOWS` | `cyan` | Window openings |
| `FURNITURE` | `yellow` | Furniture and fixtures |
| `STRUCTURE` | `red` | RCC columns and structural grid |
| `HATCH` | `gray` | Wall and column material hatching |
| `PLUMBING` | `blue` | Plumbing fixtures and wet shafts |
| `SITE` | `yellow` | Site boundary and setbacks |
| `ELECTRICAL` | `magenta` | Electrical symbols and conduits |
| `ANNOTATION` | `white` | Text labels and schedules |
| `DIMENSIONS` | `green` | Dimension lines |
| `TITLE` | `white` | Sheet title block |
| `SECTION` | `red` | Section markers and cut lines |

---

## Recommended Agent Workflow

1. Call `get_design_workflow_guide()` and `get_drawing_info()` to inspect the active document and units.
2. Set units if needed (`set_drawing_units`).
3. Plan coordinates and rooms first, then draft using **`execute_batch`** (or `import_geometry_file` for large drawings) instead of issuing hundreds of individual calls or long raw AutoLISP scripts.
4. Use `join_and_trim_walls` / `cut_wall_opening` / `create_curved_wall` for clean wall geometry.
5. Verify with `get_entities` and `query_shape_properties`, and edit in place where needed.
6. Reserve `eval_lisp` and `run_autocad_command` as fallbacks for native AutoCAD commands not already covered by a dedicated tool.
7. Finish with `zoom_extents()` and `save_drawing()`.

---

## Running Tests

The unit test suite mocks AutoCAD COM so it runs anywhere (no live AutoCAD instance required):

```powershell
cd C:\autocad\autocad_mcp
python test_agentic.py
```

Current status: **20/20 unit tests passing**.

---

## Troubleshooting

- **COM error `-2147418111` ("Call was rejected by callee"):** AutoCAD is temporarily busy (regen, modal dialog, or active command prompt). Close any open AutoCAD dialog and retry.
- **No connection / `HAS_WIN32COM` is false:** Ensure you are on Windows, `pywin32` is installed in the Python environment configured for your MCP client, and AutoCAD is open before connecting.
- **LLM defaults to raw AutoLISP:** Instruct your agent/system prompt to prefer `execute_batch`, `join_and_trim_walls`, `create_curved_wall`, and `import_geometry_file`, and use `eval_lisp` only as a fallback.

---

## License

Add your preferred license (e.g., MIT) here before publishing.
