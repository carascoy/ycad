"""Lists copied from FreeCAD 1.1.4's source code: dropdown options and
sketch constraint types, which the file stores only as numbers.
"""

# Dropdown choices, for dropdowns that don't save their own list in the file.
# Copied from FreeCAD 1.1.4's source (PartDesign/App/*.cpp, Part/App/Attacher.cpp).
# Keyed by (object type, property); type "" means any object.
ATTACH_MODES = [
    "Deactivated", "Translate", "ObjectXY", "ObjectXZ", "ObjectYZ", "FlatFace",
    "TangentPlane", "NormalToEdge", "FrenetNB", "FrenetTN", "FrenetTB",
    "Concentric", "SectionOfRevolution", "ThreePointsPlane", "ThreePointsNormal",
    "Folding", "ObjectX", "ObjectY", "ObjectZ", "AxisOfCurvature", "Directrix1",
    "Directrix2", "Asymptote1", "Asymptote2", "Tangent", "Normal", "Binormal",
    "TangentU", "TangentV", "TwoPointLine", "IntersectionLine", "ProximityLine",
    "ObjectOrigin", "Focus1", "Focus2", "OnEdge", "CenterOfCurvature",
    "CenterOfMass", "IntersectionPoint", "Vertex", "ProximityPoint1",
    "ProximityPoint2", "AxisOfInertia1", "AxisOfInertia2", "AxisOfInertia3",
    "InertialCS", "FaceNormal", "OZX", "OZY", "OXY", "OXZ", "OYZ", "OYX",
    "ParallelPlane", "MidPoint",
]  # fmt: skip


PAD_TYPES = ["Length", "UpToLast", "UpToFirst", "UpToFace", "TwoLengths", "UpToShape"]


POCKET_TYPES = [
    "Length",
    "ThroughAll",
    "UpToFirst",
    "UpToFace",
    "TwoLengths",
    "UpToShape",
]


SIDE_TYPES = ["One side", "Two sides", "Symmetric"]


ENUMS = {
    ("", "MapMode"): ATTACH_MODES,
    ("", "SideType"): SIDE_TYPES,
    ("Pad", "Type"): PAD_TYPES,
    ("Pad", "Type2"): PAD_TYPES,
    ("Pocket", "Type"): POCKET_TYPES,
    ("Pocket", "Type2"): POCKET_TYPES,
    ("Revolution", "Type"): ["Angle", "UpToLast", "UpToFirst", "UpToFace", "TwoAngles"],
    ("Revolution", "FuseOrder"): ["BaseFirst", "FeatureFirst"],
    ("Groove", "Type"): ["Angle", "ThroughAll", "UpToFirst", "UpToFace", "TwoAngles"],
    ("Hole", "DepthType"): ["Dimension", "ThroughAll"],
    ("Hole", "ThreadDepthType"): ["Hole Depth", "Dimension", "Tapped (DIN76)"],
    ("Hole", "DrillPoint"): ["Flat", "Angled"],
    ("Hole", "ThreadDirection"): ["Right", "Left"],
    ("Hole", "ThreadType"): [
        "None",
        "ISOMetricProfile",
        "ISOMetricFineProfile",
        "UNC",
        "UNF",
        "UNEF",
        "NPT",
        "BSP",
        "BSW",
        "BSF",
        "ISOTyre",
    ],
    ("Chamfer", "ChamferType"): [
        "Equal distance",
        "Two distances",
        "Distance and Angle",
    ],
    ("Thickness", "Mode"): ["Skin", "Pipe", "RectoVerso"],
    ("Thickness", "Join"): ["Arc", "Intersection"],
    ("Boolean", "Type"): ["Fuse", "Cut", "Common"],
    ("Pipe", "Type"): ["FullPath", "UpToFace"],
    ("Pipe", "Transition"): ["Transformed", "Right corner", "Round corner"],
    ("Pipe", "Mode"): ["Standard", "Fixed", "Frenet", "Auxiliary", "Binormal"],
    ("Plane", "ResizeMode"): ["Automatic", "Manual"],
    ("Line", "ResizeMode"): ["Automatic", "Manual"],
}


# Sketcher constraint types, numbered as in FreeCAD 1.1.4 (Sketcher/App/Constraint.h).
CONSTRAINT_TYPES = [
    "None", "Coincident", "Horizontal", "Vertical", "Parallel", "Tangent",
    "Distance", "Horizontal distance", "Vertical distance", "Angle",
    "Perpendicular", "Radius", "Equal", "Point on object", "Symmetric",
    "Internal alignment", "Snell's law", "Block", "Diameter", "Weight",
]  # fmt: skip
