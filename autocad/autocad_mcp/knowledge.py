"""
knowledge.py — Building codes, furniture templates, layout templates, and
door/window rules for the AutoCAD Agentic Floor Plan System.

All dimensions are in **feet** (the standard unit for Indian architectural
drawings). Every layout template defines rooms as percentage-based coordinates
so they scale to any total area.
"""

# ─────────────────────────────────────────────────────────────────────────────
# Building Codes  (IRC / NBC India baseline)
# ─────────────────────────────────────────────────────────────────────────────
BUILDING_CODES = {
    "min_room_sizes": {
        "master_bedroom": {"min_width": 10, "min_depth": 10, "min_area": 120},
        "bedroom":        {"min_width": 9,  "min_depth": 9.5,"min_area": 95},
        "living_room":    {"min_width": 12, "min_depth": 10, "min_area": 150},
        "kitchen":        {"min_width": 6,  "min_depth": 7,  "min_area": 50},
        "bathroom":       {"min_width": 4,  "min_depth": 5,  "min_area": 25},
        "toilet":         {"min_width": 3,  "min_depth": 4,  "min_area": 12},
        "dining":         {"min_width": 9,  "min_depth": 9,  "min_area": 80},
        "corridor":       {"min_width": 3.5},
        "staircase":      {"min_width": 3,  "min_depth": 6},
        "balcony":        {"min_width": 3,  "min_depth": 4,  "min_area": 15},
        "utility":        {"min_width": 3,  "min_depth": 4,  "min_area": 15},
        "store":          {"min_width": 3,  "min_depth": 3,  "min_area": 12},
        "dressing":       {"min_width": 4,  "min_depth": 4,  "min_area": 20},
        "pooja":          {"min_width": 3,  "min_depth": 3,  "min_area": 9},
        "study":          {"min_width": 7,  "min_depth": 7,  "min_area": 50},
        "foyer":          {"min_width": 4,  "min_depth": 4,  "min_area": 16},
    },
    "wall_thickness": {
        "exterior":  0.75,     # 9 inches
        "interior":  0.375,    # 4.5 inches
        "partition": 0.25,     # 3 inches
    },
    "door_sizes": {            # gap width in feet
        "main":      3.5,
        "bedroom":   3.0,
        "bathroom":  2.5,
        "balcony":   5.0,
        "kitchen":   3.0,
        "standard":  3.0,
        "arch":      0,        # computed dynamically (~80 % of wall)
        "utility":   2.5,
    },
    "window_sizes": {          # opening width in feet
        "living_room":    5.0,
        "master_bedroom": 4.5,
        "bedroom":        4.0,
        "kitchen":        3.5,
        "dining":         4.0,
        "bathroom":       2.0,
        "balcony":        5.0,
        "default":        3.5,
    },
    "clearances": {
        "door_swing":        3.0,
        "furniture_passage": 2.5,
        "min_corridor":      3.5,
        "door_from_corner":  0.5,
    },
}

# ─────────────────────────────────────────────────────────────────────────────
# Furniture Templates — per room type
# placement hints: center_back, left_wall, right_wall, center, front_left, …
# ─────────────────────────────────────────────────────────────────────────────
FURNITURE_TEMPLATES = {
    "master_bedroom": [
        {"label": "King Bed",    "w": 6.5, "d": 6.67, "placement": "center_back"},
        {"label": "Wardrobe",    "w": 6.0, "d": 2.0,  "placement": "left_wall"},
        {"label": "Side Table",  "w": 1.5, "d": 1.5,  "placement": "right_of_bed"},
        {"label": "Side Table",  "w": 1.5, "d": 1.5,  "placement": "left_of_bed"},
    ],
    "bedroom": [
        {"label": "Queen Bed",   "w": 5.0, "d": 6.67, "placement": "center_back"},
        {"label": "Wardrobe",    "w": 5.0, "d": 2.0,  "placement": "left_wall"},
        {"label": "Study Desk",  "w": 3.5, "d": 1.5,  "placement": "right_wall"},
    ],
    "living_room": [
        {"label": "Sofa (3-seat)","w": 7.0, "d": 3.0,  "placement": "center_back"},
        {"label": "Coffee Table", "w": 3.5, "d": 2.0,  "placement": "center"},
        {"label": "TV Unit",      "w": 5.0, "d": 1.5,  "placement": "center_front"},
    ],
    "dining": [
        {"label": "Dining Table", "w": 5.0, "d": 3.5,  "placement": "center"},
    ],
    "kitchen": [
        {"label": "Counter (L)",  "w": 2.0, "d": 7.0,  "placement": "left_wall"},
        {"label": "Counter",      "w": 5.0, "d": 2.0,  "placement": "back_wall"},
        {"label": "Fridge",       "w": 2.5, "d": 2.5,  "placement": "right_back"},
    ],
    "bathroom": [
        {"label": "WC",           "w": 1.5, "d": 2.5,  "placement": "back_left"},
        {"label": "Shower",       "w": 3.0, "d": 3.0,  "placement": "back_right"},
        {"label": "Basin",        "w": 2.0, "d": 1.5,  "placement": "front_right"},
    ],
    "study": [
        {"label": "Desk",         "w": 5.0, "d": 2.5,  "placement": "center_back"},
        {"label": "Bookshelf",    "w": 4.0, "d": 1.0,  "placement": "left_wall"},
    ],
    "pooja": [
        {"label": "Pooja Unit",   "w": 2.5, "d": 1.5,  "placement": "center_back"},
    ],
}

