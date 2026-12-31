"""Release-boundary regressions. Desktop cases use only newly created documents."""
from uuid import uuid4

import pytest

from test_release_remediation import DESKTOP, GuardedIllustratorClient, paint_scene
from test_delivery_audit import part, plan, rect, shape
from illustrator.com_client import IllustratorError
from models.delivery_plan import DeliveryPlan
from renderer.delivery_geometry import NativeShape, opaque_gradient_clearance
import swarm_primitives as api


@pytest.mark.parametrize("nested", [False, True])
def test_shared_display_name_requires_unambiguous_coverage(nested):
    scene = paint_scene()
    parts = []
    for i, item in enumerate(scene["items"]):
        item["layer"] = "Common" if nested else "Layer" + str(i)
        item["group_path"] = (["Parent" + str(i)] if nested else []) + ["Samples"]
        parts.append(part(item["id"], native_names=["SCI_PATH_" + item["id"]]))

    def check(raw):
        api.validate_scene(scene, plan=DeliveryPlan.parse(dict(raw, parts=list(raw["parts"]))))

    check(plan(*parts))
    for invalid in (plan(*parts[:-1]), plan(*parts, part("dup", native_names=["SCI_GROUP_Samples"])),
                    dict(plan(*[dict(p, entity_id="Samples") for p in parts]),
                         assembly_probes={"Samples": ["move"]})):
        with pytest.raises(ValueError, match="Ambiguous native group"):
            check(invalid)


def test_mask_upper_bound_only_applies_to_foreground():
    large = shape("tank", 2, rect(0, 0, 100, 100))
    small = shape("hose", 1, rect(1, 1, 2, 60))
    mask = dict(small, safe_paint=False, clip_only=True)
    bound = lambda a, b: opaque_gradient_clearance([NativeShape(a)], [NativeShape(b)])
    assert bound(mask, large) == bound(small, large) < .03
    assert bound(dict(mask, clip_only=False), large) is None
    assert bound(small, dict(large, safe_paint=False, clip_only=True)) is None
    assert bound(dict(large, id="0", safe_paint=False, clip_only=True), large) is None


