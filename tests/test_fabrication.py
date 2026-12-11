"""Fabrication handoff regressions. All data created here is a synthetic fixture."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

from test_fabloom import REPO_ROOT, run_cli

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import fabrication


def as_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def fake_exports(cli, board, out, *, j1_layer="F.Cu", j1_rotation=None):
    # The adapter is stubbed only for these offline tests. Exercise real manifests and readers.
    for kind in ("erc", "drc"):
        report = {"$schema": f"https://schemas.kicad.org/{kind}.v1.json", "kicad_version": "10.test",
                  "source": board.with_suffix(".kicad_sch" if kind == "erc" else ".kicad_pcb").name,
                  "included_severities": ["error", "warning", "exclusion"]}
        if kind == "erc":
            report["sheets"] = [{"path": "/", "violations": []}]
        else:
            report.update(violations=[], unconnected_items=[], schematic_parity=[])
        as_json(out / (kind + ".json"), report)
    x = board.read_text(encoding="utf-8")
    transform = "" if j1_rotation is None else f'<Xform rotation="{j1_rotation}"/>'
    (out / "board.xml").write_text(f'''<IPC-2581 xmlns="http://webstds.ipc.org/2581" revision="C"><Ecad>
      <CadHeader units="MILLIMETER"/><CadData><Step type="BOARD"><Profile><Polygon>
        <PolyBegin x="100" y="-95"/><PolyStepSegment x="150" y="-95"/>
        <PolyStepSegment x="150" y="-60"/><PolyStepSegment x="100" y="-60"/>
        <PolyStepSegment x="100" y="-95"/></Polygon></Profile>
        <Component refDes="J1" layerRef="{j1_layer}">{transform}<Location x="{x}" y="-77.5"/></Component>
        <Component refDes="H1"><Location x="103.5" y="-91.5"/></Component>
        <LayerFeature><Set><Hole x="103.5" y="-91.5" diameter="2.2" platingStatus="NONPLATED"/></Set></LayerFeature>
      </Step></CadData></Ecad></IPC-2581>''', encoding="utf-8")
    for name in ("top.svg", "bottom.svg", "board.step", "schematic.pdf"):
        (out / name).write_text("synthetic file for inventory regression", encoding="ascii")
    (out / "bom.csv").write_text("Refs,Value,Footprint,Qty\nJ1,connector,sim,1\n", encoding="ascii")
    (out / "placements.csv").write_text("Ref,PosX,PosY,Side\nJ1,1,2,top\n", encoding="ascii")
    (out / "drill").mkdir()
    (out / "drill/fixture.drl").write_text("M48\n", encoding="ascii")
    (out / "gerbers").mkdir()
    layers = []
    for layer, function in (("F_Cu", "Copper,L1,Top"), ("Edge_Cuts", "Profile")):
        (out / "gerbers" / (layer + ".gbr")).write_text("G04 test*", encoding="ascii")
        layers.append({"FileFunction": function, "Path": layer + ".gbr"})
    as_json(out / "gerbers/board-job.gbrjob", {"FilesAttributes": layers})


class FabricationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="fabloom-handoff-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "product"
        prep = subprocess.run([sys.executable, str(REPO_ROOT / "examples/env_sensor/prepare.py"), "A", str(self.root)],
                              capture_output=True)
        self.assertEqual(prep.returncode, 0, prep.stderr)
        self.board = self.root / "hardware/eda/board.kicad_pcb"
        self.board.write_text("103", encoding="ascii")
        self.board.with_suffix(".kicad_pro").write_text("{}", encoding="ascii")
        self.board.with_suffix(".kicad_sch").write_text("synthetic schematic", encoding="ascii")
        mech = self.root / "contracts/mechanical.json"
        self.contract = json.loads(mech.read_text(encoding="utf-8"))
        self.contract["edge_features"][0].update(opening_offset_board_xy_mm=[-3, 0],
                                                footprint_pose={"side": "top", "rotation_deg": 0})
        self.contract["mounting_holes"] = self.contract["mounting_holes"][:1]
        as_json(mech, self.contract)
        self.assertEqual(run_cli("codegen", str(self.root), "--python-bsp").returncode, 0)

    def capture(self, **fixture_placement):
        with patch.object(shutil, "which", return_value="kicad-cli"), patch.object(fabrication, "kicad", return_value="10.test"), \
                patch.object(fabrication, "export_evidence", side_effect=partial(fake_exports, **fixture_placement)):
            fabrication.capture(self.root, self.board.relative_to(self.root))
        archive = self.root / fabrication.ARCHIVE
        ident = json.loads((archive / "latest.json").read_text(encoding="utf-8"))["capture"]
        return archive / ident

    def verify(self, success=False):
        res = run_cli("verify", str(self.root), "--stage", "fabrication", "--json", use_node=True)
        self.assertEqual(res.returncode, 0 if success else 1, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["passed"], success)
        return {c["check"]: c for c in data["checks"]}

    def test_review_freshness_and_move(self):
        self.assertEqual(self.verify()["capture"]["status"], "missing")
        out = self.capture()
        self.assertEqual(self.verify()["engineering review"]["status"], "missing")
        review = self.root / "audit/fabrication-review.json"
        as_json(review, {"capture": out.name, "decision": "approved", "reviewer": "test fixture", "notes": "synthetic test"})
        fresh = self.verify(success=True)
        self.assertEqual(fresh["H1.drill_mm"]["actual_mm"], 2.2)
        self.assertEqual(fresh["J1.center_x_mm"]["delta_mm"], 0)
        self.assertEqual(fresh["J1.footprint_pose"]["actual"], {"side": "top", "rotation_deg": 0})
        self.board.write_text("105", encoding="ascii")
        self.assertEqual(self.verify()["source freshness"]["status"], "stale")
        new_out = self.capture()
        checks = self.verify()
        self.assertEqual(checks["J1.center_x_mm"]["delta_mm"], 2)
        self.assertEqual(checks["engineering review"]["status"], "stale")
        (new_out / "placements.csv").unlink()
        self.assertEqual(self.verify()["placements.csv"]["status"], "missing")
        self.assertTrue(out.is_dir())

    def test_changed_footprint_pose_blocks_old_opening_offset(self):
        for layer, degrees, side in (("F.Cu", 90, "top"), ("B.Cu", 0, "bottom")):
            with self.subTest(side=side, degrees=degrees):
                self.capture(j1_layer=layer, j1_rotation=degrees)
                checks = self.verify()
                self.assertEqual(checks["J1.footprint_pose"]["status"], "violation")
                self.assertEqual(checks["J1.footprint_pose"]["actual"], {"side": side, "rotation_deg": degrees})
                self.assertNotIn("J1.center_x_mm", checks)
                self.assertNotIn("J1.center_y_mm", checks)

    def test_footprint_pose_required_for_nonzero_offset(self):
        board_xml = self.capture(j1_layer="B.Cu", j1_rotation=270) / "board.xml"
        feature = self.contract["edge_features"][0]
        for invalid_pose in (None, {"side": "bottom"}, {"side": "other", "rotation_deg": 0}):
            with self.subTest(invalid_pose=invalid_pose):
                if invalid_pose is None:
                    feature.pop("footprint_pose")
                else:
                    feature["footprint_pose"] = invalid_pose
                checks = {c["check"]: c for c in fabrication.compare_geometry(board_xml, self.contract)}
                self.assertEqual(checks["J1.footprint_pose"]["status"], "missing")
                self.assertNotIn("J1.center_x_mm", checks)
        feature["footprint_pose"] = {"side": "bottom", "rotation_deg": -90}
        checks = fabrication.compare_geometry(board_xml, self.contract)
        self.assertTrue(all(c["status"] == "pass" for c in checks), checks)
        feature.pop("footprint_pose")
        feature.update(opening_offset_board_xy_mm=[0, 0], center_x_mm=3)
        checks = fabrication.compare_geometry(board_xml, self.contract)
        self.assertTrue(all(c["status"] == "pass" for c in checks), checks)
        self.assertTrue(any(c["check"] == "J1.center_x_mm" and c["actual_mm"] == 3 for c in checks))

    def test_failed_recapture_leaves_original_current(self):
        out = self.capture()
        with patch.object(shutil, "which", return_value="kicad-cli"), patch.object(fabrication, "kicad", return_value="10.test"), \
                patch.object(fabrication, "export_evidence", side_effect=ValueError("interrupted export")):
            with self.assertRaisesRegex(ValueError, "interrupted export"):
                fabrication.capture(self.root, self.board.relative_to(self.root))
        current = json.loads((out.parent / "latest.json").read_text(encoding="utf-8"))
        self.assertEqual(current["capture"], out.name)
        self.assertEqual({p.name for p in out.parent.iterdir()}, {out.name, "latest.json"})
        (out / "drc.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.verify()["drc.json"]["status"], "stale")

    def test_pointer_update_failure_preserves_published_capture(self):
        previous = self.capture()
        with patch.object(fabrication.os, "replace", side_effect=PermissionError("pointer is locked")):
            with self.assertRaisesRegex(PermissionError, "pointer is locked"):
                self.capture()
        self.assertEqual({p.name for p in previous.parent.iterdir()}, {previous.name, "latest.json"})
        self.assertEqual(fabrication.read_object(previous.parent / "latest.json")["capture"], previous.name)
        self.assertEqual(self.verify()["capture integrity"]["status"], "pass")

    def test_native_report_must_cover_connectivity_and_parity(self):
        report = self.root / "drc.json"
        base = {"$schema": "https://schemas.kicad.org/drc.v1.json", "kicad_version": "10.test", "source": self.board.name,
                "included_severities": ["error"], "violations": [], "schematic_parity": []}
        as_json(report, base)
        with self.assertRaises(KeyError):
            fabrication.native_result(report, "drc", self.board.name, "10.test")
        as_json(report, dict(base, unconnected_items=[{"severity": "error"}]))
        self.assertEqual(fabrication.native_result(report, "drc", self.board.name, "10.test")["status"], "violation")

    def test_malformed_inventory_has_json_diagnostic(self):
        out = self.capture()
        manifest_path = out / "manifest.json"
        manifest = fabrication.read_object(manifest_path)
        for field, value in (("inputs", []), ("outputs", {"erc.json": 1})):
            with self.subTest(field=field):
                as_json(manifest_path, dict(manifest, **{field: value}))
                as_json(out.parent / "latest.json", {"capture": out.name, "manifestSha256": fabrication.sha256(manifest_path)})
                self.assertIn(field, self.verify()["capture"]["detail"])

    def test_omitted_export_does_not_replace_current_capture(self):
        out = self.capture()

        def incomplete(cli, board, dest):
            fake_exports(cli, board, dest)
            (dest / "board.step").unlink()

        with patch.object(shutil, "which", return_value="kicad-cli"), patch.object(fabrication, "kicad", return_value="10.test"), \
                patch.object(fabrication, "export_evidence", side_effect=incomplete):
            with self.assertRaisesRegex(ValueError, "board.step"):
                fabrication.capture(self.root, self.board.relative_to(self.root))
        self.assertEqual(fabrication.read_object(out.parent / "latest.json")["capture"], out.name)

    def test_lost_models_and_deleted_python_bsp(self):
        out = self.capture()
        (self.root / "firmware/bsp/board_pins.py").unlink()
        self.assertEqual(self.verify()["generated files"]["status"], "stale")
        (out / "step-export.log").write_text("Could not add 3D model for J1.\n", encoding="utf-8")
        result = fabrication.step_result(out)
        self.assertEqual(result["status"], "missing")
        self.assertIn("J1", result["findings"][0])