# ─────────────────────────────────────────────────────────────────────────────
# BHK configurations — what rooms a given apartment type contains
# ─────────────────────────────────────────────────────────────────────────────
BHK_ROOM_CONFIGS = {
    1: {
        "base_rooms": [
            "living_room", "kitchen", "bedroom", "bathroom", "balcony",
        ],
        "default_area": 550,
    },
    2: {
        "base_rooms": [
            "living_room", "dining", "kitchen", "master_bedroom", "bedroom",
            "master_bath", "common_bath", "balcony", "corridor", "utility",
        ],
        "default_area": 1000,
    },
    3: {
        "base_rooms": [
            "living_room", "dining", "kitchen", "utility",
            "master_bedroom", "master_bath", "dressing",
            "bedroom_2", "bath_2", "store",
            "bedroom_3", "common_bath", "balcony", "corridor",
        ],
        "default_area": 1200,
    },
    4: {
        "base_rooms": [
            "living_room", "dining", "kitchen", "utility",
            "master_bedroom", "master_bath", "dressing",
            "bedroom_2", "bath_2",
            "bedroom_3", "bath_3",
            "bedroom_4", "common_bath",
            "balcony", "corridor", "study",
        ],
        "default_area": 1800,
    },
    5: {
        "base_rooms": [
            "living_room", "dining", "kitchen", "utility",
            "master_bedroom", "master_bath", "dressing",
            "bedroom_2", "bath_2",
            "bedroom_3", "bath_3",
            "bedroom_4", "bedroom_5", "common_bath",
            "balcony", "corridor", "study", "pooja",
        ],
        "default_area": 2500,
    },
    0: {
        "base_rooms": ["living_room", "kitchen", "bathroom", "balcony"],
        "default_area": 450,
    },
}

