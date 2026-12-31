"""Portable and opt-in desktop checks for shared laboratory artwork."""
from pathlib import Path
import sys, os, json, math, shutil
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "examples"), str(ROOT / "src")]
from lab_variants import manifold, bath_cell
from layout import lab
from photoreactor.build import build
from swarm_primitives import validate_scene, plan_primitive_waves
from models.delivery_plan import DeliveryPlan


def test_native_runs_and_literal_reference():
    items = []
    label = lab.Part(items, "Source", 100, 52, 0.8).label(
        "Credit", 0, 0, 185, 18, "© 2026\nFe³⁺ H₂", paragraph_align="right"
    )
    assert label["text"] == "© 2026\nFe3+ H2"
    assert [r["start"] for r in label["runs"]] == [9, 10, 13]
    assert [r["shift"] > 0 for r in label["runs"]] == [True, True, False]
    art = dict(width=200, height=100, items=items)
    validate_scene(art)
    label["runs"][0]["length"] = 45
    with pytest.raises(ValueError, match="text run"):
        validate_scene(art)


@pytest.mark.parametrize("fixture", [manifold, bath_cell])
def test_portability(fixture):
    scene = fixture()
    validate_scene(scene)
    paths = [p for p in scene["items"] if p.get("port_refs")]
    for path in paths:
        start, end = path["port_refs"]
        for index, key in [(0, start), (-1, end)]:
            value = scene["ports"][key]
            assert path["points"][index] == (value["screen"] if isinstance(value, dict) else value)
    if fixture == manifold:
        assert scene["ports"]["inA"][0] == pytest.approx(505 - 193 * 1.06)
        assert scene["ports"]["B"][0] == pytest.approx(638 - 55 * 0.92 * 151 / 140)
    paths[0]["points"][-1] = [0, 0]
    with pytest.raises(ValueError, match="Disconnected"):
        validate_scene(scene)


def test_clip_is_not_a_painted_disk():
    scene = bath_cell()
    next(i for i in scene["items"] if i.get("clipping"))["fill"] = "#FFFFFF"
    with pytest.raises(ValueError, match="clipping"):
        validate_scene(scene)


@pytest.mark.parametrize("formula,angle", [("H2O", 104.5), ("CO2", 180), ("CH4", None)])
def test_motifs(formula, angle):
    items = []
    lab.molecule_model(lab.Part(items, "Model"), formula, 36)
    vectors = [p["points"][-1] for p in items if p["kind"] == "path"]
    if angle is None:
        assert len(set(map(tuple, vectors))) == 4
        assert len(items) == 9
    else:
        a, b = vectors
        c = sum(i * j for i, j in zip(a, b)) / (math.hypot(*a) * math.hypot(*b))
        assert math.degrees(math.acos(max(-1, min(1, c)))) == pytest.approx(angle)


def test_reproducible_build_and_swarm(tmp_path):
    a, b = tmp_path / "one", tmp_path / "two"
    scene = build(a)
    assert build(b) == scene
    for name in ("scene.json", "plan.json", "provenance.json"):
        assert (a / name).read_bytes() == (b / name).read_bytes()
    plan = json.loads((a / "plan.json").read_bytes())
    assert plan.pop("intent") == "scientific_redraw"
    DeliveryPlan.parse(plan)
    for intent in ("original_illustration", "scientific_redraw", "strict_reconstruction"):
        DeliveryPlan.parse(dict(plan, intent=intent))
    with pytest.raises(ValueError):
        DeliveryPlan.parse(dict(plan, intent="swarm"))
    assert "doi.org" in (a / "provenance.json").read_text("utf8")
    labels = [p["text"] for p in scene["items"] if p["kind"] == "text"]
    assert not any(
        token in " ".join(labels).lower()
        for token in ["doi", "©", "garcía", "ai-assisted", "cc by", "10.3390"]
    )
    assert "Flow\nHe + CO2 + H2O" in labels
    assert sum(bool(i.get("port_refs")) for i in scene["items"]) == 4
    assert any(len(i["group_path"]) >= 3 for i in scene["items"])
    waves = plan_primitive_waves(scene, 12)
    jobs = [job for wave in waves for job in wave]
    assert all(len(job["indices"]) == len(job["strokes"]) and all(job["strokes"]) for job in jobs)
    assert sorted(i for job in jobs for i in job["indices"]) == list(range(len(scene["items"])))


