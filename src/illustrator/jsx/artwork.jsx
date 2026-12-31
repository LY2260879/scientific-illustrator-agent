// Ordered vector scene renderer for complex reference artwork. ES3 / Illustrator 2020+.
function renderArtwork(scene) {
    var doc = app.activeDocument, prior = app.coordinateSystem, current = "start", stage = "";
    var layers = {}, groups = {}, textCount = 0, warnings = [];
    function color(hex) {
        var c = new RGBColor();
        c.red = parseInt(hex.substr(1,2),16); c.green = parseInt(hex.substr(3,2),16); c.blue = parseInt(hex.substr(5,2),16);
        return c;
    }
    function setStops(gradient, spec, radial) {
        if (radial) gradient.type = GradientType.RADIAL;
        else gradient.type = GradientType.LINEAR;
        var missing = spec.stops.length - gradient.gradientStops.length;
        for (var n=0;n<missing;n++) gradient.gradientStops.add();
        if (gradient.gradientStops.length !== spec.stops.length) throw Error("Gradient stop count mismatch");
        for (var i = 0; i < spec.stops.length; i++) {
            var input = spec.stops[i], stop = gradient.gradientStops[i];
            stop.rampPoint = input.offset;
            stop.color = color(input.color);
            stop.opacity = input.opacity === undefined ? 100 : input.opacity;
            stop.midPoint = 50;
        }
    }
    // On Mac a successful add() can return a permanently unreadable handle
    // (1346458189, "MRAP"). Only replace a provably new, still unused swatch.
    function macGradient(id) {
        // Bound the number of private allocations even if every slot is broken.
        var limit = 32;
        var pending = [], gradient, count = doc.gradients.length, size = doc.swatches.length;
        try {
            for (var n=0; n<limit; n++) {
                if (!app.documents.length || app.activeDocument !== doc) throw Error("Document changed");
                gradient = doc.gradients.add(); // A throwing add is never retried.
                try {
                    if (gradient.gradientStops.length < 1) throw Error("Empty gradient");
                    if (n) {
                        var recovery = "Recovered unreadable Mac gradient "+id+" after "+n;
                        // Direct JSX callers expect the exact success token.
                        if (scene.session_key) warnings.push(recovery);
                        else $.writeln(recovery);
                    }
                    return gradient;
                } catch (err) {
                    if (!/1346458189/.test(String(err)) || app.activeDocument !== doc ||
                        doc.gradients.length !== count+n+1 || doc.swatches.length !== size+n+1 ||
                        doc.gradients[count+n] !== gradient) throw err;
                    var match = null;
                    for (var i=0; i<doc.swatches.length; i++) {
                        var swatch = doc.swatches[i], paint = swatch.color;
                        if (paint.typename === 'GradientColor' && paint.gradient === gradient) {
                            if (match) throw err;
                            match = swatch;
                        }
                    }
                    if (!match) throw err;
                    // Hold the bad handles until allocation finishes. Removing
                    // one immediately can make Illustrator return it again.
                    pending.push({swatch:match, gradient:gradient});
                    if (n+1 === limit) throw err;
                }
            }
        } finally {
            while (pending.length) {
                if (app.activeDocument !== doc) throw Error("Document changed during gradient cleanup");
                var before = doc.gradients.length, total = doc.swatches.length;
                var unused = pending.pop();
                if (unused.swatch.color.gradient !== unused.gradient) throw Error("Mac swatch identity changed");
                unused.swatch.remove();
                if (doc.gradients.length !== before-1 || doc.swatches.length !== total-1)
                    throw Error("Unexpected Mac gradient cleanup");
            }
        }
    }
    function gradientFill(spec, id, item, board) {
        // Swatches may be shared within this document. Each path still owns its transform.
        var cache = scene.session_key ? $.global[scene.session_key].swatches : null;
        var token = spec.type || 'linear';
        for (var k=0;k<spec.stops.length;k++){
            var s=spec.stops[k];
            token += '|'+s.offset+':'+s.color+':'+(s.opacity===undefined?100:s.opacity);
        }
        if (spec.independent) token += '|object:' + id;
        var gradient = cache && cache[token];
        if (gradient) {
            if (item) applyGradient(gradient, spec, item, board);
            return;
        }
        // A failing add or paint can have side effects. Never replay either operation.
        var attempt = 0, failures = [], step = 'add', cleanup = 'no handle';
        try {
            gradient = File.fs === 'Macintosh' ? macGradient(id) : doc.gradients.add();
            var radial = spec.type === 'radial';
            if (!cache) {
                step = 'name';
                var label = 'SCI_GRADIENT_' + id;
                if (radial) label = 'SCI_RADIAL_' + doc.gradients.length;
                else if (label.length > 31) label = 'SCI_LINEAR_' + doc.gradients.length;
                gradient.name = label;
            }
            step = 'setStops';
            for (attempt=1; attempt<=3; attempt++) {
                try {
                    // Reconcile a partially populated, still private swatch in place.
                    setStops(gradient, spec, radial);
                    break;
                } catch (err) {
                    if (attempt===3 || !/1346458189|\bPARM\b/i.test(String(err)) ||
                        !app.documents.length || app.activeDocument!==doc) throw err;
                    failures.push('try '+attempt+' line '+err.line+': '+String(err));
                    $.gc();
                    app.redraw();
                    $.sleep(30*attempt);
                    if (!app.documents.length || app.activeDocument!==doc) throw Error('Document changed');
                }
            }
            step = 'paint';
            if (item) applyGradient(gradient, spec, item, board);
            if (cache) cache[token] = gradient;
            if (failures.length) warnings.push('Recovered new swatch '+id+' attempt '+attempt+': '+failures.join('; '));
        } catch (failure) {
            try {
                if (gradient && app.documents.length && app.activeDocument===doc) {
                    if (step==='paint') item.filled=false;
                    gradient.remove();
                    cleanup='removed';
                } else if (gradient) cleanup='inactive document';
            } catch (removeError) { cleanup='failed: '+String(removeError); }
            throw Error('Gradient setup '+id+' '+step+' attempt '+attempt+' line '+failure.line+
                ': '+String(failure)+'; cleanup='+cleanup+'; prior='+failures.join('; '));
        }
    }
    function applyGradient(gradient, spec, item, board) {
        var paint = new GradientColor();
        paint.gradient = gradient;
        item.fillColor = paint;
        if (spec.type === 'radial') {
            var bounds = item.geometricBounds;
            var x = board[0] + spec.center[0] - (bounds[0] + bounds[2])/2;
            var y = board[1] - spec.center[1] - (bounds[1] + bounds[3])/2;
            // Prime the gradient first so Illustrator honors the geometry-only return.
            item.translate(x, y);
            try { item.fillColor = paint; }
            finally { item.translate(-x, -y, true, false, false, false); }
            return;
        }
        var dx = spec.end[0] - spec.start[0], dy = spec.start[1] - spec.end[1];
        // Illustrator 2022 ignores GradientColor.angle/matrix assignments.
        // Rotate the native gradient only, retaining the path geometry.
        var angle = Math.atan2(dy, dx) * 180 / Math.PI;
        if (angle) item.rotate(angle, false, false, true, false, Transformation.CENTER);
    }
    function makeText(parent,o,position,board,strictFont) {
        stage = "text creation";
        var frame = parent.textFrames.pointText(position);
        frame.name = "SCI_TEXT_"+o.id;
        if (frame.parent !== parent) frame.move(parent,ElementPlacement.PLACEATBEGINNING);
        frame.contents = nativeTextContents(o.text);
        if(!scene.defer_redraw || strictFont) app.redraw();
        stage = "first font size";
        frame.textRange.characterAttributes.size = o.size;
        stage = "font selection "+o.font;
        var fontApplied = applyNativeTextFont(frame,o.font);
        if (!fontApplied && strictFont) throw Error("Requested font unavailable while recovering PARM: "+o.font);
        stage = "text fill";
        frame.textRange.characterAttributes.fillColor = color(o.fill);
        stage = "paragraph styling";
        applyNativeParagraphLayout(frame,o.leading,o.paragraph_align);
        stage = "run styling";
        for (var r = 0; o.runs && r < o.runs.length; r++) {
            var run = o.runs[r], face = null;
            if (run.font) {
                try { face = app.textFonts.getByName(run.font); }
                catch (lookup) {
                    if (/1346458189|\bPARM\b/i.test(String(lookup))) throw lookup;
                    warnings.push("Run font fallback: "+o.id+" at "+run.start+" "+run.font+" ("+lookup+")");
                }
            }
            for (var c = run.start; c < run.start + run.length; c++) {
                if (face) frame.characters[c].characterAttributes.textFont = face;
                if (run.color) frame.characters[c].characterAttributes.fillColor = color(run.color);
                if (run.size) frame.characters[c].characterAttributes.size = run.size;
                if (run.shift !== undefined) frame.characters[c].characterAttributes.baselineShift = run.shift;
            }
        }
        stage = "text layout";
        if (o.rotation) frame.rotate(o.rotation);
        if (!scene.defer_redraw) app.redraw();
        var width = frame.width, height = frame.height;
        var fraction = o.block_align;
        if (fraction === undefined) fraction = o.align === "left" ? 0 : (o.align === "right" ? 1 : .5);
        frame.left = board[0] + o.x + fraction * (o.width - width);
        frame.top = board[1] - o.y - (o.height - height) / 2;
        verifyNativeTextFrame(frame,o.text);
        if (!fontApplied) warnings.push("Font fallback: "+o.font);
        if (width > o.width + 1 || height > o.height + 1)
            warnings.push("Text box exceeded: " + o.id + " " + width.toFixed(1) + "x" + height.toFixed(1));
        return frame;
    }
    function startText(parent,o,position,board) {
        try { return makeText(parent,o,position,board,false); }
        catch (first) {
            var state=scene.session_key ? $.global[scene.session_key] : null;
            if (!state || state.textRecovery.length || !/1346458189|\bPARM\b/i.test(String(first)) ||
                !app.documents.length || app.activeDocument!==doc || parent.pageItems.length!==1) throw first;
            var partial=parent.pageItems[0];
            if (partial.typename!=="TextFrame" || partial.name!=="SCI_TEXT_"+o.id) throw first;
            var event={object:o.id,stage:stage,original:String(first),status:"attempted"};
            state.textRecovery.push(event);
            try {
                app.redraw();
                if (app.textFonts.getByName(o.font).name!==o.font)
                    throw Error("Requested font is not ready");
                partial.remove();
                if (parent.pageItems.length) throw Error("Text slot is not empty");
                var frame=makeText(parent,o,position,board,true);
                if (frame.textRange.characterAttributes.textFont.name!==o.font)
                    throw Error("Recovered font could not be verified");
                event.status="rebuilt";
                return frame;
            } catch (second) {
                event.status="failed";
                event.final=String(second);
                throw Error("PARM first: "+event.original+"; recovery: "+event.final);
            }
        }
    }
    try {
        app.coordinateSystem = CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
        // Reserve only native colors. No layers, paths, labels or artwork are created here.
        if (scene.palette_only) {
            for (var pi=0; pi<scene.items.length; pi++) {
                var sample=scene.items[pi];
                current=sample.id;
                if (sample.gradient) gradientFill(sample.gradient, current, null, null);
            }
            return "OK|"+warnings.join("; ");
        }
        var b = doc.artboards[0].artboardRect;
        function xy(p) { return [b[0] + p[0], b[1] - p[1]]; }
        function setPath(item, spec, closed) {
            var points = [], p;
            for (p = 0; p < spec.points.length; p++) points.push(xy(spec.points[p]));
            item.setEntirePath(points); item.closed = closed;
            if (!spec.handles) return;
            for (p = 0; p < points.length; p++) {
                var knot = item.pathPoints[p], handles = spec.handles[p];
                knot.leftDirection = xy(handles.left || spec.points[p]);
                knot.rightDirection = xy(handles.right || spec.points[p]);
            }
        }
        for (var i = 0; i < scene.items.length; i++) {
            var o = scene.items[i]; current = o.id; stage = "";
            var parent;
            if (!scene.session_key) {
            if (!layers[o.layer]) {
                try { layers[o.layer] = doc.layers.getByName(o.layer); }
                catch (missingLayer) { layers[o.layer] = doc.layers.add(); layers[o.layer].name = o.layer; }
            }
            parent = layers[o.layer];
            if (o.group) {
                var key = o.layer + "/" + o.group;
                if (!groups[key]) {
                    try { groups[key] = parent.groupItems.getByName("SCI_GROUP_" + o.group); }
                    catch (missingGroup) { groups[key] = parent.groupItems.add(); groups[key].name = "SCI_GROUP_" + o.group; }
                }
                parent = groups[key];
            }
            } else {
                parent = $.global[scene.session_key].slots[o.swarm_index];
                if (parent.pageItems.length) throw new Error('Primitive already drawn: ' + o.id);
            }
            var item;
            if (o.kind === "text") {
                item = startText(parent,o,xy([o.x,o.y]),b);
                textCount++;
            } else {
                var prototype=null;
                if (o.kind==='arrow' && scene.session_key && o.attempt_native)
                    prototype=$.global[scene.session_key].arrowTemplates[nativeArrowKey(o)];
                if (o.kind==='arrow' && !prototype) {
                    if (o.arrow_backend==='native') throw Error('Native preset unavailable: '+nativeArrowKey(o));
                    item=drawArrowGeometry(parent,o.id,o.geometry,xy,color(o.stroke),o.stroke_width,o.dash);
                    if(o.attempt_native) warnings.push('Geometric triangle heads: '+o.id);
                } else {
                    var paintItem;
                    if (o.hole) {
                        item = parent.compoundPathItems.add();
                        paintItem = item.pathItems.add();
                        setPath(paintItem, o, true);
                        var inner = item.pathItems.add();
                        setPath(inner, o.hole, true);
                        paintItem.evenodd = true;
                        inner.evenodd = true;
                    } else if (o.kind === "ellipse") item = parent.pathItems.ellipse(b[1]-o.y,b[0]+o.x,o.width,o.height);
                    else if (o.kind === "rect") {
                        if (o.radius) item = parent.pathItems.roundedRectangle(b[1]-o.y,b[0]+o.x,o.width,o.height,o.radius,o.radius);
                        else item = parent.pathItems.rectangle(b[1]-o.y,b[0]+o.x,o.width,o.height);
                    } else {
                        if (prototype) {
                            item=prototype.duplicate(parent,ElementPlacement.PLACEATBEGINNING); item.hidden=false;
                        } else item=parent.pathItems.add();
                        setPath(item, o, !!o.closed);
                    }
                    item.name = "SCI_PATH_" + o.id;
                    if (!o.hole) paintItem = item;
                    paintItem.filled = !!o.fill; if (o.fill) paintItem.fillColor = color(o.fill);
                    if (o.gradient) {
                        stage = "gradient fill";
                        paintItem.filled = true;
                        gradientFill(o.gradient, o.id, paintItem, b);
                        stage = "";
                    }
                    paintItem.stroked = !!o.stroke;
                    if (o.stroke) { paintItem.strokeColor = color(o.stroke); paintItem.strokeWidth = o.stroke_width; }
                    if (o.dash) paintItem.strokeDashes = o.dash;
                }
            }
            if (o.opacity !== undefined) item.opacity = o.opacity;
            if (scene.element_delay_ms) { app.redraw(); $.sleep(scene.element_delay_ms); }
        }
        var expectedText = scene.expected_text_total === undefined ? textCount : scene.expected_text_total;
        var leafCount = 0, rasterCount = 0;
        var expectedTotal = scene.expected_total === undefined ? scene.items.length : scene.expected_total;
        if (scene.defer_validation) leafCount = expectedTotal;
        else {
            if (doc.textFrames.length !== expectedText) throw new Error("Unexpected split text frames");
            for (var k = 0; k < doc.pageItems.length; k++) {
                if (doc.pageItems[k].parent.typename === "CompoundPathItem") continue;
                if (doc.pageItems[k].typename !== "GroupItem") leafCount++;
                if (doc.pageItems[k].typename === "RasterItem" || doc.pageItems[k].typename === "PlacedItem") rasterCount++;
            }
        }
        if (leafCount !== expectedTotal || rasterCount !== 0) throw new Error("Object count or raster validation failed");
        app.redraw();
        return "OK|" + leafCount + "|" + expectedText + "|" + warnings.join("; ");
    } catch (e) { return "ERROR|" + current + "|line " + e.line + ": " + e.message + (stage ? " [" + stage + "]" : ""); }
    finally { app.coordinateSystem = prior; }
}
