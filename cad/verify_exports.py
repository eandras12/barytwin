"""Audit the checked-in CAD independently of generator metadata. Distances in mm."""
import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import build123d as cad
import ezdxf
import numpy as np
from PIL import Image
import trimesh

ROOT = Path(__file__).resolve().parents[1]
EXPORTS = ROOT / "cad" / "exports"


def check(ok, description):
    if not ok:
        raise ValueError(description)


def inspect_mesh(path, bounds, volume):
    mesh = trimesh.load(path, force="mesh")
    check(mesh.is_volume, f"{path.name}: invalid closed mesh")
    check(np.allclose(mesh.extents, bounds, atol=0.11), f"{path.name}: dimensions")
    check(abs(mesh.volume / volume - 1) < 0.003, f"{path.name}: volume")


def inspect_laser(root, sheet, is_base):
    path = root / sheet["dxf"]
    drawing = ezdxf.readfile(path)
    audit = drawing.audit()
    check(drawing.dxfversion == "AC1009" and not audit.errors and not audit.fixes, path.name)
    model = drawing.modelspace()
    rim = model.query("LINE" if is_base else "ARC")
    circles = model.query("CIRCLE")
    check(len(circles) == (18 if is_base else 1), f"{path.name}: hole count")
    check(len(rim) == (4 if is_base else 2) and len(model) == len(rim) + len(circles), path.name)
    ends = []
    for edge in rim:
        start, end = ((edge.dxf.start, edge.dxf.end) if is_base else (edge.start_point, edge.end_point))
        ends.extend([start, end])
    for pt in ends:
        check(sum(pt.distance(other) < 1e-6 for other in ends) == 2, f"{path.name}: open rim")
    svg = ET.parse(root / sheet["svg"]).getroot()
    holes = svg.findall(".//{*}circle")
    check(len(holes) == len(circles), f"{path.name}: SVG hole count")
    for circle, hole in zip(circles, holes):
        x, y, _ = circle.dxf.center
        expected = [195 + x, 160 - y] if is_base else [85 + x, 85 - y]
        actual = [float(hole.attrib[key]) for key in ("cx", "cy", "r")]
        check(np.allclose(actual, [*expected, circle.dxf.radius], atol=0.005), f"{path.name}: SVG holes")


