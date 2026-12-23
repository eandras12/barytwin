"""Geometry controls for the trunnion audit. Run with python -m unittest -v cad.test_drive_fit."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import build123d as cad
import numpy as np
import trimesh

from cad import verify_exports as audit


class DriveFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assembly = cad.import_step(audit.EXPORTS / "twinforge_assembly.step")
        cls.parts = cls.assembly.children
        cls.metrology = json.loads((audit.EXPORTS / "cad_manifest.json").read_text())["metrology"]
        cls.drive = audit.nominal_drive()

    def test_nominal(self):
        audit.inspect_drive(self.parts, self.drive, self.metrology)

    def test_displaced_hardware(self):
        cases = [
            ("stub_pos", (0, 16, 0), "pos ear"),
            ("stub_pos", (0.10, 0, 0), "stub_pos"),
            ("stub_pos", (150, 0, 0), "stub_pos"),
            ("stub_neg", (0, 0, -0.10), "stub_neg"),
            ("pulley_60t", (0, 3, 0), "belt planes"),
            ("pulley_60t", (0, -3, 0), "belt planes"),
            ("pulley_20t", (0, 1, 0), "belt planes"),
            ("collar", (40, 0, 0), "collar"),
            ("rotation_motor", (2, 0, 0), "Rotation motor off axis"),
            ("rotation_motor", (0, 2, 0), "Rotation motor off axis"),
            # Reproduce the old 0.25 mm shoulder gap and the off-seat bearing.
            ("bearing_neg", (0, 0.25, 0), "neg bearing not seated"),
            ("bearing_pos", (0, 0.25, 0), "pos bearing not seated"),
            ("bearing_pos", (0, 10, 0), "pos bearing not seated"),
            # The old stub position engaged only 7 of the 8 mm boss.
            ("stub_pos", (0, -1, 0), "60T boss"),
        ]
        for name, shift, error in cases:
            with self.subTest(name=name, shift=shift):
                moved = self.drive[name].moved(cad.Pos(*shift))
                with self.assertRaisesRegex(ValueError, error):
                    audit.inspect_drive(self.parts, {**self.drive, name: moved}, self.metrology)

    def test_diameter_mismatches_without_interference(self):
        for name, substitute in [
            ("stub_pos", audit.cylinder(0, 106, 92, 6, 54)),
            ("pulley_60t", audit.cylinder(0, 124.5, 92, 40, 17, 12)),
        ]:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                audit.inspect_drive(self.parts, {**self.drive, name: substitute}, self.metrology)

    def test_bearing_pulley_clash_independent_of_seating(self):
        moved = self.drive["bearing_pos"].moved(cad.Pos(0, 10, 0))
        self.assertGreater((moved & self.drive["pulley_60t"]).volume, 1400)
        with self.assertRaisesRegex(ValueError, "bearing_pos vs pulley_60t"):
            audit.check_interference(self.parts, {**self.drive, "bearing_pos": moved})

    def test_print_files_with_shifted_motor_holes(self):
        base = audit.EXPORTS / "01c_tilt_motor_bracket"
        solid = cad.import_step(base.with_suffix(".step"))
        for extension in (".stl", ".3mf"):
            with self.subTest(format=extension), TemporaryDirectory() as directory:
                original = base.with_suffix(extension)
                audit.inspect_mesh(original, solid)
                mesh = trimesh.load(original, force="mesh")
                bounds, volume = mesh.bounds.copy(), mesh.volume
                mesh.vertices[(mesh.vertices[:, 2] > 30) & (abs(mesh.vertices[:, 0]) < 18), 0] += 2
                path = Path(directory) / original.name
                mesh.export(path)
                changed = trimesh.load(path, force="mesh")
                np.testing.assert_allclose(changed.bounds, bounds)
                self.assertAlmostEqual(changed.volume, volume, delta=0.01)
                with self.assertRaisesRegex(ValueError, "missing STEP rim"):
                    audit.inspect_mesh(path, solid)

    def test_displaced_step_features(self):
        # Recut all five holes without moving the bracket or changing its volume.
        parts = {p.label: p for p in self.parts}
        bracket = parts["01c_tilt_motor_bracket"]
        recut = bracket + cad.Pos(55, 138, 72) * cad.Box(44, 10, 44)
        for dx, dz, diameter in [(0, 0, 22.5)] + [
            (x, z, 3.5) for x in (-15.5, 15.5) for z in (-15.5, 15.5)
        ]:
            recut -= audit.cylinder(57 + dx, 138, 72 + dz, diameter, 12)
        cradle = parts["02_tilt_cradle"]
        # Shift the entire cradle within the available bore clearance.
        for original, altered, error in [
            (bracket, recut, "motor pilot"),
            (cradle, cradle.moved(cad.Pos(0.10, 0, 0)), "cradle ear"),
        ]:
            with self.subTest(part=original.label), TemporaryDirectory() as directory:
                path = Path(directory) / "changed.step"
                cad.export_step(altered, path)
                reloaded = cad.import_step(path)
                self.assertAlmostEqual(original.volume, reloaded.volume, places=4)
                reloaded.label = original.label
                changed = [reloaded if part is original else part for part in self.parts]
                with self.assertRaisesRegex(ValueError, error):
                    audit.inspect_drive(changed, self.drive, self.metrology)


if __name__ == "__main__":
    unittest.main()
