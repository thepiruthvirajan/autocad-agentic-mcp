# FITOUTCAD AI — Codebase Architecture Audit & Target System Blueprint

**Project Name:** FitoutCAD AI  
**Author:** Principal Software Architect & CAD Automation Team  
**Date:** November 15, 2026  
**Document Version:** 1.0.0  
**Status:** Phase 0 Architecture Audit (Pre-Refactoring Baseline)  

---

## 1. Executive Summary

This audit assesses the operational AutoCAD Agentic MCP server located at `C:\autocad\autocad_mcp\` and outlines the technical migration path to **FitoutCAD AI** — an AI-powered commercial interior fitout drafting, coordination, and documentation platform tailored for commercial contractors (offices, retail, medical/dental clinics, restaurants, and hospitality fitouts) in Queensland, Australia.

The existing system is **production-proven** in live AutoCAD 2026 under Windows Python 3.13 via Win32 COM automation, capable of drafting up to 683 CAD entities across 13 architectural layers in ~24 seconds. 

Our core architectural directive is: **Preserve all 33 existing working MCP tools without regression**, while layering modular commercial intelligence, universal constraint-based spatial packing, a central project data model, multi-drawing generators (demolition, partition, RCP, services, joinery, elevations), Australian Standards (AS 1428.1 / NCC) verification, and automated quantity takeoff (BOQ).

---

## 2. Existing Architecture Audit

### 2.1 Existing Architecture Diagram

```mermaid
flowchart TD
    subgraph ClientLayer["Client & Protocol Layer"]
        Claude["Claude Desktop / MCP Client"]
        Stdio["mcp.server.stdio (JSON-RPC)"]
    end

    subgraph ServerCore["AutoCAD Agentic Server (server.py)"]
        MCPServer["AutoCADAgenticServer (33 Tools Registered)"]
        DispatchTable["_dispatch_table (18 Primitive/Composite Handlers)"]
        BatchEngine["execute_batch (Suppressed Regen Engine)"]
    end

    subgraph AgentPipeline["Multi-Agent Orchestration (orchestrator.py)"]
        Orchestrator["DesignOrchestrator (Stateful Controller)"]
        Parser["Brief & GFC Parser (spatial_planner.py & gfc_parameters.py)"]
        Validator["Structural Validator (structural_validator.py)"]
        Drafter["Drafter Agent (drafter.py)"]
        Inspector["Inspector Agent (inspector.py)"]
        Reviser["Revision Agent (reviser.py)"]
    end

    subgraph DataAndKnowledge["Knowledge & Parameters Layer"]
        Knowledge["knowledge.py (NBC India/IRC, BHK Templates)"]
        GFCParams["gfc_parameters.py (GFC Defaults & Regex Parser)"]
    end

    subgraph COMLayer["AutoCAD COM Backend"]
        Win32COM["pywin32 (win32com.client / pythoncom)"]
        AutoCADApp["AutoCAD 2026 Process (acad.exe)"]
        ModelSpace["ActiveDocument.ModelSpace"]
    end

    Claude <--> Stdio
    Stdio <--> MCPServer
    MCPServer --> Orchestrator
    MCPServer --> DispatchTable
    DispatchTable --> BatchEngine
    Orchestrator --> Parser
    Parser --> Knowledge
    Parser --> GFCParams
    Orchestrator --> Validator
    Orchestrator --> Drafter
    Drafter --> BatchEngine
    BatchEngine --> Win32COM
    Win32COM --> AutoCADApp
    AutoCADApp --> ModelSpace
    ModelSpace -.->|get_entities read-back| Inspector
    Inspector -.-> Reviser
    Reviser -.-> Drafter
```

### 2.2 Repository Structure Report

```
C:\autocad\
├── .venv\                           # Virtual Environment (Python 3.13)
├── docs\                            # Engineering & Architecture Documentation
│   └── ARCHITECTURE_AUDIT.md        # This Document
└── autocad_mcp\                     # Core MCP Server Package
    ├── __init__.py                  # Package exports (Orchestrator, Server, Knowledge, etc.)
    ├── server.py                    # MCP stdio server, 33 tools, COM dispatch, batch engine
    ├── orchestrator.py              # Multi-agent controller (run, run_gfc, revise)
    ├── spatial_planner.py           # Natural language brief parsing & BHK percentage placement
    ├── drafter.py                   # Plan-to-batch operation translation (standard & GFC)
    ├── structural_validator.py      # Code rules validation (room sizes, corridors, spans)
    ├── inspector.py                 # Entity read-back inspection & discrepancy detection
    ├── reviser.py                   # Corrective batch ops generator
    ├── knowledge.py                 # Dimensional standards, furniture specs, BHK configs
    ├── gfc_parameters.py            # GFC parameter system, dataclass, regex overrides
    └── test_agentic.py              # 9 comprehensive unit & mock integration tests
