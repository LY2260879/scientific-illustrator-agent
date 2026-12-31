"""Interrupted private edit probes only. No retry of drawing or transport errors."""
import os
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"src"), str(ROOT/"examples")]
from renderer.delivery_audit import DesktopProbe, file_hash, finish_probes


@pytest.mark.parametrize("mode", ["once", "always", "other", "changed", "cancel", "wrong_target", "original", "compound", "persistent_compound"])
def test_interrupted_edit(tmp_path, mode):
    ai = tmp_path/"copy.ai"
    ai.write_bytes(b"original")
    digest = file_hash(ai)
    p = DesktopProbe(ai, tmp_path, disposable=mode != "original")
    p.client = Mock(available=True)
    native = dict(rows=[dict(id="0", parent=None, name="Label", kind="TextFrame", text="H2O", editable=True)])
    requests = [dict(id=str(i), operation=op, part="p")
                for i, op in enumerate(["move", "edit_text", "scale"])]
    rows = [dict(r, passed=True, restored=True) for r in requests]
    error = dict(rows[1], passed=False, restored=False, stage="restore")
    if mode != "other":
        error["host_code"] = 1346458189
    if "compound" in mode:
        error.update(error="1346458189 PARM / restore: 1346458189 PARM",
                     write_failure={"error": "1346458189 PARM"}, restore_failure={"error": "1346458189 PARM"})
    calls, events = [], []

    def execute(action, **extra):
        calls.append(action)
        if len(calls) == 1:
            return [rows[0], error]
        if action == "close" and mode == "changed":
            ai.write_bytes(b"changed")
        if action == "open":
            return native if mode != "wrong_target" else dict(rows=[])
        if action == "test":
            assert extra["probes"] == requests[1:]
            return [error] if mode in ("always", "persistent_compound") else rows[1:]

    p._once = execute

    def observe():
        return p.observations(requests, native=native, expected_hash=digest,
                              cancel=lambda: mode == "cancel", events=events)

    if mode in ("changed", "cancel", "wrong_target"):
        with pytest.raises(InterruptedError if mode == "cancel" else ValueError):
            observe()
        assert calls.count("test") == 1 and events[0]["status"] == "aborted"
    else:
        results = observe()
        assert bool(finish_probes(requests, [], results)) == (mode not in ("once", "compound"))
        if mode in ("other", "original"):
            assert not events and calls == ["test"]
        else:
            assert calls == ["test", "close", "open", "test"]
            assert events[0]["status"] == ("recovered" if mode in ("once", "compound") else "failed")

@pytest.mark.skipif(os.getenv("ILLUSTRATOR_INTEGRATION") != "1", reason="Requires Illustrator desktop")
@pytest.mark.parametrize("persistent", [False, True])
@pytest.mark.parametrize("fault", ["single", "compound", "mixed"])
def test_real_edit_interrupted_after_write(tmp_path, persistent, fault):
    """Throw after inserting Q, while the disposable document is still dirty."""
    from render_artwork import render_artwork
    from shutil import copyfile

    scene = dict(width=200, height=90, items=[
        dict(id="ColumnLabel", layer="Labels", kind="text", x=20, y=20, width=160, height=50,
             text="Adsorption column", font="ArialMT", size=14, fill="#174056")])
    ai = tmp_path/"original.ai"
    render_artwork(scene, ai, close_after_render=True)
    digest = file_hash(ai)
    clone = tmp_path/"inspection.ai"
    copyfile(ai, clone)
    probe = DesktopProbe(clone, tmp_path, disposable=True)
    original = probe.script
    if fault == "single":
        marker = "row.stage = 'check insertion';"
        injected = marker + "throw Error('1346458189 PARM after write');"
    else:
        marker = "frame.contents=value;"
        injected = marker + "throw Error('1346458189 PARM after write');"
        if fault == "mixed":
            injected = marker + "throw Error(value.slice(-1)==='Q'?'1346458189 PARM':'restore mismatch');"
    assert original.count(marker) == 1
    probe.script = original.replace(marker, injected)
    execute = probe._once

    def once(action, **kwargs):
        if action == "close" and not persistent:
            probe.script = original
        return execute(action, **kwargs)

    probe._once = once
    events = []
    with probe.client:
        try:
            native = probe.run("open")
            assert len(native["rows"]) == 1
            request = dict(id="ColumnLabel/art:edit_text", operation="edit_text", targets=["0"], part="label")
            rows = probe.observations([request], native=native, expected_hash=digest, events=events)
        finally:
            if probe.client.available:
                probe.run("close")
    assert file_hash(ai) == file_hash(clone) == digest
    if fault == "mixed":
        assert not events and "restore mismatch" in rows[0]["restore_failure"]["error"]
        assert finish_probes([request], [], rows)
        return
    assert len(events) == 1 and events[0]["retries"] == 1
    if fault == "compound":
        assert "PARM" in events[0]["first"]["restore_failure"]["error"]
        assert "PARM" in events[0]["first"]["write_failure"]["error"]
        assert events[0]["reopened_verified"]
    assert "after write" in events[0]["first"]["error"]
    assert events[0]["status"] == ("failed" if persistent else "recovered")
    assert bool(finish_probes([request], [], rows)) == persistent