@pytest.mark.skipif(
    os.environ.get("ILLUSTRATOR_INTEGRATION") != "1", reason="Requires Illustrator desktop"
)
def test_reopened_lab_art(tmp_path):
    from render_artwork import render_artwork
    from renderer.delivery_audit import DesktopProbe
    from renderer.delivery_evidence import file_hash

    ai = tmp_path / "bath.ai"
    render_artwork(bath_cell(), ai, close_after_render=True)
    copy = tmp_path / "copy.ai"
    digest = file_hash(ai)
    shutil.copyfile(ai, copy)
    # Use the same verified inspection copy contract as the delivery audit.
    assert file_hash(copy) == digest
    probe = DesktopProbe(copy, tmp_path, disposable=True)
    with probe.client:
        try:
            doc = probe.run("open", expected_hash=digest)
            rows = doc["rows"]
            assert not doc["empty_layers"] and not doc["raster"] and not doc["placed"]
            assert sum(bool(row.get("clipped")) for row in rows) == 1
            assert not any("SWARM_SLOT" in row["name"] for row in rows)
            frame = next(row for row in rows if row["name"] == "SCI_TEXT_Caption_Label")
            assert frame["text"].splitlines() == ["H2O", "CO2"]
            assert [r[0] for r in frame["scripted"]] == [1, 6]
            assert all(r[1] < 0 for r in frame["scripted"])
        finally:
            probe.run("close")
    assert file_hash(ai) == file_hash(copy) == digest


def test_nested_conflicting_occlusion():
    from layout.occlusion import compile_spatial

    art = manifold()
    art["occlusions"] = [
        dict(back="Left_Tank_BodyWall", front="LineA_Pipe"),
        dict(front="Left_Valve_Knob", back="LineA_Pipe"),
    ]
    with pytest.raises(ValueError, match="Incompatible stacking"):
        compile_spatial(art)


def test_cursor_moves_from_previous_stroke():
    from unittest.mock import MagicMock
    from swarm_overlay import SwarmOverlay

    overlay = SwarmOverlay.__new__(SwarmOverlay)
    overlay.origins = {0: (0, 0)}
    overlay.positions = {}
    overlay.wave = None
    overlay.wave_start = 0
    overlay.wave_seconds = 2
    overlay.canvas = MagicMock()
    overlay.point = lambda x, y: (x, y)
    strokes = [[[0.1, 0.2], [0.25, 0.2]], [[0.6, 0.5], [0.7, 0.9]]]
    overlay.draw_cursor(
        dict(agent=0, compact=True, bounds=[0, 0, 1, 1], trace=strokes[0], strokes=strokes), 1
    )
    assert overlay.positions[0] == (0.25, 0.2)


def test_non_windows_prepares_but_does_not_open_com(tmp_path, monkeypatch):
    import swarm_draw
    from unittest.mock import patch

    source = tmp_path / "scene.json"
    source.write_text(json.dumps(manifold()), encoding="utf8")
    args = ["swarm_draw", "--scene-json", str(source), "--output-dir"]
    # Both supported desktop platforms can validate without starting a worker.
    with patch.object(sys, "platform", "darwin"), patch.object(swarm_draw, "render") as worker:
        monkeypatch.setattr(sys, "argv", args + [str(tmp_path / "mac"), "--validate-only"])
        assert swarm_draw.main() == 0
        worker.assert_not_called()
    # Linux supports standalone SVG but has no native presentation bridge.
    with patch.object(sys, "platform", "linux"), patch.object(swarm_draw, "render") as worker:
        monkeypatch.setattr(sys, "argv", args + [str(tmp_path / "offline"), "--validate-only"])
        assert swarm_draw.main() == 0
        monkeypatch.setattr(sys, "argv", args + [str(tmp_path / "live")])
        with pytest.raises(SystemExit) as exc:
            swarm_draw.main()
        assert exc.value.code == 2
        worker.assert_not_called()


def test_receipt_rejects_lost_scripts_clips_and_slots():
    from renderer.delivery_audit import _run_native_findings

    run = dict(
        native_features={
            "caption": dict(runs=[dict(start=1, length=1, shift=-2)]),
            "lens": dict(clipping=True, groups=["Glass"]),
        }
    )
    rows = [
        dict(name="caption", id="0", parent=None, kind="TextFrame", scripted=[[1, -2, 9]]),
        dict(name="lens", id="1", parent="2", kind="PathItem", paths=[dict(clipping=True)]),
        dict(name="SCI_GROUP_Glass", id="2", parent=None, kind="GroupItem", clipped=True),
    ]
    assert not _run_native_findings(run, dict(rows=rows))
    rows[0]["scripted"] = []
    rows[2]["clipped"] = False
    rows.append(dict(name="SWARM_SLOT00000", id="3", parent=None, kind="GroupItem"))
    findings = _run_native_findings(run, dict(rows=rows))
    assert sorted(i["code"] for i in findings) == ["NATIVE_FEATURE_CHANGED"] * 2 + [
        "UNRELEASED_SWARM_SLOTS"
    ]


def test_source_and_plan_must_agree(tmp_path):
    from artwork_execution import prepare_artwork

    build(tmp_path / "job")
    source = json.loads((tmp_path / "job/scene.json").read_bytes())
    source["intent"] = "strict_reconstruction"
    with pytest.raises(ValueError, match="intent"):
        prepare_artwork(source, tmp_path / "job/plan.json")