```

### 2.3 Existing Module Dependency Map

```
server.py
 └── orchestrator.py
      ├── spatial_planner.py
      │    ├── knowledge.py
      │    └── gfc_parameters.py
      ├── structural_validator.py
      │    └── knowledge.py
      ├── drafter.py
      │    └── knowledge.py
      ├── inspector.py
      └── reviser.py
           ├── drafter.py
           └── knowledge.py
```

### 2.4 Existing 33 MCP Tools Inventory

| Category | Tool Name | Parameters / Purpose | Output / Return |
| :--- | :--- | :--- | :--- |
| **Autonomous Agents** | `design_gfc_drawing` | `brief` (str), `clear_first` (bool). End-to-end GFC drawing pipeline. | Full execution status, summary, logs. |
| | `design_floor_plan` | `brief` (str), `clear_first` (bool). Standard schematic multi-agent design. | Execution status, summary, inspection. |
| | `revise_design` | `feedback` (str). Appends textual revisions and re-runs pipeline. | Updated plan and revision logs. |
| **Inspection & Query** | `get_spatial_plan` | `brief` (str). Headless plan calculation without CAD execution. | JSON SpatialPlan. |
| | `get_gfc_plan` | `brief` (str). Headless GFC plan calculation. | JSON GFC SpatialPlan. |
| | `validate_plan` | `brief` (str). Runs Structural Validator against building codes. | `{passed, issues, stats}`. |
| | `get_design_status` | Status and trailing execution logs of Orchestrator. | `{status, has_plan, log}`. |
| | `get_drawing_info` | Connected AutoCAD document name, path, units, model space count. | `{connected, document_name, ...}`. |
| | `get_entities` | Filterable entity inspection (`max_entities`, `layer`, `entity_type`). | `{total_in_drawing, entities, count_by_layer}`. |
| | `get_room_templates` | Reference building codes, room minima, furniture sizes. | Template definitions dict. |
| | `get_design_workflow_guide` | Workflow guide instructions for LLM client. | Text guide. |
| **Batch Execution** | `execute_batch` | `operations` (list of `{tool, params}`). Atomic multi-operation runner. | `{total_ops, succeeded, failed, results}`. |
| **Architectural Composites** | `create_wall` | `start`, `end`, `thickness`, `layer`, `color`. Closed polyline wall with real thickness. | `{success, handle, type, thickness}`. |
| | `create_door` | `hinge_point`, `width`, `swing_angle`, `hinge_side_angle`, `layer`. Leaf + arc. | `{success, handles: [leaf, arc]}`. |
| | `create_window` | `start`, `end`, `layer`, `color`. Window frame representation. | `{success, handles}`. |
| | `create_furniture_symbol`| `center`, `width`, `depth`, `rotation`, `label`, `layer`. Rotated box + label. | `{success, handles, label}`. |
| | `create_hatch` | `x`, `y`, `w`, `h`, `pattern`, `scale`, `angle`, `layer`. Hatched rectangular polyline. | `{success, handle, native_hatch}`. |
| **Geometric Primitives** | `create_line` | `start`, `end`, `layer`, `color`, `lineweight`. Single line entity. | `{success, handle, type: AcDbLine}`. |
| | `create_polyline` | `points` (list of [x,y]), `closed`, `layer`, `color`, `lineweight`. LightWeightPolyline. | `{success, handle, type: AcDbPolyline}`. |
| | `create_rectangle` | `corner1`, `corner2`, `layer`, `color`, `lineweight`. Closed 4-point polyline. | `{success, handle, type: Rectangle}`. |
| | `create_circle` | `center`, `radius`, `layer`, `color`, `lineweight`. Native circle. | `{success, handle, type: AcDbCircle}`. |
| | `create_arc` | `center`, `radius`, `start_angle`, `end_angle`, `layer`, `color`. Native arc. | `{success, handle, type: AcDbArc}`. |
| **Annotation** | `create_text` | `position`, `text`, `height`, `layer`, `rotation`. Native AcDbText. | `{success, handle, type: AcDbText}`. |
| | `create_dimension` | `point1`, `point2`, `dim_line_point`, `layer`, `color`. Aligned linear dimension. | `{success, handle, measurement}`. |
| **Layer Management** | `create_layer` | `name`, `color` (name or ACI index), `description`. Idempotent layer creation. | `{success, name, color}`. |
| | `set_current_layer` | `name`. Switches active AutoCAD drawing layer. | `{success, current_layer}`. |
| **Drawing Management** | `delete_all_entities` | `confirm` (bool). Purges all entities in ModelSpace. | `{success, deleted_count}`. |
| | `delete_entities_by_handles` | `handles` (list of str). Deletes specific entities. | `{success, deleted_count, deleted}`. |
| | `delete_entities_by_layer` | `layer` (str). Purges all entities on specified layer. | `{success, deleted_count, layer}`. |
| | `delete_entities_by_type` | `entity_type` (str, e.g. AcDbCircle). Purges by ObjectName. | `{success, deleted_count, entity_type}`. |
| | `change_entity_color` | `handle`, `color`. Updates entity ACI color. | `{success, handle, color}`. |
| | `undo_last_operation` | Sends `_.UNDO 1` to AutoCAD document. | `{success}`. |
| | `zoom_extents` | Maximizes window and executes `ZoomExtents()` and `Regen()`. | `{success}`. |
| | `save_drawing` | `path` (optional). Executes `Save` or `SaveAs`. | `{success, path}`. |

### 2.5 Current Data-Flow Diagram

```mermaid
sequenceDiagram
    participant User as User / MCP Client
    participant Server as server.py
    participant Orch as orchestrator.py
    participant Planner as spatial_planner.py
    participant Validator as structural_validator.py
    participant Drafter as drafter.py
    participant AutoCAD as AutoCAD (ModelSpace)
    participant Inspector as inspector.py

    User->>Server: design_gfc_drawing(brief)
    Server->>Orch: run_gfc(brief)
    Orch->>Planner: create_gfc_plan(brief)
    Note over Planner: Parse brief, compute outer dimensions,<br/>tile rooms by percentage, place columns & shafts
    Planner-->>Orch: plan dict
    Orch->>Validator: validate_plan(plan)
    Validator-->>Orch: {passed: true/false, issues: [...]}
    Orch->>Server: delete_all_entities(confirm=True)
    Server->>AutoCAD: Purge ModelSpace
    Orch->>Drafter: gfc_plan_to_batch_ops(plan)
    Drafter-->>Orch: ops list (600+ operations)
    Orch->>Server: execute_batch(ops)
    Note over Server: Suppress view regen, iterate ops,<br/>dispatch COM primitives, single ZoomExtents
    Server->>AutoCAD: AddLine / AddPolyline / AddHatch / AddText
    Server-->>Orch: {total_ops, succeeded, failed}
    Orch->>Server: get_entities()
    Server->>AutoCAD: Read ModelSpace.Item(i)
    Server-->>Orch: entities list
    Orch->>Inspector: inspect_drawing(plan, entities)
    Inspector-->>Orch: {passed: true, issues: []}
    Orch->>Server: zoom_extents()
    Orch-->>Server: Complete Result Dict
    Server-->>User: JSON Response (Summary, Counts, Logs)
