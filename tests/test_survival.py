"""Java 1.20.1 survival admission through Python and executable entry points."""

import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import nbtlib as nbt

from build_everything import Scene, bridge, project
from build_everything.observer import Observer
from build_everything.render import mesh_payload, render
from build_everything.survival import SurvivalError, coverage
from build_everything.verify import audit, digest


def design(cells):
    draft = Scene()
    for xyz, block in cells.items():
        draft.put(xyz, block)
    return draft


def cli(*args, cwd):
    repo = str(Path(__file__).resolve().parents[1])
    search_path = os.pathsep.join(filter(None, (repo, os.environ.get("PYTHONPATH"))))
    return subprocess.run(
        [sys.executable, "-m", "build_everything", *map(str, args)],
        cwd=cwd,
        env={**os.environ, "PYTHONPATH": search_path},
        check=False,
        capture_output=True,
        text=True,
        timeout=45,
    )


def rules(report):
    return {
        (tuple(issue["position"]), issue["rule"]): issue for issue in report["issues"]
    }


class Survival(unittest.TestCase):
    def reject(self, draft, site="air"):
        with self.assertRaises(SurvivalError) as failed:
            draft.commit(site=site)
        report = failed.exception.report
        self.assertEqual(report["version"], "Java 1.20.1")
        self.assertEqual(report["site"], site)
        self.assertTrue(report["vanilla_checked"])
        return report

    def test_legacy_slab_powered_upper_half_and_glass_do_not_escape(self):
        scene = design(
            {
                (0, 0, 0): "petrified_oak_slab",
                (2, 0, 0): "stone",
                (2, 1, 0): "oak_door",
                (2, 2, 0): "oak_door[half=upper]",
                (3, 2, 0): "redstone_block",
                (5, 0, 0): "grass_block",
                (6, 0, 0): "dirt",
                (6, 1, 0): "glass",
                (8, 0, 0): "oak_slab[type=double,waterlogged=true]",
            }
        )
        findings = rules(self.reject(scene))
        for key in [
            ((0, 0, 0), "unavailable"),
            ((2, 2, 0), "power"),
            ((6, 0, 0), "spread"),
            ((8, 0, 0), "dry_double"),
        ]:
            self.assertIn(key, findings)
        self.assertEqual(
            findings[((2, 2, 0), "power")]["neighbor"]["position"], (3, 2, 0)
        )

    def test_coverage_totals_include_unknowns(self):
        result = coverage()
        self.assertEqual(result["version"], "Java 1.20.1")
        self.assertEqual(result["ids"], 1003)
        self.assertEqual(sum(result["states"].values()), 24135)
        self.assertGreater(result["states"]["unmodeled"], 0)

    def test_reachable_floating_solids_multiple_soils_and_atomic_multiblocks(self):
        scene = design(
            {
                (-8, 5, 0): "stone",
                (-5, 0, 0): "coarse_dirt",
                (-5, 1, 0): "dandelion",
                (-3, 0, 0): "rooted_dirt",
                (-3, 1, 0): "grass",
                (-1, 0, 0): "podzol",
                (-1, 1, 0): "poppy",
                (1, 0, 0): "stone",
                (1, 1, 0): "sand",
                (3, 0, 0): "iron_block",
                (4, 0, 0): "redstone_block",
                (6, 1, 0): "oak_door",
                (6, 2, 0): "oak_door[half=upper]",
                (6, 0, 0): "stone",
                (8, 1, 0): "red_bed[facing=south,part=foot]",
                (8, 1, 1): "red_bed[facing=south,part=head]",
                (8, 0, 0): "stone",
                (8, 0, 1): "stone",
                (10, 1, 0): "wall_torch[facing=east]",
                (9, 1, 0): "stone",
            }
        )
        committed = scene.commit(site="air")
        self.assertEqual(committed.report["verdict"], "可达")
        self.assertEqual(
            committed.report["counts"], {"invalid": 0, "unknown": 0, "reachable": 20}
        )

    def test_batch_diagnostics_gravity_plants_pairs_and_power(self):
        scene = design(
            {
                (0, 6, 0): "sand",
                (2, 1, 0): "dandelion",
                (4, 0, 0): "stone",
                (4, 1, 0): "grass",
                (6, 0, 0): "stone",
                (6, 1, 0): "oak_door",
                (8, 0, 0): "stone",
                (8, 1, 0): "red_bed[facing=south,part=foot]",
                (10, 1, 0): "wall_torch[facing=east]",
                (12, 0, 0): "tnt",
                (13, 0, 0): "redstone_block",
                (15, 0, 0): "barrier",
            }
        )
        report = self.reject(scene)
        self.assertEqual(report["verdict"], "违规")
        by_rule = rules(report)
        for xyz, rule, block, neighbor in (
            ((0, 6, 0), "gravity", "minecraft:sand", ((0, 5, 0), "minecraft:air")),
            ((2, 1, 0), "support", "minecraft:dandelion", ((2, 0, 0), "minecraft:air")),
            ((4, 1, 0), "support", "minecraft:grass", ((4, 0, 0), "minecraft:stone")),
            ((6, 1, 0), "pair", "minecraft:oak_door", ((6, 2, 0), "minecraft:air")),
            ((8, 1, 0), "pair", "minecraft:red_bed", ((8, 1, 1), "minecraft:air")),
            (
                (10, 1, 0),
                "support",
                "minecraft:wall_torch",
                ((9, 1, 0), "minecraft:air"),
            ),
            (
                (12, 0, 0),
                "power",
                "minecraft:tnt",
                ((13, 0, 0), "minecraft:redstone_block"),
            ),
            ((15, 0, 0), "unavailable", "minecraft:barrier", None),
        ):
            with self.subTest(position=xyz, rule=rule):
                issue = by_rule[(xyz, rule)]
                self.assertEqual(issue["verdict"], "违规")
                self.assertTrue(issue["block"].startswith(block))
                for key in ("why", "fix", "expected"):
                    self.assertTrue(issue[key], issue)
                if rule in ("support", "gravity"):
                    self.assertNotEqual(issue["expected"], "minecraft:air")
                if neighbor is not None:
                    self.assertEqual(
                        issue["neighbor"], dict(zip(("position", "block"), neighbor))
                    )
        self.assertIn("check FILE --site air", report["retry"])

    def test_fail_closed_for_dynamics_missing_context_and_no_engine(self):
        scene = design(
            {
                (0, 1, 0): "water",
                (2, 1, 0): "tnt",
                (4, 1, 0): "sculk_sensor",
            }
        )
        report = self.reject(scene)
        self.assertEqual(report["verdict"], "待查")
        self.assertEqual(report["counts"], {"invalid": 0, "unknown": 3, "reachable": 0})
        self.assertIn(((0, 1, 0), "liquid"), rules(report))
        self.assertIn(((2, 1, 0), "redstone"), rules(report))
        self.assertTrue(any(position == (4, 1, 0) for position, _ in rules(report)))

        report = self.reject(design({(0, 1, 0): "dandelion"}), site="unknown")
        self.assertEqual(report["verdict"], "待查")
        self.assertIn(((0, 1, 0), "context"), rules(report))
        with (
            patch(
                "build_everything.survival.checks",
                side_effect=RuntimeError("test engine unavailable"),
            ),
            self.assertRaises(SurvivalError) as failed,
        ):
            design({(0, 0, 0): "stone"}).commit(site="air")
        report = failed.exception.report
        self.assertFalse(report["vanilla_checked"])
        self.assertEqual(report["counts"]["reachable"], 0)
        self.assertEqual(report["issues"][0]["rule"], "engine")

    def test_draft_public_apis_stop_before_creating_rust_frames_or_exports(self):
        draft = design({(0, 1, 0): "sand"})
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / "images"
            with patch("build_everything.render.prepare") as prepare:
                with self.assertRaisesRegex(TypeError, "Uncommitted scene"):
                    render(draft, out)
                prepare.assert_not_called()
            with self.assertRaisesRegex(TypeError, "Uncommitted scene"):
                mesh_payload(draft, Path("unused"), 64)
            self.assertFalse(hasattr(draft, "export"))
            self.assertFalse(out.exists())

    def test_remove_preexisting_support_preserves_previous_run_and_blocks_submit(self):
        source = """
from build_everything import Scene

def build(base=None, replacement='coarse_dirt'):
    if base:
        from build_everything.project import load_verified
        draft = load_verified(base).edit()
    else:
        draft = Scene()
        draft.put((1, 1, 1), 'dandelion')
    draft.put((1, 0, 1), replacement)
    return draft
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script, out = root / "build.py", root / "out"
            script.write_text(source)
            first = project.build(script, out, size=64, site="air")
            previous = out.resolve()
            projection = out / "scene.litematic"
            data = projection.read_bytes()
            previous_png = (out / "front.png").read_bytes()
            project.assert_current(projection, data)
            base = str(previous / "scene.litematic")
            params = {"base": base, "replacement": "air"}
            jobs = root / "jobs"
            with (
                patch.object(bridge, "JOBS", jobs),
                patch.object(bridge, "subprocess") as launch,
            ):
                with patch.object(
                    project, "render", wraps=project.render
                ) as render_spy:
                    with self.assertRaises(SurvivalError) as failure:
                        project.build(script, out, params=params, size=64, site="air")
                    render_spy.assert_not_called()
                    finding = rules(failure.exception.report)[((1, 1, 1), "support")]
                    self.assertEqual(
                        finding["neighbor"],
                        {"position": (1, 0, 1), "block": "minecraft:air"},
                    )
                    self.assertEqual(out.resolve(), previous)
                    self.assertEqual(projection.read_bytes(), data)
                    self.assertEqual((out / "front.png").read_bytes(), previous_png)
                    self.assertEqual(list(previous.parent.glob("run-*")), [previous])

                    with self.assertRaisesRegex(ValueError, "Stale or changed build"):
                        project.assert_current(projection, data)
                    with self.assertRaisesRegex(ValueError, "Stale or changed build"):
                        bridge.enqueue(projection, 1, (0, 50, 0))
                    launch.Popen.assert_not_called()
                    self.assertFalse(jobs.exists())

                    params["replacement"] = "rooted_dirt"
                    repaired = project.build(
                        script, out, params=params, size=64, site="air"
                    )
                    render_spy.assert_called_once()
                self.assertNotEqual(first["sha256_scene"], repaired["sha256_scene"])
                self.assertNotEqual(out.resolve(), previous)
                project.assert_current(projection, projection.read_bytes())
                queued = bridge.enqueue(projection, 1, (0, 50, 0))
                self.assertEqual(queued["phase"], "queued")
                launch.Popen.assert_called_once()

    def test_cli_nonzero_reports_and_new_artifacts_are_absent(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = root / "build.py"
            script.write_text(
                "from build_everything import Scene\n"
                "def build():\n"
                "    s = Scene()\n"
                "    s.box((0, 1, 0), (7, 1, 0), 'sand')\n"
                "    return s\n"
            )
            out = root / "review"
            result = cli(
                "build", script, "--site", "air", "--out", out, "--size", 64, cwd=root
            )
            self.assertNotEqual(result.returncode, 0, result)
            summary = json.loads(result.stderr.splitlines()[-1])["report"]
            report = json.loads(Path(summary["report_path"]).read_text())
            self.assertEqual(report["version"], "Java 1.20.1")
            self.assertEqual(report["counts"]["invalid"], 8)
            self.assertEqual(len(report["issues"]), 8)
            self.assertEqual(report["retry"]["site"], "air")
            self.assertIsNone(report["retained"])
            self.assertFalse(out.exists())
            store = root / "review.runs"
            self.assertFalse(list(store.glob("run-*")))
            self.assertEqual(
                json.loads((store / "attempt.json").read_text())["status"], "failed"
            )

    def test_cli_structures_bad_id_property_and_input_type(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script, out = root / "build.py", root / "out"
            for pos, block, rule, explanation in (
                ((3, 4, 5), "stoon", "registry", "unknown ID"),
                ((3, 4, 5), "oak_log[axis=t]", "registry", "Choose"),
                ((3, 4, 5), False, "registry", "expected a block string"),
                ((3, 4.5, 5), "stone", "position", "three integer coordinates"),
            ):
                with self.subTest(position=pos, block=block):
                    script.write_text(
                        "from build_everything import Scene\n"
                        "def build():\n"
                        "    s = Scene()\n"
                        f"    s.put({pos!r}, {block!r})\n"
                        "    return s\n"
                    )
                    result = cli(
                        "build", script, "--site", "air", "--out", out, cwd=root
                    )
                    self.assertNotEqual(result.returncode, 0, result)
                    summary = json.loads(result.stderr.splitlines()[-1])["report"]
                    report = json.loads(Path(summary["report_path"]).read_text())
                    issue = report["issues"][0]
                    self.assertEqual(report["version"], "Java 1.20.1")
                    self.assertEqual(issue["rule"], rule)
                    self.assertEqual(
                        issue["position"],
                        list(pos) if rule == "registry" else repr(pos),
                    )
                    self.assertIn(explanation, issue["why"])
                    self.assertTrue(issue["fix"])
                    self.assertFalse(out.exists())

    def test_matching_observer_receipt_cannot_authorize_invalid_survival(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "scene.litematic"
            valid = design(
                {
                    (0, 0, 0): "coarse_dirt",
                    (0, 1, 0): "dandelion",
                }
            ).commit(site="air")
            valid.export(path)
            model = nbt.File.parse(io.BytesIO(gzip.decompress(path.read_bytes())))
            palette = model["Regions"]["Main"]["BlockStatePalette"]
            soil = next(
                block for block in palette if block["Name"] == "minecraft:coarse_dirt"
            )
            soil["Name"] = nbt.String("minecraft:stone")
            output = io.BytesIO()
            model.write(output)
            data = gzip.compress(output.getvalue())
            snapshot = audit(data)
            path.write_bytes(data)
            (root / "result.json").write_text(
                json.dumps(
                    {
                        "version": "Java 1.20.1",
                        "artifact_sha256": hashlib.sha256(data).hexdigest(),
                        "sha256_scene": digest(snapshot),
                    }
                )
            )

            with patch("build_everything.observer.prepare") as prepare:
                with self.assertRaises(SurvivalError):
                    Observer(path, 64)
                prepare.assert_not_called()

            findings = root / "findings.json"
            checked = cli(
                "check", path, "--site", "air", "--report", findings, cwd=root
            )
            self.assertNotEqual(checked.returncode, 0, checked)
            report = json.loads(findings.read_text())
            self.assertEqual(report["issues"][0]["rule"], "support")
            self.assertEqual(
                report["issues"][0]["neighbor"]["block"], "minecraft:stone"
            )
            copy = root / "copy.litematic"
            audited = cli("audit", path, "--site", "air", "--save", copy, cwd=root)
            self.assertNotEqual(audited.returncode, 0, audited)
            self.assertFalse(copy.exists())