@DESKTOP
@pytest.mark.parametrize("mode", ["removed", "failed", "partial", "read", "invalid", "invalid_after_parm", "exhaust", "natural"])
def test_protected_palette(monkeypatch, mode):
    key = "Reserve" + uuid4().hex
    scene = paint_scene()
    attempts = []
    history = []
    invalid = mode in ("invalid", "invalid_after_parm")
    install = api.installation_script

    def inject(scene, key, **kw):
        assert kw["reserve"]
        script = install(scene, key, **kw)
        attempts.append(len(kw["failures"]))
        history[:] = kw["failures"]
        if mode == "invalid_after_parm" and len(attempts) == 1:
            marker = "var missing = spec.stops.length"
            assert script.count(marker) == 1
            return script.replace(marker, 'if(current==="Samples_Paint0") throw Error("1346458189 (PARM) preflight");' + marker)
        if mode == "natural" or (len(attempts) > 1 and mode in ("removed", "failed")):
            return script
        marker = "stop.color = color(input.color);" if mode == "partial" else "var missing = spec.stops.length"
        assert script.count(marker) == 1
        fault = ('var t=$.global["' + key + '"]; if(current==="Samples_Paint2"){'
                 't.fault=(t.fault||0)+1; if(t.fault<3)throw Error("1346458189 (PARM)");')
        if mode not in ("read", "partial"):
            fault += 'throw Error("invalid input");' if invalid else 'throw Error("1346458189 (PARM)");'
        if mode == "failed":
            script = script.replace("gradient.remove();", 'throw Error("bad handle");')
        return script.replace(marker, fault + "}" + marker)

    monkeypatch.setattr(api, "installation_script", inject)
    with GuardedIllustratorClient() as c:
        def count():
            return int(c.execute_jsx("String(app.documents.length);", owned_document=False))

        start = count()
        c.create_document(180, 80)
        c.lock_active_document()
        initial = int(c.execute_jsx("String(app.activeDocument.gradients.length);"))
        ready = False
        try:
            if invalid or mode == "exhaust":
                with pytest.raises(IllustratorError) as caught:
                    api.initialize_scene(c, scene, key, fresh=True, locked=True)
                if invalid:
                    # A real PARM may invalidate an earlier empty palette before our injection.
                    assert attempts == list(range(len(history) + 1)) and len(attempts) <= 3
                    if mode == "invalid_after_parm":
                        assert history and "Samples_Paint0" in history[0] and "preflight" in history[0]
                    for prior in history:
                        terminal, separator, cleanup = prior.partition("; cleanup=")
                        assert separator and cleanup.startswith(("removed", "failed:"))
                        assert "setStops attempt 3 " in terminal and "1346458189" in terminal
                        assert "invalid input" not in prior
                    error = str(caught.value)
                    prefix = "".join(prior + "; " for prior in history)
                    assert error.startswith(prefix)
                    last = error[len(prefix):]
                    assert last.startswith("PALETTE|ERROR|Samples_Paint2|")
                    assert "setStops attempt 3 " in last
                    assert "invalid input; cleanup=removed" in last and last.count("invalid input") == 1
                    assert caught.value.code == "ILLUSTRATOR_JSX_FAILED"
                else:
                    assert attempts == [0, 1, 2] and caught.value.code == "ILLUSTRATOR_PARM"
            else:
                api.initialize_scene(c, scene, key, fresh=True, locked=True)
                ready = True
                assert count() == start + 1
                # initializeSwarm has installed the parent and empty stacking slots.
                assert c.execute_jsx("""(function(){
                    var d=app.activeDocument, slots=0;
                    for(var j=0;j<d.groupItems.length;j++){
                        var g=d.groupItems[j];
                        if(/^SWARM_SLOT/.test(g.name) && !g.pageItems.length)slots++;
                    }
                    return [d.pageItems.length,d.groupItems.length,slots,
                            d.pathItems.length,d.textFrames.length].join(',');
                })();""") == "4,4,3,0,0"
                notice = api.draw_primitive_wave(c, scene, key, [0, 1, 2], 3, 0)
                if mode in ("removed", "failed"):
                    assert 2 <= len(attempts) <= 3 and "cleanup=" + mode in notice
                if mode in ("partial", "read"):
                    assert "Recovered new swatch Samples_Paint2 attempt 3" in notice
                assert api.finish_scene(c, key)["document_gradients"] == initial + 2
                assert api.verify_scene(c, scene)["path_items"] == 3
                assert c.execute_jsx("""(function(){
                    var paths=app.activeDocument.pathItems;
                    for(var i=0;i<3;i++){
                        var stops=paths[i].fillColor.gradient.gradientStops;
                        if(stops.length!==3)throw Error("Extra stop");
                        for(var j=0;j<3;j++){
                            var s=stops[j], a=s.color;
                            if(s.rampPoint!==50*j || s.opacity!==100 ||
                               [Math.round(a.red),Math.round(a.green),Math.round(a.blue)].join(",")!==
                               ["255,238,221","119,136,153","0,51,68"][j])throw Error("Bad stop");
                        }
                    }
                    return "ok";
                })();""") == "ok"
        finally:
            if ready:
                c.execute_jsx('app.activeDocument.close(SaveOptions.DONOTSAVECHANGES);"closed";')
            c.release_active_document()
            assert c.execute_jsx('delete $.global["'+key+'"];String(!$.global["'+key+'FailedPalettes"]);',
                                 owned_document=False) == "true"
            assert count() == start