```

---

## 3. Reusable Components & Architectural Limitations

### 3.1 Reusable Components (Keep Intact)
1. **AutoCAD COM Dispatcher (`server.py`)**: Robust attachment via `win32com.client.Dispatch("AutoCAD.Application")`, handling ActiveDocument re-syncing and maximize window logic.
2. **Atomic Batch Execution Engine (`server.py`)**: `execute_batch` with `_suppress_regen = True` and terminal `ZoomExtents()` is high-performance (~24s for 683 entities) and must remain the core execution workhorse.
3. **Geometry Primitives (`create_line`, `create_polyline`, `create_rectangle`, `create_circle`, `create_arc`)**: Clean COM wrappers with floating-point coordinate safety and layer binding.
4. **Hatch Generator (`create_hatch`)**: Resilient closed polyline boundary fallback with native COM hatch attempt.
5. **Entity Query & Inspector Loop (`inspector.py`)**: Direct ModelSpace inspection verifying drawn entity types vs. expected elements.
6. **Self-Healing Revision Loop (`reviser.py`)**: Automated differential patch batch generator.
7. **Schedule Compilation Logic (`drafter.py`)**: Tabular data compilation for doors and windows.
8. **Layer Management System (`knowledge.py`)**: Standardized 13-layer schema with ACI color mapping.
9. **Parameter Extraction Infrastructure (`gfc_parameters.py`)**: Regex-based dimension, unit, and keyword parser.
10. **Regression Testing Harness (`test_agentic.py`)**: Mock AutoCAD server simulating COM behavior, allowing instantaneous local test runs without AutoCAD running.

### 3.2 Current Technical Limitations (Why Commercial Fitouts Cannot Run on Baseline Alone)
1. **Hardcoded Residential Typology**: Relies entirely on `1bhk`, `2bhk`, `3bhk`, `4bhk` dictionary templates. Cannot handle an open office with 20 workstations, a dental clinic operatory suite, a commercial kitchen, or a retail showroom.
2. **Rectangular Footprint Assumption**: All outer geometries are computed as $W \times D = \text{Area}$. Real commercial fitout spaces are constrained by existing tenancy lease boundaries (L-shaped, trapezoidal, core-surrounding).
3. **Absence of a Central Project Data Model**: Geometry exists only as transient Python dictionaries in `spatial_planner.py` before being converted directly into AutoCAD draw calls. There is no central object graph where "Desk 01" knows it sits in "Office 02" and links to "Electrical Circuit 04".
4. **Single-Drawing Top-Down Limitation**: Only generates a single combined ModelSpace drawing. Commercial fitouts require a multi-drawing package:
   - Existing Conditions Plan
   - Demolition Plan
   - Partition & Wall Types Plan
   - Reflected Ceiling Plan (RCP) & Lighting
   - Furniture & Equipment Plan
   - Power & Data Plan
   - Internal Elevations & Joinery Details
5. **No Existing Drawing Ingestion**: The system cannot import base-building architectural drawings (DWG/DXF/PDF) to identify retained perimeter walls, core columns, riser locations, or egress doors.
6. **No Bill of Quantities (BOQ) or Material Takeoff**: Entity counts are computed for inspection only, not as traceable construction quantities (linear meters of stud partitions, sqm of carpet tiles, linear meters of joinery, count of GPOs and data drops).
7. **Indian NBC / IRC Standards Only**: Building code clearances and dimensions are based on residential NBC India / IRC rather than Australian National Construction Code (NCC) and Australian Standards (AS 1428.1 Design for Access and Mobility).

---

## 4. Proposed Target Architecture: FitoutCAD AI

To transition to commercial interior fitout automation while preserving all existing tools, we adopt a **hexagonal / modular domain-driven architecture**:

```mermaid
flowchart TD
    subgraph InputLayer["Phase 1 & 2: Intelligence Ingestion"]
        NLBrief["Natural Language Commercial Brief"] --> ProjectUnderstand["Commercial Project Intelligence (commercial/)"]
        BaseCAD["Base Building Drawing (DWG / DXF / PDF)"] --> DrawingIntel["Existing Drawing Intelligence (drawing_intelligence/)"]
    end

    subgraph CoreDomain["Phase 3 & 4: Core Domain & Central Model"]
        ProjectUnderstand --> SpatialEngine["Commercial Spatial Planning Engine (spatial_engine/)"]
        DrawingIntel --> SpatialEngine
        SpatialEngine --> CentralModel["Central Project Data Model (core/project_model/)"]
        StandardsRegistry["Australian Standards & NCC Rules (standards/)"] -.-> SpatialEngine
        StandardsRegistry -.-> CentralModel
    end

    subgraph OutputGenerators["Phase 5, 7, 8: Specialized Engines"]
        CentralModel --> DrawingGens["Multi-Drawing Generation Engine (drawing_generators/)"]
        CentralModel --> QuantityEngine["Quantity Takeoff & BOQ (quantity_engine/)"]
        CentralModel --> Coordination["Drawing Coordination & Clash (coordination/)"]
    end

    subgraph ExecutionLayer["Phase 9 & 10: Execution & Delivery"]
        DrawingGens --> BatchAdapter["Batch Operation Adapter"]
        BatchAdapter --> ExistingMCP["Existing MCP Server & Batch Engine (autocad_mcp/server.py)"]
        ExistingMCP --> AutoCAD["AutoCAD 2026 Model & Paper Space"]
        QuantityEngine --> BOQExport["Excel / CSV / JSON BOQ"]
        AutoCAD --> PackageExport["Drawing Package (DWG / DXF / PDF)"]
    end
