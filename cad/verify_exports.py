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


def inspect_mesh(path, solid):
    mesh = trimesh.load(path, force="mesh")
    check(mesh.is_volume, f"{path.name}: invalid closed mesh")
    check(np.allclose(mesh.extents, tuple(solid.bounding_box().size), atol=0.11), f"{path.name}: dimensions")
    check(abs(mesh.volume / solid.volume - 1) < 0.003, f"{path.name}: volume")

    # Moving a hole preserves the volume. Trace every full STEP circle as a
    # closed chain of sharp mesh edges, independent of the triangulation order.
    rims = mesh.face_adjacency_edges[mesh.face_adjacency_angles > np.pi / 4]
    sharp = {tuple(sorted(pair)) for pair in rims}
    for circle in solid.edges().filter_by(cad.GeomType.CIRCLE):
        if not circle.is_closed:
            continue
        normal = np.array(tuple(circle.normal()))
        offsets = np.asarray(mesh.vertices) - tuple(circle.arc_center)
        vertices = np.flatnonzero(
            (np.abs(offsets @ normal) < DIM_TOL_MM)
            & (np.abs(np.linalg.norm(offsets, axis=1) - circle.radius) < DIM_TOL_MM)
        )
        error = f"{path.name}: missing STEP rim Ø{circle.radius * 2:g} at {circle.arc_center}"
        check(len(vertices) >= 3, error)
        points = offsets[vertices]
        angles = np.arctan2(points @ np.cross(normal, points[0]), points @ points[0])
        ordered = vertices[np.argsort(angles)]
        # 0.2 rad is the exporter's angular tolerance. Reject incomplete arcs.
        angles.sort()
        check(np.diff(angles, append=angles[0] + 2 * np.pi).max() < 0.2, error)
        check(all(tuple(sorted(pair)) in sharp for pair in zip(ordered, np.roll(ordered, -1))), error)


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


# Numerical tolerances for the nominal CAD only. These are not manufacturing tolerances.
AXIS_TOL_MM = 0.01
DIM_TOL_MM = 1e-4
VOLUME_TOL_MM3 = 1e-5


def measure_cylinder(part, label, diameter, center, span=None, *, along="Y"):
    """Match the actual surface axis at both ends, in X/Z for Y or X/Y for Z."""
    matches = []
    for face in part.faces().filter_by(cad.GeomType.CYLINDER):
        axis = face.axis_of_rotation
        direction = getattr(axis.direction, along)
        if abs(face.radius * 2 - diameter) > DIM_TOL_MM or abs(direction) < 1 - 1e-9:
            continue
        box = face.bounding_box()
        ends = (getattr(box.min, along), getattr(box.max, along))
        if span is not None and not np.allclose(ends, span, rtol=0, atol=DIM_TOL_MM):
            continue
        centers = []
        for end in ends:
            point = axis.position + axis.direction * ((end - getattr(axis.position, along)) / direction)
            centers.append((point.X, point.Z if along == "Y" else point.Y))
        if all(np.linalg.norm(np.subtract(point, center)) < AXIS_TOL_MM for point in centers):
            matches.append((centers[0], ends))
    check(len(matches) == 1, f"{label}: expected one Ø{diameter} {along} cylinder at {center}, "
                             f"span={span}, found {len(matches)}")
    return matches[0]


def cylinder(x, y, z, diameter, length, bore=0):
    body = cad.Cylinder(diameter / 2, length)
    if bore:
        body -= cad.Cylinder(bore / 2, length)
    return cad.Pos(x, y, z) * cad.Rot(90, 0, 0) * body


def nominal_drive():
    """Purchased parts omitted from the printable export. Motor envelopes are assumptions."""
    return {
        "stub_neg": cylinder(0, -100.5, 92, 8, 45),
        "stub_pos": cylinder(0, 106, 92, 8, 54),
        # Both posts open on their +Y face. The bearings rest on the opposite shoulders.
        "bearing_neg": cylinder(0, -101, 92, 22, 7, 8),
        "bearing_pos": cylinder(0, 107, 92, 22, 7, 8),
        "collar": cylinder(0, -116.5, 92, 16, 8, 8),
        "pulley_60t": cylinder(0, 124.5, 92, 40, 17, 8),
        "pulley_20t": cylinder(55, 124, 72, 16, 16, 5),
        "tilt_shaft": cylinder(55, 132, 72, 5, 22),
        "tilt_motor": cad.Pos(55, 163, 72) * cad.Box(42.3, 40, 42.3),
        "rotation_motor": cad.Pos(0, 0, 85) * cad.Box(42.3, 42.3, 40),
    }