@DESKTOP
def test_label_style_and_reacquired_gradient(tmp_path):
    from renderer.delivery_audit import DesktopProbe, TEXT_EDIT_JSX
    from render_artwork import render_artwork
    from illustrator.com_client import jsx_literal

    scene = paint_scene()
    scene["items"].append(dict(id="label", group="Samples", group_path=["Samples"], layer="Artwork",
                               kind="text", x=85, y=35, width=80, height=48, text="H2O\nCO2",
                               size=14, font="ArialMT", align="center", paragraph_align="center",
                               fill="#111111", leading=18,
                               runs=[dict(start=i, length=1, size=10, shift=-3) for i in (1, 6)]))
    scene["items"][-1]["layer"] = scene["items"][0]["layer"]
    ai = tmp_path/"label.ai"
    render_artwork(scene, ai, close_after_render=True)
    probe = DesktopProbe(ai, tmp_path)
    marker = "var gradient = radial(paint, fill);"
    assert probe.script.count(marker) == 1
    probe.script = probe.script.replace(marker, """
        if (paint && paint.typename==='GradientColor' && !state.injected) {
            state.injected=true; throw Error('PARM synthetic stale read');
        }
    """ + marker)
    with probe.client:
        try:
            native = probe.run("open")
            assert any("synthetic stale read" in path.get("readback_retry", "")
                       for row in native["rows"] for path in row.get("paths", []))
            script = """(function(k){
                HELPERS
                var t=$.global[k].doc.textFrames[0];
                editScientificText(t,0,0,'x2 ',[{start:1,length:1,font:'Arial-BoldMT',size:9,shift:4}]);
                editScientificText(t,4,1,'3');
                var a=scientificStyles(t);
                if(a[1].font!=='Arial-BoldMT' || a[1].size!==9 || a[1].shift!==4 ||
                   a[4].shift!==-3 || a[9].shift!==-3 || a[9].leading!==18)throw Error('Bad style');
                return t.contents;
            })(KEY);""".replace("HELPERS", TEXT_EDIT_JSX.read_text(encoding="utf8")).replace("KEY",jsx_literal(probe.key))
            assert probe.client.execute_jsx(script, owned_document=False) == "x2 H3O\rCO2"
        finally:
            probe.run("close")


def test_swarm_restores_before_mapping_and_rejects_parked_coordinates(monkeypatch):
    import sys
    from unittest.mock import Mock
    import swarm_alignment

    gui, api32, client = Mock(), Mock(), Mock()
    monkeypatch.setitem(sys.modules, "win32gui", gui)
    monkeypatch.setitem(sys.modules, "win32api", api32)
    monkeypatch.setitem(sys.modules, "win32con", Mock(SW_RESTORE=9))
    monkeypatch.setattr(swarm_alignment.time, "sleep", lambda _: None)
    gui.IsIconic.side_effect = lambda hwnd: not gui.ShowWindow.called
    gui.EnumChildWindows.side_effect = lambda hwnd, visit, arg: visit(40, arg)
    gui.GetWindowText.return_value = "OS_ViewContainer"
    gui.GetWindowRect.side_effect = [(-800, 0, 0, 600), (-32000, -32000, -31200, -31400)]
    api32.EnumDisplayMonitors.return_value = [(1, None, (-1024, 0, 0, 768))]
    client.execute_jsx.return_value = "0,600,800,0|0,600,800,0|1"
    assert swarm_alignment.align_artboard(client, 22) == [-800, 0, 800, 600]
    gui.ShowWindow.assert_called_once_with(22, 9)
    with pytest.raises(RuntimeError, match="off screen"):
        swarm_alignment.align_artboard(client, 22)


@DESKTOP
def test_svg_copy_stroked_shape_and_handle_drift(tmp_path):
    from illustrator.com_client import jsx_literal
    from swarm_draw import (prepare_svg, source_info, create_slots, copy_wave,
                            finish_svg_copy, verify_svg_copy)

    source = tmp_path / "source.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" '
                      'viewBox="0 0 160 100"><path d="M12 20 C30 38 90 12 130 72" fill="none" '
                      'stroke="#223344" stroke-width="5"/></svg>', encoding="utf8")
    prepared = tmp_path / "prepared.svg"
    n = prepare_svg(source, prepared)
    assert n == 1
    key = "SvgTest" + uuid4().hex
    with GuardedIllustratorClient() as c:
        try:
            w, h, _, _, _ = source_info(c, prepared, key)
            c.create_document(w, h)
            c.lock_active_document()
            try:
                create_slots(c, n)
                copy_wave(c, key, [{"index": 0}])
                finish_svg_copy(c, n)
                verify_svg_copy(c, key, n)
                c.execute_jsx("""(function(){
                    var p=app.activeDocument.pathItems[0].pathPoints[0], right=p.rightDirection;
                    p.rightDirection=[right[0]+1,right[1]]; return 'changed';
                })();""")
                with pytest.raises(IllustratorError, match="SVG copy coordinate drift"):
                    verify_svg_copy(c, key, n)
            finally:
                c.execute_jsx('app.activeDocument.close(SaveOptions.DONOTSAVECHANGES);"closed";')
                c.release_active_document()
        finally:
            c.execute_jsx("""(function(k){
                var d=$.global[k];
                if(d){d.close(SaveOptions.DONOTSAVECHANGES);delete $.global[k];}
                return 'closed';
            })(KEY);""".replace("KEY", jsx_literal(key)), owned_document=False)
