"""Targeted regression tests for shared renderer, assemblies and lab boundaries."""
import sys
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "examples")]
from test_component_geometry import DESKTOP
from test_delivery_audit import inspect, part, plan, rect, shape
from illustrator.guarded_client import GuardedIllustratorClient
from layout import lab
from models.delivery_plan import DeliveryPlan
from pen_motion import pen_plan, gesture_frames
from swarm_primitives import (validate_scene, installation_script, draw_primitive_wave,
                              finish_scene, verify_scene)


def test_boundaries_before_mutation():
    items = []
    p = lab.Part(items, "Device")
    for value in ("", " \n", None):
        with pytest.raises(ValueError, match="Gas label"):
            lab.gas_bottle(p, 120, 300, "#FFFFFF", value)
    for pitch in (0, float("inf"), float("nan"), 1000):
        with pytest.raises(ValueError):
            lab.controller(p, "12", channels=1, pitch=pitch)
    assert not items
    with pytest.warns(UserWarning):
        lab.gas_bottle(p, 120, 300, "#FFFFFF", "Compressed Dry Air")
    assert lab.scientific_text("xᵢ yⁿ", 20)[0] == "xi yn"


@pytest.mark.parametrize("slope", [.25, .68, 1.2])
@pytest.mark.parametrize("mirror", [True, False])
def test_port_and_floor_projection(slope, mirror):
    items = []
    p = lab.Part(items, "Assembly", 70, 41, .75, mirror=mirror, slope=slope)
    _, outlet, _ = lab.reactor(p, 420, 180, depth=40, port_y=.93)
    by_id = {i["id"]: i for i in items}
    x, y = outlet
    depth = abs(x - p.x) / p.s - 69 - 420
    assert 0 <= depth <= 40
    assert (y - p.y) / p.s + 12 <= 180 - depth * slope + 1e-6
    a, b = by_id["Assembly_Floor"]["points"][:2]
    assert abs(b[0] - a[0]) * slope == pytest.approx(a[1] - b[1])
    assert b in by_id["Assembly_ReturnWall"]["points"]


def test_group_identity_and_aggregate_coverage():
    scene = dict(width=120, height=80, items=[])
    for layer in ("Labels", "Equipment"):
        lab.Part(scene["items"], "Cell", layer=layer).box(layer, 0, 0, 10, 10, "#FFFFFF")
    with pytest.raises(ValueError, match="Ambiguous"):
        validate_scene(scene)
    raw = dict(plan(part("Piece")), assembly_probes={"figure": ["move", "scale"]})
    leaf = dict(shape("Piece", 1, rect(1, 1, 8, 8)), parent="0")
    root = dict(id="0", parent=None, name="SCI_GROUP_figure", kind="GroupItem", editable=True)
    assert inspect(raw, root, leaf)[4][-1]["targets"] == ["0"]
    for rows in [(root, leaf, dict(root, id="2")), (root, dict(leaf, parent=None))]:
        assert "ASSEMBLY_UNRESOLVED" in [i["code"] for i in inspect(raw, *rows)[3]]
    with pytest.raises(ValueError):
        DeliveryPlan.parse(dict(raw, assembly_probes={"unknown": ["move"]}))


def test_unpainted_mask_commits_without_ink():
    scene = dict(width=200, height=150, items=[])
    lab.lens_field(lab.Part(scene["items"], "Glass", 100, 75), 50, [])
    mark = next(m for m in pen_plan(scene, 3, 40) if scene["items"][m["index"]].get("clipping"))
    assert mark["width"] == 0
    assert list(gesture_frames(mark))[-1]["phase"] == "commit"


def paint_scene():
    scene = dict(width=180, height=80, items=[])
    p = lab.Part(scene["items"], "Samples")
    for i in range(3):
        p.box("Paint" + str(i), 10 + 50 * i, 10, 40, 55, ("#FFEEDD", "#778899", "#003344"))
    scene["items"][-1]["gradient"]["independent"] = True
    return scene