```

### 4.1 Target Folder Structure

```
C:\autocad\
├── docs\                                   # Living documentation
│   ├── ARCHITECTURE_AUDIT.md               # (Phase 0 Audit - This Document)
│   ├── ARCHITECTURE.md                     # System architecture specification
│   ├── API_REFERENCE.md                    # Public API & MCP tool specifications
│   ├── IMPLEMENTATION_STATUS.md            # Progress tracking against backlog
│   ├── TESTING.md                          # Testing protocols & benchmark definitions
│   └── KNOWN_LIMITATIONS.md                # System assumptions & boundaries
│
├── autocad_mcp\                            # PRESERVED: Baseline MCP Server
│   ├── __init__.py                         # Preserves all existing 33 tools & imports
│   ├── server.py                           # Legacy & Commercial tool registry
│   ├── orchestrator.py                     # Preserved residential orchestrator
│   ├── spatial_planner.py                  # Preserved 1BHK-4BHK spatial planner
│   ├── drafter.py                          # Preserved residential drafter
│   ├── structural_validator.py             # Preserved validator
│   ├── inspector.py                        # Preserved inspector
│   ├── reviser.py                          # Preserved reviser
│   ├── knowledge.py                        # Preserved residential knowledge base
│   ├── gfc_parameters.py                   # Preserved GFC parameter parser
│   └── test_agentic.py                     # Preserved residential regression test suite
│
├── commercial\                             # PHASE 1: Commercial Project Intelligence
│   ├── __init__.py
│   ├── project_understanding.py            # Natural-language brief parser for commercial fitouts
│   ├── project_schema.py                   # Pydantic schema for commercial requirements
│   ├── project_types\                      # Category specific defaults & zoning rules
│   │   ├── __init__.py
│   │   ├── office.py                       # Corporate / professional office
│   │   ├── restaurant.py                   # Dining room, commercial kitchen, bar
│   │   ├── cafe.py                         # Counter, customer seating, back of house
│   │   ├── retail.py                       # Sales floor, fitting rooms, stockroom
│   │   ├── dental_clinic.py                # Operatories, steri-room, reception, plant room
│   │   ├── medical_clinic.py               # Consulting rooms, treatment room, pathology
│   │   ├── salon.py                        # Styling stations, wash basins, treatment
│   │   └── gym.py                          # Workout floor, cardio, amenities, locker rooms
│   ├── room_catalog.py                     # Commercial space taxonomy & area guidelines
│   ├── equipment_catalog.py                # Commercial equipment footprint database
│   └── adjacency_rules.py                  # Matrix of required, preferred, and forbidden adjacencies
│
├── drawing_intelligence\                   # PHASE 2: Existing Drawing Intelligence
│   ├── __init__.py
│   ├── ingestion.py                        # File loader (DWG via COM / DXF via ezdxf / PDF vector)
│   ├── layer_discovery.py                  # Heuristic classification of existing base layers
│   ├── entity_classifier.py                # Classifies walls, openings, structural columns, boundaries
│   ├── tenancy_boundary.py                 # Extracts closed tenancy lease boundary polygon
│   ├── status_manager.py                   # Tags objects: Existing Retained, Demolish, New Proposed
│   └── report_generator.py                 # Generates existing conditions assessment report
│
├── spatial_engine\                         # PHASE 3: Universal Commercial Spatial Engine
│   ├── __init__.py
│   ├── constraint_solver.py                # Geometric space packer (procedural / polygon slicing)
│   ├── boundary_processor.py               # Handles irregular, L-shaped, and non-convex boundaries
│   ├── circulation_generator.py            # Primary and secondary accessible corridor network
│   ├── zoning_manager.py                   # Public, semi-private, private, back-of-house zoning
│   ├── furniture_packer.py                 # Commercial workstation, table, and joinery packing
│   └── candidate_evaluator.py              # Evaluates, scores, and ranks candidate spatial plans
│
├── core\                                   # PHASE 4: Central Project Data Model
│   ├── __init__.py
│   └── project_model\
│       ├── __init__.py
│       ├── base_object.py                  # FitoutObject: UUID, type, layer, material, status, revision
│       ├── geometry.py                     # 2D/3D Point, Segment, Polygon, Transform matrix
│       ├── tenancy.py                      # Tenancy boundary, gross internal area, net lettable area
│       ├── walls.py                        # PartitionWall, RetainedWall, GlassPartition, CurtainWall
│       ├── openings.py                     # CommercialDoor, GlazedSlider, Window, CavitySlider
│       ├── rooms.py                        # Space: category, boundary, required equipment, occupancy
│       ├── fixtures.py                     # FurnitureInstance, SanitaryFixture, CommercialJoinery
│       ├── services.py                     # ElectricalPoint, LightingFixture, PlumbingPoint, Grille
│       ├── project.py                      # FitoutProject aggregate root & revision tracker
│       └── serializers.py                  # JSON / Pydantic serialization & schema versioning
│
├── drawing_generators\                     # PHASE 5: Multi-Drawing Generation Engine
│   ├── __init__.py
│   ├── base_generator.py                   # Abstract base generator consuming Central Project Model
│   ├── architectural\
│   │   ├── __init__.py
│   │   ├── existing_conditions_plan.py     # Base building retained survey
│   │   ├── demolition_plan.py              # Walls/fixtures marked for strip-out (dashed/hatch)
│   │   ├── proposed_partition_plan.py      # Wall types: 64mm stud, 92mm acoustic, full height glass
│   │   ├── dimensioned_floor_plan.py       # Critical setting-out clearances & room tags
│   │   └── furniture_equipment_plan.py     # Workstations, task seating, loose furniture, joinery
│   ├── ceiling\
│   │   ├── __init__.py
│   │   └── reflected_ceiling_plan.py       # Ceiling grid (600x600, plasterboard margins, bulkheads)
│   ├── services\
│   │   ├── __init__.py
│   │   ├── electrical_power_data_plan.py   # GPOs, data drops, comms racks, floor boxes
│   │   ├── lighting_layout_plan.py         # Troffers, downlights, exit & emergency lighting
│   │   └── hydraulic_schematic_plan.py     # Water supply & waste connection points to base stacks
│   ├── interiors\
│   │   ├── __init__.py
│   │   ├── internal_elevations.py          # 2D projected elevations (reception desk, wet areas)
│   │   ├── finishes_plan.py                # Carpet tile, vinyl, timber floor transitions
│   │   └── joinery_details.py              # Detailed cabinetry section drawings
│   ├── schedules\
│   │   ├── __init__.py
│   │   ├── door_hardware_schedule.py       # Commercial door & lockset schedule
│   │   ├── finishes_schedule.py            # Paint, laminate, flooring material codes
│   │   └── sanitary_fixture_schedule.py    # DDA accessible basins, pans, tapware
│   └── documentation\
│       ├── __init__.py
│       ├── title_block.py                  # ISO A1 / A3 standard commercial title blocks
│       ├── drawing_legend.py               # Legend boxes for partition types, electrical symbols
│       └── sheet_manager.py                # ModelSpace vs PaperSpace layout coordination
│
├── standards\                              # PHASE 6: Australian Commercial Standards
│   ├── __init__.py
│   ├── jurisdiction.py                     # QLD / National jurisdictional settings
│   ├── standards_registry.py               # Rule registry with clause citations
│   ├── as1428_accessibility.py            # AS 1428.1 (corridor >= 1000/1200mm, door circulation, DDA)
│   ├── ncc_egress.py                       # NCC Part D egress travel distances & exit door widths
│   └── drawing_conventions.py              # AS 1100 Technical Drawing Conventions
│
├── quantity_engine\                        # PHASE 7: Quantity Takeoff & BOQ
│   ├── __init__.py
│   ├── estimator.py                        # Traceable takeoff calculator linked to geometry UUIDs
│   ├── categories.py                       # Demolition, Partitions, Doors, Ceilings, Finishes, Joinery
│   ├── wastage.py                          # Configurable material wastage factors (e.g. 10% carpet tiles)
│   └── boq_exporter.py                     # Generates Excel (.xlsx) / CSV / JSON commercial BOQ
│
├── coordination\                           # PHASE 8: Drawing Coordination & Validation
│   ├── __init__.py
│   ├── clash_detector.py                   # 2D geometric clash (door swing vs joinery, GPO vs basin)
│   ├── accessibility_checker.py            # Validates DDA turning circles (1540mm) & latch clearances
│   ├── service_checker.py                  # Checks wet fixtures within hydraulic connection distance
│   └── coordination_report.py              # Machine-readable and formatted clash summary
│
├── revision\                               # PHASE 9: Revision & Change Management
│   ├── __init__.py
│   ├── delta_tracker.py                    # Tracks object-level additions, modifications, deletions
│   ├── natural_language_reviser.py         # Parses incremental changes ("move reception counter 500mm")
│   └── revision_log.py                     # Generates Revision Table (Rev A, Rev B) with cloud markers
│
├── export\                                 # PHASE 10: Multi-Format Package Export
│   ├── __init__.py
│   ├── project_packager.py                 # Builds standard folder structure (drawings, exports, boq)
│   ├── dwg_exporter.py                     # Multi-drawing DWG batch export via AutoCAD COM
│   ├── dxf_exporter.py                     # Standalone DXF export via ezdxf
│   └── pdf_exporter.py                     # Batch Plot / Publish to multi-page PDF package
│
└── tests\                                  # Comprehensive Test Suite
    ├── test_commercial_understanding.py    # Phase 1 unit tests
    ├── test_drawing_intelligence.py        # Phase 2 unit tests
    ├── test_spatial_engine.py              # Phase 3 unit tests
    ├── test_central_model.py               # Phase 4 unit tests
    ├── test_drawing_generators.py          # Phase 5 unit tests
    ├── test_australian_standards.py        # Phase 6 unit tests
    ├── test_quantity_engine.py             # Phase 7 unit tests
    ├── test_coordination.py                # Phase 8 unit tests
    ├── test_revision_manager.py            # Phase 9 unit tests
    ├── test_export_package.py              # Phase 10 unit tests
    └── benchmarks\                         # 5 Pilot Benchmark Fitouts
        ├── test_a_restaurant.py            # 150 sqm Restaurant
        ├── test_b_corporate_office.py      # 250 sqm Corporate Office
        ├── test_c_retail_store.py          # 120 sqm Retail Store
        ├── test_d_dental_clinic.py         # 180 sqm Dental Clinic
        └── test_e_beauty_salon.py          # 100 sqm Beauty Salon
