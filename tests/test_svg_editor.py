"""Separate consumer test. SVG production and offline tests never need Illustrator."""
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"src"), str(ROOT/"examples")]
from backend_cases import cases
from layout.artwork import validate_scene
from renderer.svg_renderer import render_artwork_svg


@pytest.mark.skipif(os.environ.get("ILLUSTRATOR_INTEGRATION") != "1", reason="Windows Illustrator")
def test_open_svg_copies_in_editor(tmp_path):
    from illustrator.com_client import jsx_literal
    from illustrator.guarded_client import GuardedIllustratorClient
    script = r"""
    (function(file) {
        var level = app.userInteractionLevel, before = app.documents.length, doc = null;
        var previous = before ? app.activeDocument : null;
        try {
            app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;
            var opened = app.open(new File(file));
            if (app.documents.length !== before+1 || opened === previous) throw Error("Unexpected document");
            doc = opened;
            if (doc.rasterItems.length || doc.placedItems.length) throw Error("Non-vector import");
            var painted=0, clips=0;
            for(var i=0; i<doc.pathItems.length; i++){
                var shape=doc.pathItems[i];
                if(shape.filled && shape.fillColor.typename==="GradientColor") painted++;
                if(shape.clipping) clips++;
            }
            var p = doc.pathItems[0], start = p.left;
            if (!p.editable) throw Error("Locked path");
            p.translate(3,0);
            if (Math.abs(p.left-start-3)>.02) throw Error("Move failed");
            p.translate(-3,0);
            if (doc.textFrames.length) {
                var t = doc.textFrames[0], text = t.contents;
                if (!t.editable) throw Error("Locked label");
                t.contents = text+"X";
                if (t.contents !== text+"X") throw Error("Text not editable");
                t.contents = text;
            }
            return [doc.pathItems.length,doc.textFrames.length,doc.groupItems.length,
                    painted,clips,doc.width,doc.height].join("|");
        } finally {
            try { if (doc) doc.close(SaveOptions.DONOTSAVECHANGES); }
            finally {
                app.userInteractionLevel = level;
                if (previous) previous.activate();
            }
        }
    })(FILE);"""
    with GuardedIllustratorClient() as client:
        for name, scene in cases():
            file = tmp_path / (name+".svg")
            report = render_artwork_svg(scene, file)
            data = client.execute_jsx(script.replace("FILE", jsx_literal(file.as_posix())), owned_document=False)
            print(name, data, flush=True)
            paths, labels, groups, gradients, clips, width, height = map(float, data.split("|"))
            items = validate_scene(scene)["items"]
            assert gradients == sum("gradient" in o for o in items)
            assert clips == sum(bool(o.get("clipping")) for o in items)
            assert paths > 0 and groups > 0
            assert labels >= report["text_blocks"]
            assert abs(width-scene["width"]) < .1 and abs(height-scene["height"]) < .1