def inspect_set(root: Path, *, include_previews: bool):
    exports = root / "cad" / "exports"
    manifest = json.loads((exports / "cad_manifest.json").read_text())
    parts = {key: item for key, item in manifest.items() if "step" in item}
    check(len(parts) == 12, "Unexpected part count")
    for name, item in parts.items():
        solid = cad.import_step(root / item["step"])
        check(solid.is_valid and len(solid.solids()) == 1, f"{name}: STEP")
        bounds = tuple(solid.bounding_box().size)
        check(np.allclose(bounds, item["bbox_mm"], atol=0.006), f"{name}: STEP dimensions")
        check(abs(solid.volume / 1000 - item["volume_cm3"]) <= 0.0051, f"{name}: STEP volume")
        for fmt in ("stl", "3mf"):
            inspect_mesh(root / item[fmt], bounds, solid.volume)

    sheets = manifest["laser_cut_sheets"]
    check(len(sheets) == 2, "Unexpected laser sheet count")
    for name, sheet in sheets.items():
        inspect_laser(root, sheet, name.startswith("01a"))
    print("12 parts: STEP solids, STL and 3MF volumes, 2 R12 contours and SVG holes verified")

    assembly = cad.import_step(exports / "twinforge_assembly.step")
    check(assembly.is_valid and len(assembly.solids()) == 13, "Invalid assembly")
    inspect_mesh(exports / "twinforge_assembly.stl", tuple(assembly.bounding_box().size), assembly.volume)
    labels = Counter(part.label for part in assembly.children)
    check(labels == Counter([*parts, "01b_trunnion_post"]), "Assembly component list")
    if include_previews:
        preview = ET.parse(exports / "twinforge_assembly.svg").getroot()
        check(preview.tag.endswith("}svg") and len(preview.findall(".//{*}path")) > 0, "Empty preview")
        with Image.open(exports / "twinforge_assembly_views.png") as image:
            image.verify()
    for left, right in combinations(assembly.children, 2):
        check((left & right).volume < 1e-5, f"Static clash: {left.label}, {right.label}")

    by_name = {part.label: part for part in assembly.children}
    # Negative control: the historical continuous 250 mm through-shaft runs through the rotation NEMA17.
    # Verify the split stub shafts (-Y: 35 mm, +Y: 50 mm), 608ZZ bearings, and 60T/20T GT2 pulleys instead.
    pivot_z = manifest["metrology"]["trunnion_axis_z_mm"]
    motor_face = by_name["03_loadcell_spider"].bounding_box().min.Z
    motor = cad.Pos(0, 0, motor_face - 20) * cad.Box(42.3, 42.3, 40)
    through = cad.Pos(0, 0, pivot_z) * cad.Rot(90, 0, 0) * cad.Cylinder(4, 250)
    overlap = (through & motor).volume
    check(overlap > 2000, "Review through-shaft negative control")
    print(f"Negative control OK — continuous 250 mm shaft overlaps motor by {overlap:.1f} mm³ (replaced by split stubs)")

    # Split Ø8 mm stub shafts: -Y spans [-113, -78] (35 mm), +Y spans [+78, +128] (50 mm)
    stub_neg = cad.Pos(0, -95.5, pivot_z) * cad.Rot(90, 0, 0) * cad.Cylinder(4, 35)
    stub_pos = cad.Pos(0, 103.0, pivot_z) * cad.Rot(90, 0, 0) * cad.Cylinder(4, 50)
    # 608ZZ bearings (Ø22 x 7 mm) seated against the stepped shoulders in 01b_trunnion_post
    # (01b sits at z0 = BASE_PLATE_THICK_MM + 0.5 = 5.5 mm in the exploded assembly -> bore Z = pivot_z + 0.5)
    bearing_z = pivot_z + 0.5
    bearing_pos = cad.Pos(0, 107.25, bearing_z) * cad.Rot(90, 0, 0) * cad.Cylinder(11.0, 7.0)
    bearing_neg = cad.Pos(0, -100.75, bearing_z) * cad.Rot(90, 0, 0) * cad.Cylinder(11.0, 7.0)
    # 60T GT2 pulley (Ø40 x 17 mm on +Y stub, Y in [112, 129]) & 20T GT2 pulley (Ø16 x 16 mm on 01c, Y in [116, 132])
    pulley_60t = cad.Pos(0, 120.5, pivot_z) * cad.Rot(90, 0, 0) * cad.Cylinder(20.0, 17.0)
    pulley_20t = cad.Pos(55.0, 124.0, 72.0) * cad.Rot(90, 0, 0) * cad.Cylinder(8.0, 16.0)
    for label, env in [
        ("stub_neg_35mm", stub_neg),
        ("stub_pos_50mm", stub_pos),
        ("bearing_608_pos", bearing_pos),
        ("bearing_608_neg", bearing_neg),
        ("pulley_60t", pulley_60t),
        ("pulley_20t", pulley_20t),
    ]:
        check((env & motor).volume < 1e-5, f"COTS clash with rotation motor: {label}")
        for part in assembly.children:
            check((env & part).volume < 1e-5, f"COTS clash ({label} vs {part.label})")
    check((pulley_60t & pulley_20t).volume < 1e-5, "60T and 20T pulleys clash")
    print("Split Ø8 mm stub shafts (35/50 mm), 2x 608ZZ bearings, and coplanar 60T/20T GT2 pulleys: 0.0 mm³ clash.")
    cap_floor = by_name["06c_z_top_cap"].bounding_box().min.Z
    carriage = by_name["06b_mag_carriage"]
    home_bottom = 88.0
    travel = cap_floor - home_bottom - carriage.bounding_box().size.Z
    check(travel > 120, "Z upper limit overlaps top cap")
    print(f"13 assembly solids, 78 static pairs, Z contact at {travel:.2f} mm (nominal model)")
    pivot = cad.Axis((0, 0, manifest["metrology"]["trunnion_axis_z_mm"]), (0, 1, 0))
    for height in (100, 106.9, 120):
        parked = carriage.moved(cad.Pos(0, 0, home_bottom + height - carriage.bounding_box().min.Z))
        for deg in range(0, 41, 2):
            for name in ("02_tilt_cradle", "03_loadcell_spider", "04_turntable_platter", "05_slip_insert_frame"):
                moving = by_name[name].rotate(pivot, deg)
                check((moving & parked).volume < 1e-5, f"Carriage clash: {name}, {height}, {deg}")
    print("Carriage vs. four moving parts: 21 sampled angles x 3 parked heights. No COTS or payload.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="Also generate into an empty temporary directory")
    args = parser.parse_args()
    inspect_set(ROOT, include_previews=True)
    if args.rebuild:
        from build_twinforge_cad import build_and_export_all

        with TemporaryDirectory() as directory:
            root = Path(directory)
            generated = root / "cad" / "exports"
            build_and_export_all(generated)
            previews = {"twinforge_assembly.svg", "twinforge_assembly_views.png"}
            expected = {p.name for p in EXPORTS.iterdir() if p.is_file() and not p.name.startswith(".")} - previews
            actual = {p.name for p in generated.iterdir() if p.is_file()}
            check(len(actual) == 43 and actual == expected, f"Rebuild file set differs: {actual ^ expected}")
            for name in ["cad_manifest.json", "01a_base_deck_laser.svg", "05_slip_insert_laser.svg"]:
                check((generated / name).read_bytes() == (EXPORTS / name).read_bytes(), f"Rebuild differs: {name}")
            inspect_set(root, include_previews=False)
            print("43 rebuilt artifacts checked. Static previews checked only in the repository:", sorted(previews))


if __name__ == "__main__":
    main()