# ─────────────────────────────────────────────────────────────────────────────
# Layout Templates — percentage-based room positions for each BHK type
#
# Coordinates: (0,0) is front-left.  x → right,  y → back.
# x_pct / y_pct = bottom-left corner of the room as a fraction of outer dims.
# w_pct / d_pct = room width / depth as a fraction of outer dims.
#
# The rooms are designed to TILE the full rectangle with zero gaps / overlaps.
# ─────────────────────────────────────────────────────────────────────────────
LAYOUT_TEMPLATES = {
    # ─────────────────────── 1 BHK ────────────────────────────────
    "1bhk": {
        "aspect_ratio": 1.20,   # width / depth
        "rooms": [
            # Public
            {"name": "living_room", "label": "Living Room", "type": "living_room",
             "x": 0.00, "y": 0.00, "w": 0.60, "d": 0.52},
            {"name": "kitchen", "label": "Kitchen", "type": "kitchen",
             "x": 0.60, "y": 0.00, "w": 0.40, "d": 0.52},
            # Private
            {"name": "bedroom", "label": "Bedroom", "type": "bedroom",
             "x": 0.00, "y": 0.52, "w": 0.60, "d": 0.48},
            {"name": "bathroom", "label": "Bathroom", "type": "bathroom",
             "x": 0.60, "y": 0.52, "w": 0.20, "d": 0.48},
            {"name": "balcony", "label": "Balcony", "type": "balcony",
             "x": 0.80, "y": 0.52, "w": 0.20, "d": 0.48},
        ],
        "doors": [
            {"room": "living_room",  "access_from": "__exterior__", "wall": "bottom", "type": "main"},
            {"room": "kitchen",      "access_from": "living_room",  "type": "arch"},
            {"room": "bedroom",      "access_from": "living_room",  "type": "bedroom"},
            {"room": "bathroom",     "access_from": "living_room",  "type": "bathroom"},
            {"room": "balcony",      "access_from": "kitchen",      "type": "balcony"},
        ],
        "windows": [
            {"room": "living_room", "wall": "bottom"},
            {"room": "kitchen",     "wall": "right"},
            {"room": "bedroom",     "wall": "left"},
            {"room": "bedroom",     "wall": "top"},
            {"room": "balcony",     "wall": "top"},
        ],
    },

    # ─────────────────────── 2 BHK ────────────────────────────────
    "2bhk": {
        "aspect_ratio": 1.25,
        "rooms": [
            # Public
            {"name": "living_room", "label": "Living Room", "type": "living_room",
             "x": 0.00, "y": 0.00, "w": 0.45, "d": 0.36},
            {"name": "dining", "label": "Dining", "type": "dining",
             "x": 0.45, "y": 0.00, "w": 0.27, "d": 0.36},
            {"name": "kitchen", "label": "Kitchen", "type": "kitchen",
             "x": 0.72, "y": 0.00, "w": 0.28, "d": 0.36},
            # Corridor
            {"name": "corridor", "label": "Corridor", "type": "corridor",
             "x": 0.00, "y": 0.36, "w": 1.00, "d": 0.14},
            # Private
            {"name": "master_bedroom", "label": "Master Bedroom", "type": "master_bedroom",
             "x": 0.00, "y": 0.50, "w": 0.38, "d": 0.36},
            {"name": "master_bath", "label": "M. Bath", "type": "bathroom",
             "x": 0.00, "y": 0.86, "w": 0.18, "d": 0.14},
            {"name": "utility", "label": "Utility", "type": "utility",
             "x": 0.18, "y": 0.86, "w": 0.20, "d": 0.14},
            {"name": "bedroom_2", "label": "Bedroom 2", "type": "bedroom",
             "x": 0.38, "y": 0.50, "w": 0.35, "d": 0.50},
            {"name": "common_bath", "label": "Common Bath", "type": "bathroom",
             "x": 0.73, "y": 0.50, "w": 0.14, "d": 0.24},
            {"name": "store", "label": "Store", "type": "store",
             "x": 0.87, "y": 0.50, "w": 0.13, "d": 0.24},
            {"name": "balcony", "label": "Balcony", "type": "balcony",
             "x": 0.73, "y": 0.74, "w": 0.27, "d": 0.26},
        ],
        "doors": [
            {"room": "living_room",     "access_from": "__exterior__", "wall": "bottom", "type": "main"},
            {"room": "dining",          "access_from": "living_room",  "type": "arch"},
            {"room": "kitchen",         "access_from": "dining",       "type": "standard"},
            {"room": "living_room",     "access_from": "corridor",     "type": "arch"},
            {"room": "master_bedroom",  "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_2",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "common_bath",     "access_from": "corridor",     "type": "bathroom"},
            {"room": "master_bath",     "access_from": "master_bedroom","type": "bathroom"},
            {"room": "balcony",         "access_from": "bedroom_2",    "type": "balcony"},
        ],
        "windows": [
            {"room": "living_room",     "wall": "bottom"},
            {"room": "dining",          "wall": "bottom"},
            {"room": "kitchen",         "wall": "right"},
            {"room": "master_bedroom",  "wall": "left"},
            {"room": "bedroom_2",       "wall": "top"},
        ],
    },

    # ─────────────────────── 3 BHK ────────────────────────────────
    "3bhk": {
        "aspect_ratio": 1.33,
        "rooms": [
            # ── Public zone (front, y = 0 … 0.32) ──────────────────
            {"name": "living_room", "label": "Living Room", "type": "living_room",
             "x": 0.00, "y": 0.00, "w": 0.42, "d": 0.32},
            {"name": "dining", "label": "Dining", "type": "dining",
             "x": 0.42, "y": 0.00, "w": 0.23, "d": 0.32},
            {"name": "kitchen", "label": "Kitchen", "type": "kitchen",
             "x": 0.65, "y": 0.00, "w": 0.22, "d": 0.32},
            {"name": "utility", "label": "Utility", "type": "utility",
             "x": 0.87, "y": 0.00, "w": 0.13, "d": 0.32},

            # ── Corridor (y = 0.32 … 0.45) ─────────────────────────
            {"name": "corridor", "label": "Corridor", "type": "corridor",
             "x": 0.00, "y": 0.32, "w": 1.00, "d": 0.13},

            # ── Private zone (back, y = 0.45 … 1.0) ───────────────
            # Master suite
            {"name": "master_bedroom", "label": "Master Bedroom", "type": "master_bedroom",
             "x": 0.00, "y": 0.45, "w": 0.32, "d": 0.32},
            {"name": "master_bath", "label": "M. Bath", "type": "bathroom",
             "x": 0.00, "y": 0.77, "w": 0.16, "d": 0.23},
            {"name": "dressing", "label": "Dressing", "type": "dressing",
             "x": 0.16, "y": 0.77, "w": 0.16, "d": 0.23},
            # Bedroom 2 suite
            {"name": "bedroom_2", "label": "Bedroom 2", "type": "bedroom",
             "x": 0.32, "y": 0.45, "w": 0.28, "d": 0.32},
            {"name": "bath_2", "label": "Bath 2", "type": "bathroom",
             "x": 0.32, "y": 0.77, "w": 0.14, "d": 0.23},
            {"name": "store", "label": "Store Room", "type": "store",
             "x": 0.46, "y": 0.77, "w": 0.14, "d": 0.23},
            # Bedroom 3 (tall, reaches back wall)
            {"name": "bedroom_3", "label": "Bedroom 3", "type": "bedroom",
             "x": 0.60, "y": 0.45, "w": 0.27, "d": 0.55},
            # Service column (right side)
            {"name": "common_bath", "label": "Common Bath", "type": "bathroom",
             "x": 0.87, "y": 0.45, "w": 0.13, "d": 0.27},
            {"name": "balcony", "label": "Balcony", "type": "balcony",
             "x": 0.87, "y": 0.72, "w": 0.13, "d": 0.28},
        ],
        "doors": [
            {"room": "living_room",     "access_from": "__exterior__", "wall": "bottom", "type": "main"},
            {"room": "dining",          "access_from": "living_room",  "type": "arch"},
            {"room": "kitchen",         "access_from": "dining",       "type": "standard"},
            {"room": "utility",         "access_from": "kitchen",      "type": "utility"},
            {"room": "living_room",     "access_from": "corridor",     "type": "arch"},
            {"room": "master_bedroom",  "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_2",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_3",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "common_bath",     "access_from": "corridor",     "type": "bathroom"},
            {"room": "master_bath",     "access_from": "master_bedroom","type": "bathroom"},
            {"room": "dressing",        "access_from": "master_bedroom","type": "standard"},
            {"room": "bath_2",          "access_from": "bedroom_2",    "type": "bathroom"},
            {"room": "store",           "access_from": "bedroom_2",    "type": "standard"},
            {"room": "balcony",         "access_from": "bedroom_3",    "type": "balcony"},
        ],
        "windows": [
            {"room": "living_room",     "wall": "bottom"},
            {"room": "dining",          "wall": "bottom"},
            {"room": "kitchen",         "wall": "bottom"},
            {"room": "master_bedroom",  "wall": "left"},
            {"room": "bedroom_3",       "wall": "top"},
            {"room": "balcony",         "wall": "right"},
        ],
    },

    # ─────────────────────── 4 BHK ────────────────────────────────
    "4bhk": {
        "aspect_ratio": 1.40,
        "rooms": [
            # Public
            {"name": "living_room", "label": "Living Room", "type": "living_room",
             "x": 0.00, "y": 0.00, "w": 0.35, "d": 0.30},
            {"name": "dining", "label": "Dining", "type": "dining",
             "x": 0.35, "y": 0.00, "w": 0.20, "d": 0.30},
            {"name": "kitchen", "label": "Kitchen", "type": "kitchen",
             "x": 0.55, "y": 0.00, "w": 0.20, "d": 0.30},
            {"name": "utility", "label": "Utility", "type": "utility",
             "x": 0.75, "y": 0.00, "w": 0.10, "d": 0.30},
            {"name": "study", "label": "Study", "type": "study",
             "x": 0.85, "y": 0.00, "w": 0.15, "d": 0.30},
            # Corridor
            {"name": "corridor", "label": "Corridor", "type": "corridor",
             "x": 0.00, "y": 0.30, "w": 1.00, "d": 0.10},
            # Private
            {"name": "master_bedroom", "label": "Master Bedroom", "type": "master_bedroom",
             "x": 0.00, "y": 0.40, "w": 0.28, "d": 0.35},
            {"name": "master_bath", "label": "M. Bath", "type": "bathroom",
             "x": 0.00, "y": 0.75, "w": 0.14, "d": 0.25},
            {"name": "dressing", "label": "Dressing", "type": "dressing",
             "x": 0.14, "y": 0.75, "w": 0.14, "d": 0.25},
            {"name": "bedroom_2", "label": "Bedroom 2", "type": "bedroom",
             "x": 0.28, "y": 0.40, "w": 0.22, "d": 0.35},
            {"name": "bath_2", "label": "Bath 2", "type": "bathroom",
             "x": 0.28, "y": 0.75, "w": 0.12, "d": 0.25},
            {"name": "store", "label": "Store", "type": "store",
             "x": 0.40, "y": 0.75, "w": 0.10, "d": 0.25},
            {"name": "bedroom_3", "label": "Bedroom 3", "type": "bedroom",
             "x": 0.50, "y": 0.40, "w": 0.22, "d": 0.60},
            {"name": "bath_3", "label": "Bath 3", "type": "bathroom",
             "x": 0.72, "y": 0.40, "w": 0.12, "d": 0.25},
            {"name": "bedroom_4", "label": "Bedroom 4", "type": "bedroom",
             "x": 0.72, "y": 0.65, "w": 0.28, "d": 0.35},
            {"name": "common_bath", "label": "Common Bath", "type": "bathroom",
             "x": 0.84, "y": 0.40, "w": 0.16, "d": 0.25},
            {"name": "balcony", "label": "Balcony", "type": "balcony",
             "x": 0.00, "y": 0.00, "w": 0.00, "d": 0.00},  # placeholder
        ],
        "doors": [
            {"room": "living_room",     "access_from": "__exterior__", "wall": "bottom", "type": "main"},
            {"room": "dining",          "access_from": "living_room",  "type": "arch"},
            {"room": "kitchen",         "access_from": "dining",       "type": "standard"},
            {"room": "utility",         "access_from": "kitchen",      "type": "utility"},
            {"room": "study",           "access_from": "corridor",     "type": "standard"},
            {"room": "living_room",     "access_from": "corridor",     "type": "arch"},
            {"room": "master_bedroom",  "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_2",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_3",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_4",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "common_bath",     "access_from": "corridor",     "type": "bathroom"},
            {"room": "master_bath",     "access_from": "master_bedroom","type": "bathroom"},
            {"room": "dressing",        "access_from": "master_bedroom","type": "standard"},
            {"room": "bath_2",          "access_from": "bedroom_2",    "type": "bathroom"},
            {"room": "bath_3",          "access_from": "bedroom_3",    "type": "bathroom"},
        ],
        "windows": [
            {"room": "living_room",     "wall": "bottom"},
            {"room": "dining",          "wall": "bottom"},
            {"room": "kitchen",         "wall": "bottom"},
            {"room": "master_bedroom",  "wall": "left"},
            {"room": "bedroom_3",       "wall": "top"},
            {"room": "bedroom_4",       "wall": "right"},
            {"room": "study",           "wall": "right"},
        ],
    },

    # ─────────────────────── Studio / 1RK ─────────────────────────
    "studio": {
        "aspect_ratio": 1.15,
        "rooms": [
            {"name": "living_room", "label": "Studio Living/Bed", "type": "living_room",
             "x": 0.00, "y": 0.00, "w": 0.65, "d": 0.65},
            {"name": "kitchen", "label": "Kitchenette", "type": "kitchen",
             "x": 0.65, "y": 0.00, "w": 0.35, "d": 0.50},
            {"name": "bathroom", "label": "Bath", "type": "bathroom",
             "x": 0.65, "y": 0.50, "w": 0.35, "d": 0.50},
            {"name": "balcony", "label": "Balcony", "type": "balcony",
             "x": 0.00, "y": 0.65, "w": 0.65, "d": 0.35},
        ],
        "doors": [
            {"room": "living_room", "access_from": "__exterior__", "wall": "bottom", "type": "main"},
            {"room": "kitchen",     "access_from": "living_room",  "type": "arch"},
            {"room": "bathroom",    "access_from": "living_room",  "type": "bathroom"},
            {"room": "balcony",     "access_from": "living_room",  "type": "balcony"},
        ],
        "windows": [
            {"room": "living_room", "wall": "bottom"},
            {"room": "kitchen",     "wall": "right"},
            {"room": "bathroom",    "wall": "right"},
            {"room": "balcony",     "wall": "top"},
        ],
    },

    # ─────────────────────── 5 BHK ────────────────────────────────
    "5bhk": {
        "aspect_ratio": 1.50,
        "rooms": [
            {"name": "living_room", "label": "Living Room", "type": "living_room",
             "x": 0.00, "y": 0.00, "w": 0.32, "d": 0.32},
            {"name": "dining", "label": "Dining", "type": "dining",
             "x": 0.32, "y": 0.00, "w": 0.18, "d": 0.32},
            {"name": "kitchen", "label": "Kitchen", "type": "kitchen",
             "x": 0.50, "y": 0.00, "w": 0.18, "d": 0.32},
            {"name": "utility", "label": "Utility", "type": "utility",
             "x": 0.68, "y": 0.00, "w": 0.12, "d": 0.32},
            {"name": "study", "label": "Study / Library", "type": "study",
             "x": 0.80, "y": 0.00, "w": 0.20, "d": 0.32},
            {"name": "corridor", "label": "Corridor", "type": "corridor",
             "x": 0.00, "y": 0.32, "w": 1.00, "d": 0.10},
            {"name": "master_bedroom", "label": "Master Bedroom", "type": "master_bedroom",
             "x": 0.00, "y": 0.42, "w": 0.25, "d": 0.35},
            {"name": "master_bath", "label": "M. Bath", "type": "bathroom",
             "x": 0.00, "y": 0.77, "w": 0.12, "d": 0.23},
            {"name": "dressing", "label": "Dressing", "type": "dressing",
             "x": 0.12, "y": 0.77, "w": 0.13, "d": 0.23},
            {"name": "bedroom_2", "label": "Bedroom 2", "type": "bedroom",
             "x": 0.25, "y": 0.42, "w": 0.20, "d": 0.35},
            {"name": "bath_2", "label": "Bath 2", "type": "bathroom",
             "x": 0.25, "y": 0.77, "w": 0.10, "d": 0.23},
            {"name": "pooja", "label": "Pooja", "type": "pooja",
             "x": 0.35, "y": 0.77, "w": 0.10, "d": 0.23},
            {"name": "bedroom_3", "label": "Bedroom 3", "type": "bedroom",
             "x": 0.45, "y": 0.42, "w": 0.20, "d": 0.58},
            {"name": "bedroom_4", "label": "Bedroom 4", "type": "bedroom",
             "x": 0.65, "y": 0.42, "w": 0.20, "d": 0.35},
            {"name": "bath_3", "label": "Bath 3", "type": "bathroom",
             "x": 0.65, "y": 0.77, "w": 0.10, "d": 0.23},
            {"name": "balcony", "label": "Balcony", "type": "balcony",
             "x": 0.75, "y": 0.77, "w": 0.10, "d": 0.23},
            {"name": "bedroom_5", "label": "Bedroom 5", "type": "bedroom",
             "x": 0.85, "y": 0.42, "w": 0.15, "d": 0.35},
            {"name": "common_bath", "label": "Common Bath", "type": "bathroom",
             "x": 0.85, "y": 0.77, "w": 0.15, "d": 0.23},
        ],
        "doors": [
            {"room": "living_room",     "access_from": "__exterior__", "wall": "bottom", "type": "main"},
            {"room": "dining",          "access_from": "living_room",  "type": "arch"},
            {"room": "kitchen",         "access_from": "dining",       "type": "standard"},
            {"room": "utility",         "access_from": "kitchen",      "type": "utility"},
            {"room": "study",           "access_from": "corridor",     "type": "standard"},
            {"room": "living_room",     "access_from": "corridor",     "type": "arch"},
            {"room": "master_bedroom",  "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_2",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_3",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_4",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "bedroom_5",       "access_from": "corridor",     "type": "bedroom"},
            {"room": "common_bath",     "access_from": "corridor",     "type": "bathroom"},
            {"room": "master_bath",     "access_from": "master_bedroom","type": "bathroom"},
            {"room": "dressing",        "access_from": "master_bedroom","type": "standard"},
            {"room": "bath_2",          "access_from": "bedroom_2",    "type": "bathroom"},
            {"room": "bath_3",          "access_from": "bedroom_4",    "type": "bathroom"},
            {"room": "pooja",           "access_from": "corridor",     "type": "standard"},
        ],
        "windows": [
            {"room": "living_room",     "wall": "bottom"},
            {"room": "dining",          "wall": "bottom"},
            {"room": "kitchen",         "wall": "bottom"},
            {"room": "study",           "wall": "right"},
            {"room": "master_bedroom",  "wall": "left"},
            {"room": "bedroom_3",       "wall": "top"},
            {"room": "bedroom_5",       "wall": "right"},
        ],
    },

    # ─────────────────────── Commercial Office ────────────────────
    "office": {
        "aspect_ratio": 1.35,
        "rooms": [
            {"name": "reception", "label": "Reception / Lobby", "type": "living_room",
             "x": 0.00, "y": 0.00, "w": 0.40, "d": 0.40},
            {"name": "conference", "label": "Conference Room", "type": "study",
             "x": 0.40, "y": 0.00, "w": 0.60, "d": 0.40},
            {"name": "corridor", "label": "Main Corridor", "type": "corridor",
             "x": 0.00, "y": 0.40, "w": 1.00, "d": 0.15},
            {"name": "cabin_1", "label": "Director Cabin", "type": "master_bedroom",
             "x": 0.00, "y": 0.55, "w": 0.28, "d": 0.45},
            {"name": "cabin_2", "label": "Executive Cabin", "type": "bedroom",
             "x": 0.28, "y": 0.55, "w": 0.22, "d": 0.45},
            {"name": "workstations", "label": "Workstation Bay", "type": "dining",
             "x": 0.50, "y": 0.55, "w": 0.32, "d": 0.45},
            {"name": "restroom", "label": "Restrooms", "type": "bathroom",
             "x": 0.82, "y": 0.55, "w": 0.18, "d": 0.45},
        ],
        "doors": [
            {"room": "reception",   "access_from": "__exterior__", "wall": "bottom", "type": "main"},
            {"room": "conference",  "access_from": "reception",   "type": "standard"},
            {"room": "reception",   "access_from": "corridor",    "type": "arch"},
            {"room": "cabin_1",     "access_from": "corridor",    "type": "standard"},
            {"room": "cabin_2",     "access_from": "corridor",    "type": "standard"},
            {"room": "workstations","access_from": "corridor",    "type": "arch"},
            {"room": "restroom",    "access_from": "corridor",    "type": "bathroom"},
        ],
        "windows": [
            {"room": "reception",   "wall": "bottom"},
            {"room": "conference",  "wall": "bottom"},
            {"room": "cabin_1",     "wall": "top"},
            {"room": "cabin_2",     "wall": "top"},
            {"room": "workstations","wall": "top"},
        ],
    },

    # ─────────────────────── Medical / Dental Clinic ──────────────
    "clinic": {
        "aspect_ratio": 1.30,
        "rooms": [
            {"name": "reception", "label": "Waiting / Reception", "type": "living_room",
             "x": 0.00, "y": 0.00, "w": 0.45, "d": 0.42},
            {"name": "pharmacy", "label": "Pharmacy / Records", "type": "store",
             "x": 0.45, "y": 0.00, "w": 0.55, "d": 0.42},
            {"name": "corridor", "label": "Clinical Corridor", "type": "corridor",
             "x": 0.00, "y": 0.42, "w": 1.00, "d": 0.16},
            {"name": "operatory_1", "label": "Consultation 1", "type": "bedroom",
             "x": 0.00, "y": 0.58, "w": 0.35, "d": 0.42},
            {"name": "operatory_2", "label": "Consultation 2", "type": "bedroom",
             "x": 0.35, "y": 0.58, "w": 0.35, "d": 0.42},
            {"name": "restroom", "label": "Patient Toilet", "type": "bathroom",
             "x": 0.70, "y": 0.58, "w": 0.30, "d": 0.42},
        ],
        "doors": [
            {"room": "reception",   "access_from": "__exterior__", "wall": "bottom", "type": "main"},
            {"room": "pharmacy",    "access_from": "reception",   "type": "standard"},
            {"room": "reception",   "access_from": "corridor",    "type": "arch"},
            {"room": "operatory_1", "access_from": "corridor",    "type": "standard"},
            {"room": "operatory_2", "access_from": "corridor",    "type": "standard"},
            {"room": "restroom",    "access_from": "corridor",    "type": "bathroom"},
        ],
        "windows": [
            {"room": "reception",   "wall": "bottom"},
            {"room": "pharmacy",    "wall": "bottom"},
            {"room": "operatory_1", "wall": "top"},
            {"room": "operatory_2", "wall": "top"},
        ],
    },
}

# ─────────────────────────────────────────────────────────────────────────────
# Layer mapping — room types → AutoCAD layer names
# ─────────────────────────────────────────────────────────────────────────────
ROOM_TYPE_TO_LAYER = {
    "wall":       "WALLS",
    "door":       "DOORS",
    "window":     "WINDOWS",
    "furniture":  "FURNITURE",
    "label":      "ANNOTATION",
    "dimension":  "DIMENSIONS",
    "balcony":    "SITE",
}

# ─────────────────────────────────────────────────────────────────────────────
# GFC Layer Configuration
# color codes: 1=red,2=yellow,3=green,4=cyan,5=blue,6=magenta,7=white,8=gray
# ─────────────────────────────────────────────────────────────────────────────
GFC_LAYER_CONFIGS = {
    "WALLS":      {"color": 7,  "ltype": "Continuous",  "description": "Walls"},
    "DOORS":      {"color": 3,  "ltype": "Continuous",  "description": "Doors"},
    "WINDOWS":    {"color": 4,  "ltype": "Continuous",  "description": "Windows"},
    "FURNITURE":  {"color": 2,  "ltype": "Continuous",  "description": "Furniture"},
    "STRUCTURE":  {"color": 1,  "ltype": "Continuous",  "description": "RCC Columns/Beams"},
    "HATCH":      {"color": 8,  "ltype": "Continuous",  "description": "Wall hatching"},
    "PLUMBING":   {"color": 5,  "ltype": "Continuous",  "description": "Plumbing shafts"},
    "SITE":       {"color": 2,  "ltype": "DASHED",      "description": "Site/setback lines"},
    "ELECTRICAL": {"color": 6,  "ltype": "Continuous",  "description": "Electrical symbols"},
    "ANNOTATION": {"color": 7,  "ltype": "Continuous",  "description": "Text labels"},
    "DIMENSIONS": {"color": 7,  "ltype": "Continuous",  "description": "Dimension lines"},
    "TITLE":      {"color": 7,  "ltype": "Continuous",  "description": "Title block"},
    "SECTION":    {"color": 1,  "ltype": "Continuous",  "description": "Section markers"},
}

# ─────────────────────────────────────────────────────────────────────────────
# Column Grid Defaults
# ─────────────────────────────────────────────────────────────────────────────
COLUMN_GRID_DEFAULTS = {
    "size_w":     0.75,     # 9 inches
    "size_d":     1.0,      # 12 inches
    "max_span":   15.0,     # feet
    "min_span":   8.0,
    "grid_ext":   2.0,      # grid lines extend this far beyond building
}

# ─────────────────────────────────────────────────────────────────────────────
# Setback Defaults
# ─────────────────────────────────────────────────────────────────────────────
SETBACK_DEFAULTS = {
    "front": 10.0,
    "rear":   5.0,
    "left":   3.0,
    "right":  3.0,
}

# ─────────────────────────────────────────────────────────────────────────────
# Staircase Defaults
# ─────────────────────────────────────────────────────────────────────────────
STAIR_DEFAULTS = {
    "width":          4.0,
    "tread":          0.833,   # 10 inches
    "riser":          0.542,   # 6.5 inches
    "landing_depth":  4.0,
    "num_treads":     10,
}

# ─────────────────────────────────────────────────────────────────────────────
# Plumbing Shaft Defaults
# ─────────────────────────────────────────────────────────────────────────────
PLUMBING_SHAFT_DEFAULTS = {
    "width":  2.0,
    "depth":  2.0,
    "wet_room_types": {
        "bathroom", "toilet", "kitchen", "utility",
        "master_bath", "bath_2", "bath_3", "common_bath",
    },
}

# ─────────────────────────────────────────────────────────────────────────────
# Door Schedule Types
# ─────────────────────────────────────────────────────────────────────────────
DOOR_SCHEDULE_TYPES = {
    "main":     {"type": "Flush Door",     "material": "Teak/Solid Wood",  "finish": "Polished"},
    "bedroom":  {"type": "Flush Door",     "material": "Flush Wood",       "finish": "Laminated"},
    "bathroom": {"type": "Flush Door",     "material": "PVC / WPC",        "finish": "Matt"},
    "balcony":  {"type": "Sliding Door",   "material": "Aluminium Frame",  "finish": "Anodized"},
    "standard": {"type": "Flush Door",     "material": "Flush Wood",       "finish": "Laminated"},
    "utility":  {"type": "Flush Door",     "material": "PVC",              "finish": "Matt"},
    "arch":     {"type": "Open Archway",   "material": "N/A",              "finish": "Plastered"},
}

# ─────────────────────────────────────────────────────────────────────────────
# Window Schedule Types
# ─────────────────────────────────────────────────────────────────────────────
WINDOW_SCHEDULE_TYPES = {
    "living_room":    {"type": "Sliding Window",   "frame": "Aluminium", "glazing": "Clear Glass"},
    "master_bedroom": {"type": "Casement Window",  "frame": "Aluminium", "glazing": "Clear Glass"},
    "bedroom":        {"type": "Casement Window",  "frame": "Aluminium", "glazing": "Clear Glass"},
    "kitchen":        {"type": "Sliding Window",   "frame": "Aluminium", "glazing": "Clear Glass"},
    "dining":         {"type": "Sliding Window",   "frame": "Aluminium", "glazing": "Clear Glass"},
    "bathroom":       {"type": "Louvre Window",    "frame": "Aluminium", "glazing": "Frosted"},
    "balcony":        {"type": "Sliding Window",   "frame": "Aluminium", "glazing": "Clear Glass"},
    "default":        {"type": "Casement Window",  "frame": "Aluminium", "glazing": "Clear Glass"},
}