@DESKTOP
@pytest.mark.parametrize("stage,limit", [("read", 2), ("partial", 1), ("read", 3), ("other", 1)])
def test_private_swatch_faults(stage, limit):
    scene = paint_scene()
    key = "Paint" + uuid4().hex
    install = installation_script(scene, key)
    marker = "var missing =" if stage != "partial" else "if (gradient.gradientStops.length !== spec.stops.length)"
    message = "invalid input" if stage == "other" else "1346458189 (PARM)"
    fault = ('var test=$.global["' + key + '"]; if(current==="Samples_Paint2" && '
             '(test.faults=(test.faults||0)+1)<=' + str(limit) + ')throw Error("' + message + '");')
    assert install.count(marker) == 1
    with GuardedIllustratorClient() as client:
        client.create_document(180, 80)
        client.lock_active_document()
        try:
            count = lambda: int(client.execute_jsx('String(app.activeDocument.gradients.length);'))
            initial = count()
            client.execute_jsx(install.replace(marker, fault + marker))
            draw_primitive_wave(client, scene, key, [0, 1], 2, 0)
            assert count() == initial + 1
            if limit == 3 or stage == "other":
                with pytest.raises(RuntimeError, match=f"attempt {limit} .*cleanup=removed"):
                    draw_primitive_wave(client, scene, key, [2], 3, 0)
                assert count() == initial + 1
                assert client.execute_jsx('String($.global["'+key+'"].total);') == "2"
            else:
                result = draw_primitive_wave(client, scene, key, [2], 3, 0)
                assert f"attempt {limit+1}" in result
                assert count() == initial + 2
                finish_scene(client, key)
                assert verify_scene(client, scene)["path_items"] == 3
                changed = client.execute_jsx("""(function(){
                    var paths=app.activeDocument.pathItems;
                    function stop(i){return paths.getByName('SCI_PATH_Samples_Paint'+i).fillColor.gradient.gradientStops[0];}
                    var c=new RGBColor();c.red=12;c.green=99;c.blue=88;stop(0).color=c;
                    return [Math.round(stop(0).color.red),Math.round(stop(1).color.red),Math.round(stop(2).color.red)].join(',');
                })();""")
                assert changed == "12,12,255"
        finally:
            client.execute_jsx('delete $.global["'+key+'"];app.activeDocument.close(SaveOptions.DONOTSAVECHANGES);"closed";')
            client.release_active_document()

@DESKTOP
def test_irrecoverable_resource_replaces_only_empty_palette(monkeypatch):
    import swarm_primitives as primitives

    scene = paint_scene()
    key = "Palette" + uuid4().hex
    attempts = []

    def injected(scene, key, **options):
        script = installation_script(scene, key, **options)
        attempts.append(len(options["failures"]))
        if len(attempts) == 1:
            script = script.replace("var missing = spec.stops.length",
                                    'throw Error("1346458189 (PARM)");var missing = spec.stops.length')
            script = script.replace("gradient.remove();", 'throw Error("invalid gradient handle");')
        return script

    monkeypatch.setattr(primitives, "installation_script", injected)
    with GuardedIllustratorClient() as client:
        client.create_document(180, 80)
        client.lock_active_document()
        try:
            count = client.execute_jsx("String(app.documents.length);")
            primitives.initialize_scene(client, scene, key, fresh=True, locked=True)
            assert client.execute_jsx("String(app.documents.length);") == count
            assert client.execute_jsx("String(app.activeDocument.pathItems.length);") == "0"
            assert attempts[:2] == [0, 1]
            result = draw_primitive_wave(client, scene, key, [0, 1, 2], 3, 0)
            assert "invalid gradient handle" in result
            finish_scene(client, key)
            assert verify_scene(client, scene)["path_items"] == 3
        finally:
            client.execute_jsx('delete $.global["'+key+'"];app.activeDocument.close(SaveOptions.DONOTSAVECHANGES);"closed";')
            client.release_active_document()


@pytest.mark.parametrize("mode", ["retry", "changed", "cancel", "edit"])
def test_probe_retry_is_read_only_and_hash_bound(tmp_path, mode):
    from unittest.mock import Mock
    from renderer.delivery_audit import DesktopProbe
    from illustrator.com_client import IllustratorError

    copy = tmp_path / "copy.ai"
    copy.write_bytes(b"original")
    probe = DesktopProbe(copy, tmp_path)
    probe.client = Mock(available=True)
    calls = []

    def execute(action):
        calls.append(action)
        if len(calls) == 1:
            raise IllustratorError("bad proxy", code="ILLUSTRATOR_PARM")
        if action == "close" and mode == "changed":
            copy.write_bytes(b"other")
        return {}

    probe._once = execute
    if mode == "retry":
        assert probe.run("open")["inspection_retry"] == "bad proxy"
        assert calls == ["open", "close", "open"]
    elif mode == "edit":
        with pytest.raises(IllustratorError):
            probe.run("test")
        assert calls == ["test"]
    else:
        with pytest.raises(InterruptedError if mode == "cancel" else ValueError):
            probe.run("open", cancel=lambda: mode == "cancel")
        assert calls == ["open", "close"]