def check_interference(parts, drive):
    # Include every COTS/COTS pair, even when both pass the printed-part checks.
    for (name, body), (other, target) in combinations(drive.items(), 2):
        overlap = (body & target).volume
        check(overlap < VOLUME_TOL_MM3, f"{name} vs {other}: {overlap:.5f} mm³ clash")
    for name, body in drive.items():
        for part in parts:
            overlap = (body & part).volume
            check(overlap < VOLUME_TOL_MM3, f"{name} vs {part.label}: {overlap:.5f} mm³ clash")


def inspect_drive(parts, drive, metrology):
    """Read STEP features and measure the purchased parts separately before mating them."""
    by_name = {part.label: part for part in parts}
    pivot = (0, 92)
    check(abs(metrology["trunnion_axis_z_mm"] - pivot[1]) < DIM_TOL_MM, "Manifest pivot height")

    def hardware(name, axis, diameter, length, bore=0):
        part = drive[name]
        _, span = measure_cylinder(part, name, diameter, axis)
        check(abs(span[1] - span[0] - length) < DIM_TOL_MM, f"{name}: length")
        if bore:
            measure_cylinder(part, name + " bore", bore, axis, span)
        volume = np.pi * (diameter**2 - bore**2) * length / 4
        check(abs(part.volume - volume) < VOLUME_TOL_MM3, f"{name}: volume")
        return span

    def covers(shaft, target, name):
        check(shaft[0] <= target[0] + DIM_TOL_MM and shaft[1] >= target[1] - DIM_TOL_MM,
              f"{name}: shaft {shaft} does not cover {target}")

    posts = sorted((p for p in parts if p.label == "01b_trunnion_post"),
                   key=lambda p: p.bounding_box().center().Y)
    check(len(posts) == 2, "Two bearing posts required")
    shafts = {}
    for post, side, y, ear_span, length in [
        (posts[0], "neg", -104, (-93, -83), 45),
        (posts[1], "pos", 104, (83, 93), 54),
    ]:
        ear_axis, ear = measure_cylinder(by_name["02_tilt_cradle"], side + " cradle ear", 8.25, pivot, ear_span)
        axis, seat = measure_cylinder(post, side + " seat", 22.25, pivot, (y - 0.5, y + 7))
        _, shoulder = measure_cylinder(post, side + " shoulder", 16, axis, (y - 7, seat[0]))
        bearing = hardware("bearing_" + side, axis, 22, 7, 8)
        check(abs(bearing[0] - shoulder[1]) < DIM_TOL_MM and bearing[1] <= seat[1] + DIM_TOL_MM,
              f"{side} bearing not seated against STEP shoulder")
        shaft = hardware("stub_" + side, ear_axis, 8, length)
        check(abs(metrology[f"trunnion_stub_{side}_len_mm"] - length) < DIM_TOL_MM,
              f"{side} shaft length differs from manifest")
        covers(shaft, ear, side + " ear")
        covers(shaft, bearing, side + " bearing")
        shafts[side] = shaft

    collar = hardware("collar", pivot, 16, 8, 8)
    covers(shafts["neg"], collar, "collar")
    check(abs(collar[1] + 112.5) < DIM_TOL_MM, "Collar spacing")
    check(abs(collar[0] - shafts["neg"][0] - 2.5) < DIM_TOL_MM, "Stub projection past collar")

    bracket = by_name["01c_tilt_motor_bracket"]
    motor_axis, plate = measure_cylinder(bracket, "motor pilot", 22.5, (55, 72), (133, 143))
    for dx in (-15.5, 15.5):
        for dz in (-15.5, 15.5):
            measure_cylinder(bracket, "M3 motor bolt", 3.5, (motor_axis[0] + dx, motor_axis[1] + dz), plate)
    distance = np.linalg.norm(np.subtract(motor_axis, pivot))
    check(abs(distance - metrology["gt2_belt_center_distance_mm"]) < AXIS_TOL_MM, "Motor center distance")
    tilt = drive["tilt_motor"].bounding_box()
    check(np.allclose((tilt.center().X, tilt.center().Z, tilt.min.Y), (*motor_axis, plate[1]),
                      atol=AXIS_TOL_MM, rtol=0), "Tilt motor mounting face")
    rotation = drive["rotation_motor"].bounding_box()
    spider = by_name["03_loadcell_spider"]
    rotation_axis, mount = measure_cylinder(spider, "rotation pilot", 22.5, (0, 0), (105, 115), along="Z")
    rotation_center = (rotation.center().X, rotation.center().Y)
    check(np.linalg.norm(np.subtract(rotation_center, rotation_axis)) < AXIS_TOL_MM, "Rotation motor off axis")
    check(abs(rotation.max.Z - mount[0]) < DIM_TOL_MM, "Rotation motor mounting face")
    for dx in (-15.5, 15.5):
        for dy in (-15.5, 15.5):
            measure_cylinder(spider, "M3 rotation bolt", 3.5,
                             (rotation_axis[0] + dx, rotation_axis[1] + dy), mount, along="Z")
    tilt_shaft = hardware("tilt_shaft", motor_axis, 5, 22)
    check(abs(tilt_shaft[1] - plate[1]) < DIM_TOL_MM, "Motor shaft disconnected from mounting face")
    driven = hardware("pulley_60t", pivot, 40, 17, 8)
    driver = hardware("pulley_20t", motor_axis, 16, 16, 5)
    # Both pulleys are modeled with 9 mm of track followed by the boss toward +Y.
    check(abs(driver[0] - driven[0]) < AXIS_TOL_MM, "GT2 belt planes misaligned")
    check(abs(driven[0] + 4.5 - metrology["gt2_belt_plane_y_mm"]) < AXIS_TOL_MM, "Manifest belt plane mismatch")
    covers(shafts["pos"], (driven[0] + 9, driven[1]), "60T boss")
    check(abs(shafts["pos"][1] - driven[1]) < DIM_TOL_MM, "Stub must be flush with the 60T boss")
    covers(tilt_shaft, (driver[0] + 9, driver[1]), "20T boss")
    check_interference(parts, drive)