```

---

## 5. Migration & Backward Compatibility Strategy

### 5.1 Zero Regression Guarantee
1. **Preserved File Names and Module Paths**:
   - `autocad_mcp/server.py` remains the primary entrypoint for Claude Desktop and MCP runners.
   - All 33 existing tools (`design_gfc_drawing`, `design_floor_plan`, `execute_batch`, `create_wall`, etc.) remain registered with identical schemas.
   - Any client calling `design_floor_plan("3BHK 1200 sqft")` continues to invoke the existing residential pipeline without modification.
2. **Coexistence via Facade Pattern**:
   - When commercial commands or tools are invoked (e.g. `design_commercial_fitout`), the server routes to the new `commercial` and `spatial_engine` packages.
   - Drawing operations from the new commercial generators are compiled into standard `{tool: name, params: {...}}` operations and executed via the battle-tested `execute_batch` method in `server.py`.
3. **Dual-Mode Unit Testing**:
   - `test_agentic.py` runs as part of the CI test suite alongside all new commercial tests in `tests/`.

---

## 6. Comprehensive Technical Dependency Map

```mermaid
graph TD
    subgraph ExternalLibs["External Dependencies"]
        Pydantic["pydantic >= 2.0 (Typed Data Models)"]
        Shapely["shapely >= 2.0 (Polygon & Geometric Ops)"]
        Ezdxf["ezdxf >= 1.3 (DXF Parsing & Generation)"]
        PyPDF["pypdf / pdfplumber (PDF Vector Ingestion)"]
        OpenPyXL["openpyxl (Excel BOQ Generation)"]
        PyWin32["pywin32 (AutoCAD COM Automation)"]
        Pytest["pytest (Unit & Benchmark Testing)"]
    end

    subgraph InternalPackages["Internal Modular Structure"]
        Commercial["commercial/ (Project Intelligence)"]
        DrawingIntel["drawing_intelligence/ (Existing Drawings)"]
        SpatialEngine["spatial_engine/ (Spatial Layout Solver)"]
        CentralModel["core/project_model/ (Central Data Model)"]
        DrawingGens["drawing_generators/ (Multi-Drawing Engine)"]
        Standards["standards/ (AS 1428 / NCC Validation)"]
        Quantities["quantity_engine/ (BOQ & Material Takeoff)"]
        Coordination["coordination/ (Clash & Compliance)"]
        Revision["revision/ (Incremental Change Management)"]
        Export["export/ (DWG, DXF, PDF Packager)"]
        BaselineServer["autocad_mcp/server.py (33 MCP Tools)"]
    end

    Commercial --> CentralModel
    DrawingIntel --> CentralModel
    SpatialEngine --> CentralModel
    Standards --> SpatialEngine
    Standards --> Coordination
    CentralModel --> DrawingGens
    CentralModel --> Quantities
    CentralModel --> Coordination
    CentralModel --> Revision
    DrawingGens --> BaselineServer
    Revision --> BaselineServer
    BaselineServer --> PyWin32
    CentralModel --> Pydantic
    SpatialEngine --> Shapely
    DrawingIntel --> Ezdxf
    DrawingIntel --> PyPDF
    Quantities --> OpenPyXL
    Export --> Ezdxf
    Export --> BaselineServer