@pytest.mark.parametrize("mode", ["cancel", "changed", "changed_after", "persistent", "windows", "original"])
def test_partial_palette_fails_closed(tmp_path, monkeypatch, mode):
    from renderer.delivery_audit import MAX_GRADIENT_REOPENS
    from illustrator.com_client import IllustratorError

    monkeypatch.setattr(sys, "platform", "win32" if mode == "windows" else "darwin")
    ai = tmp_path / "inspection.ai"
    ai.write_bytes(b"initial")
    probe = DesktopProbe(ai, tmp_path, disposable=mode != "original")
    calls = []

    def execute(action, **options):
        calls.append(action)
        if action == "close":
            if mode == "changed":
                ai.write_bytes(b"changed")
            return
        if mode == "changed_after" and "previous_palette" in options:
            ai.write_bytes(b"changed")
            return {"rows": []}
        return {"incomplete_palette": [{"index": 0, "name": "one", "fill": None}]}

    probe._once = execute
    error = {"cancel": InterruptedError, "persistent": IllustratorError}.get(mode, ValueError)
    with pytest.raises(error):
        probe.run("open", expected_hash=file_hash(ai), cancel=lambda: mode == "cancel")
    retries = {"changed_after": 1, "persistent": MAX_GRADIENT_REOPENS}.get(mode, 0)
    assert calls.count("open") == retries + 1 and set(calls) <= {"open", "close"}


@pytest.mark.skipif(sys.platform != "darwin" or os.getenv("ILLUSTRATOR_INTEGRATION") != "1",
                    reason="Requires Illustrator on macOS")
def test_complementary_mac_gradient_reads(tmp_path):
    """Neither open can supply all definitions. Each path still owns its transform."""
    from shutil import copyfile
    from render_artwork import render_artwork

    stops = [dict(offset=0, color="#123456"), dict(offset=100, color="#abcdef", opacity=45)]
    items = [dict(id="Disk"+str(x), kind="ellipse", layer="Art", x=x, y=10, width=40, height=40,
                  gradient=dict(type="radial", center=[x + 15, 25], stops=stops)) for x in (10, 60)]
    items.append(dict(id="Ramp", kind="rect", layer="Art", x=110, y=10, width=40, height=40,
                      gradient=dict(start=[110, 10], end=[150, 10],
                                    stops=[dict(offset=0, color="#334455"), dict(offset=100, color="#445566")])))
    ai, clone = tmp_path / "original.ai", tmp_path / "copy.ai"
    render_artwork(dict(width=160, height=60, items=items), ai, close_after_render=True)
    digest = file_hash(ai)
    copyfile(ai, clone)
    probe = DesktopProbe(clone, tmp_path, disposable=True)
    marker = "function definition(gradient) {"
    assert probe.script.count(marker) == 1
    probe.script = probe.script.replace(marker, marker + """
        var ramp = app.activeDocument.pathItems.getByName('SCI_PATH_Ramp').fillColor.gradient;
        if ((gradient === ramp) !== !!config.previous_palette) throw Error('1346458189 (MRAP)');
    """)
    with probe.client:
        try:
            native = probe.run("open", expected_hash=digest)
        finally:
            if probe.client.available:
                probe.run("close")
    assert file_hash(ai) == file_hash(clone) == digest
    assert native["gradient_readback"]["copy_sha256"] == digest
    paths = {r["name"]: r["paths"][0] for r in native["rows"] if "paths" in r}
    assert paths["SCI_PATH_Ramp"]["opaque_gradient_fill"]
    for x in (10, 60):
        disk = paths["SCI_PATH_Disk" + str(x)]
        assert not disk["opaque_gradient_fill"]
        assert disk["gradient"]["origin"] == pytest.approx([x + 15, 25], abs=1.001)
        assert [(s["color"], s["opacity"]) for s in disk["gradient"]["stops"]] == [
            ("#123456", 100), ("#abcdef", 45)]