def inspect_set(root: Path, *, include_previews: bool):
    exports = root / "cad" / "exports"
    manifest = json.loads((exports / "cad_manifest.json").read_text())
    parts = {key: item for key, item in manifest.items() if "step" in item}
    check(len(parts) == 12, "Unexpected part count")
    singles = {}
    for name, item in parts.items():
        solid = cad.import_step(root / item["step"])
        check(solid.is_valid and len(solid.solids()) == 1, f"{name}: STEP")
        singles[name] = solid
        bounds = tuple(solid.bounding_box().size)
        check(np.allclose(bounds, item["bbox_mm"], atol=0.006), f"{name}: STEP dimensions")
        check(abs(solid.volume / 1000 - item["volume_cm3"]) <= 0.0051, f"{name}: STEP volume")
        for fmt in ("stl", "3mf"):
            inspect_mesh(root / item[fmt], solid)

    sheets = manifest["laser_cut_sheets"]
    check(len(sheets) == 2, "Unexpected laser sheet count")
    for name, sheet in sheets.items():
        inspect_laser(root, sheet, name.startswith("01a"))
    print("12 parts: STEP solids, STL and 3MF volumes and circular rims, 2 R12 contours and SVG holes verified")

    assembly = cad.import_step(exports / "twinforge_assembly.step")
    check(assembly.is_valid and len(assembly.solids()) == 13, "Invalid assembly")
    inspect_mesh(exports / "twinforge_assembly.stl", assembly)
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
    drive = nominal_drive()
    inspect_drive(assembly.children, drive, manifest["metrology"])
    # Shifted holes can preserve both STEP volume and overall dimensions.
    for part in assembly.children:
        if part.label in ("01b_trunnion_post", "01c_tilt_motor_bracket", "02_tilt_cradle", "03_loadcell_spider"):
            exported = singles[part.label].moved(part.location)
            difference = (part - exported).volume + (exported - part).volume
            check(difference < VOLUME_TOL_MM3, f"{part.label}: individual STEP differs from assembly")
    through = cylinder(0, 0, 92, 8, 250)
    overlap = (through & drive["rotation_motor"]).volume
    check(overlap > 2000, "Review through-shaft negative control")
    print(f"Negative control: continuous 250 mm shaft overlaps motor by {overlap:.1f} mm³")
    print("STEP bores, seats and drive fit checked. No static interference in modeled hardware.")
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