```

---

## 7. Technical Risks & Mitigation Strategies

| Risk | Impact | Probability | Mitigation Strategy |
| :--- | :--- | :--- | :--- |
| **1. AutoCAD COM Process Spawning / Hanging** | High | Medium | Use the proven single-instance attachment pattern with `GetActiveObject` fallback to `Dispatch`, timeout wrappers on COM calls, and active document re-syncing. |
| **2. Non-Convex Spatial Packing Failures** | High | High | Rather than relying on a single solver, use a fallback hierarchy: (1) Graph-based corridor spine subdivision, (2) Shapely polygon slicing, (3) Greedy heuristic room allocation. Never return empty geometry; flag unplaced rooms explicitly. |
| **3. Complex DWG Conversion Inaccuracies** | High | Medium | DWG files must be opened directly through AutoCAD COM (`app.Documents.Open()`) to extract true native entity coordinates rather than relying on brittle third-party reverse-engineered DWG readers. Use `ezdxf` for DXF only. |
| **4. Regulatory Misrepresentation (AS 1428 / NCC)** | Critical | Low | Hardcode clear non-compliance disclaimers. Every automated check must cite its exact clause (e.g. `AS 1428.1 Clause 13.3: Minimum clear corridor width 1000mm`). Label all outputs as "Preliminary Fitout Documentation — Pending Final Certifier Review". |
| **5. ModelSpace vs. PaperSpace Clutter** | Medium | Medium | In AutoCAD ModelSpace, separate multi-drawing deliverables with deterministic coordinate offsets (e.g., Demolition Plan at $(0, 0)$, Proposed Plan at $(X + 40m, 0)$, RCP at $(X + 80m, 0)$) and set up corresponding PaperSpace Viewports configured to standard metric scales (1:50, 1:100). |

---

## 8. Phased Implementation Backlog

- [ ] **Phase 0: Codebase Audit & Architecture Design** *(Current Milestone)*
  - [x] Full codebase inspection & 33 tool inventory.
  - [x] Reusable component audit & technical risk analysis.
  - [x] Target architecture specification & dependency mapping (`docs/ARCHITECTURE_AUDIT.md`).
- [ ] **Phase 1: Commercial Project Intelligence Engine**
  - [ ] Implement `commercial/project_schema.py` (Pydantic data models for briefs).
  - [ ] Implement `commercial/project_understanding.py` (natural-language brief extractor).
  - [ ] Implement commercial category libraries (`office.py`, `restaurant.py`, `dental_clinic.py`, etc.).
  - [ ] Implement room & equipment catalogs with clearance envelopes.
- [ ] **Phase 2: Existing Drawing Intelligence**
  - [ ] Ingest DXF (via `ezdxf`) and DWG (via AutoCAD COM).
  - [ ] Extract tenancy lease boundary polygon and structural columns.
  - [ ] Classify walls into Existing Retained vs. Demolished.
- [ ] **Phase 3: Universal Commercial Spatial Planning Engine**
  - [ ] Implement polygon boundary processor with Shapely.
  - [ ] Implement circulation spine and corridor network generator (AS 1428 compliance).
  - [ ] Implement commercial space packing with adjacency graph optimization.
- [ ] **Phase 4: Central Project Data Model**
  - [ ] Build typed object graph: `FitoutProject`, `Space`, `PartitionWall`, `CommercialDoor`, `FurnitureInstance`.
  - [ ] Maintain stable UUIDs across revisions and multi-drawing projections.
- [ ] **Phase 5: Multi-Drawing Generation Engine**
  - [ ] Implement Demolition Plan generator.
  - [ ] Implement Proposed Partition Plan generator.
  - [ ] Implement Furniture & Equipment Plan generator.
  - [ ] Implement Reflected Ceiling Plan (RCP) generator.
  - [ ] Implement Power & Data Plan generator.
  - [ ] Implement Internal Elevations generator.
- [ ] **Phase 6: Australian Commercial Standards & DDA Validation**
  - [ ] AS 1428.1 accessibility rules (1540mm wheelchair turning circles, latch clearances).
  - [ ] NCC egress and exit door clearance validation.
- [ ] **Phase 7: Quantity Takeoff & BOQ Engine**
  - [ ] Geometric quantity calculator (stud partition linear meters, ceiling sqm, doors, fittings).
  - [ ] Excel/JSON BOQ exporter with customizable waste factors.
- [ ] **Phase 8: Drawing Coordination & Validation**
  - [ ] 2D clash detection (door swings vs cabinetry, wet fixtures vs plumbing risers).
- [ ] **Phase 9: Revision & Change Management**
  - [ ] Natural language incremental revision handler with differential batch execution.
- [ ] **Phase 10: Professional Package Export & Pilot Testing**
  - [ ] Multi-sheet DWG/DXF/PDF export with professional title blocks.
  - [ ] Run 5 commercial pilot benchmarks (Office, Restaurant, Retail, Dental, Salon).

---

## 9. First Five Implementation Tasks

Ordered by technical dependency and foundational business value:

### Task 1: Project Skeleton & Dependency Setup
- **Objective:** Create the new modular folder structure (`commercial/`, `core/`, `spatial_engine/`, `drawing_generators/`, `standards/`, `quantity_engine/`, `coordination/`, `revision/`, `export/`, `tests/`) and install required foundation dependencies (`pydantic`, `shapely`, `ezdxf`, `openpyxl`).
- **Dependency:** None.
- **Verification:** Import tests verify no disruption to existing `autocad_mcp` package.

### Task 2: Commercial Project Schema & Understanding Engine (`commercial/`)
- **Objective:** Build `project_schema.py` and `project_understanding.py` to parse commercial briefs into structured, typed requirements (space requirements, occupancies, categories, equipment needs).
- **Dependency:** Task 1.
- **Verification:** Unit tests verifying accurate extraction from complex briefs across the 5 target categories (office, restaurant, retail, dental clinic, salon).

### Task 3: Central Project Data Model (`core/project_model/`)
- **Objective:** Implement the central Pydantic object graph representing tenancies, walls, openings, rooms, furniture, and services with persistent UUIDs and spatial coordinates.
- **Dependency:** Task 2.
- **Verification:** Serialization and round-trip validation tests.

### Task 4: Commercial Spatial Planning Engine (`spatial_engine/`)
- **Objective:** Build the constraint-based spatial packer that takes commercial project requirements and an arbitrary boundary polygon, generating valid room layouts with circulation corridors.
- **Dependency:** Tasks 2 and 3.
- **Verification:** Geometric validity tests with Shapely ensuring non-overlapping rooms, corridor connectivity, and adjacency satisfaction.

### Task 5: Commercial Partition & Furniture Drawing Generators (`drawing_generators/`)
- **Objective:** Connect the Central Project Model to AutoCAD's `execute_batch` by creating the `proposed_partition_plan.py` and `furniture_equipment_plan.py` generators.
- **Dependency:** Tasks 3 and 4.
- **Verification:** Automated generation of a real commercial office fitout in AutoCAD 2026, confirmed via `get_entities()`.

---

## 10. Conclusion & Next Action

The existing AutoCAD Agentic MCP server provides a high-speed, reliable drafting foundation. The proposed FitoutCAD AI architecture elevates this foundation into an enterprise-grade commercial fitout drafting and documentation platform.

**Awaiting approval to begin Task 1 (Project Skeleton & Dependency Setup).**
