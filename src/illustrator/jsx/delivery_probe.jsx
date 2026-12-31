/* Inspect a disposable saved-AI copy. Calls use a unique private document key. */
(function (config) {
    /* SCIENTIFIC_TEXT_HELPERS */
    function json(value) {
        if (value === null || typeof value === 'undefined') return 'null';
        if (typeof value === 'string') {
            return '"' + value.replace(/["\\\u0000-\u001f]/g, function (ch) {
                return '\\u' + ('0000' + ch.charCodeAt(0).toString(16)).slice(-4);
            }) + '"';
        }
        if (typeof value !== 'object') return String(value);
        var output = [], i;
        if (value instanceof Array) {
            for (i = 0; i < value.length; i++) output.push(json(value[i]));
            return '[' + output.join(',') + ']';
        }
        for (i in value) if (value.hasOwnProperty(i)) output.push(json(i) + ':' + json(value[i]));
        return '{' + output.join(',') + '}';
    }
    function write(value) {
        var output = new File(config.output);
        output.encoding = 'UTF-8';
        if (!output.open('w')) throw Error('Cannot write Illustrator probe data');
        try { output.write(json(value)); } finally { output.close(); }
        return 'OK';
    }
    function rgb(value) {
        if (!value) return null;
        if (value.typename !== 'RGBColor') return value.typename;
        function channel(c) { return ('0' + Math.round(c).toString(16)).slice(-2); }
        return '#' + channel(value.red) + channel(value.green) + channel(value.blue);
    }
    function definition(gradient) {
        var kind = gradient.type, stops = [], nativeStops = gradient.gradientStops;
        var opaque = nativeStops.length >= 2 && (kind === GradientType.LINEAR || kind === GradientType.RADIAL);
        for (var i = 0; i < nativeStops.length; i++) {
            var stop = nativeStops[i], color = stop.color, opacity = stop.opacity;
            opaque = opaque && opacity === 100 && color.typename === 'RGBColor';
            if (kind === GradientType.RADIAL)
                stops.push({offset: stop.rampPoint, color: rgb(color), opacity: opacity, midpoint: stop.midPoint});
            else if (!opaque) break;
        }
        return {opaque: opaque, radial: kind === GradientType.RADIAL ? stops : null};
    }
    function radial(value, fill) {
        if (!value || value.typename !== 'GradientColor') return null;
        // Edit probes must verify the live paint, never the inspection palette.
        if (!fill && value.gradient.type !== GradientType.RADIAL) return null;
        var stops = (fill || definition(value.gradient)).radial;
        if (!stops) return null;
        return {type: 'radial', origin: value.origin.slice(0), radius: value.length, stops: stops,
                highlight_angle: value.hiliteAngle, highlight_length: value.hiliteLength};
    }
    // A Mac MRAP can invalidate a gradient for the lifetime of this open.
    // Retain plain definitions only. Proxies and per-path transforms belong to this document.
    function readPalette(doc, previous, handles) {
        var entries = [], names = {};
        for (var i = 0; i < doc.swatches.length; i++) {
            var swatch = doc.swatches[i], color = swatch.color;
            if (color.typename !== 'GradientColor') continue;
            var name = swatch.name, prior = previous && previous[entries.length];
            if (!name || names['$' + name] || (previous && (!prior || prior.index !== i || prior.name !== name)))
                throw Error('Ambiguous or changed gradient swatches');
            names['$' + name] = true;
            var fill = null, handle = color.gradient;
            handles.push(handle);
            try { fill = definition(handle); }
            catch (error) {
                if (String(error).indexOf('1346458189') < 0) throw error;
            }
            if (prior && prior.fill && fill && json(prior.fill) !== json(fill))
                throw Error('Gradient definition changed');
            entries.push({index: i, name: name, fill: fill || (prior && prior.fill)});
        }
        if (previous && entries.length !== previous.length) throw Error('Gradient swatch count changed');
        return entries;
    }
    function readTextFont(frame, row) {
        try { row.font = frame.textRange.characterAttributes.textFont.name; }
        catch (first) {
            if (!/1346458189|\bPARM\b/i.test(String(first))) throw first;
            try {
                app.redraw();
                row.font = frame.textRange.characterAttributes.textFont.name;
                row.font_readback_retry = String(first);
            } catch (second) {
                if (!/1346458189|\bPARM\b/i.test(String(second))) throw second;
                row.font_readback_error = {first:String(first), second:String(second), attempts:2};
            }
        }
    }
    function readCharacter(frame, index) {
        var a = frame.characters[index].characterAttributes;
        return [a.textFont.name, a.size, a.baselineShift, rgb(a.fillColor)];
    }
    function readStyles(frame, row) {
        row.styles = [];
        var count = frame.characters.length;
        for (var c = 0; c < count; c++) {
            var style;
            try { style = readCharacter(frame, c); }
            catch (first) {
                if (row.style_retry || !/1346458189|\bPARM\b/i.test(String(first))) throw first;
                row.style_retry = {index:c, error:String(first), stage:'readCharacter', retries:1};
                $.gc();
                app.redraw();
                try { style = readCharacter(frame, c); }
                catch (second) {
                    throw Error(frame.name+' character '+c+' read failed: '+first+' / '+second);
                }
                row.style_retry.status = 'recovered';
            }
            row.styles.push(style);
        }
    }
    function readBaselines(frame) {
        var runs=[], count=frame.characters.length;
        for(var c=0;c<count;c++){
            var ca=frame.characters[c].characterAttributes, shift=ca.baselineShift;
            if(shift) runs.push([c,shift,ca.size]);
        }
        return runs;
    }
    function emptyLayers(doc) {
        var result=[];
        for(var i=0;i<doc.layers.length;i++)
            if(!doc.layers[i].pageItems.length && !doc.layers[i].layers.length)result.push(doc.layers[i].name);
        return result;
    }
    function open() {
        $.gc();
        var doc = app.open(new File(config.ai));
        app.redraw();
        var state = {doc: doc, items: {}, rows: []};
        $.global[config.key] = state;
        state.board = doc.artboards[0].artboardRect;
        function point(v) { return [v[0] - state.board[0], state.board[1] - v[1]]; }
        var palette = null, handles = [], incomplete = {};
        function pathDefinition(gradient) {
            try { return definition(gradient); }
            catch (error) {
                if (!config.mac_readback || File.fs !== 'Macintosh' ||
                    String(error).indexOf('1346458189') < 0) throw error;
                if (!palette) palette = readPalette(doc, config.previous_palette, handles);
                var match = null;
                for (var i = 0; i < palette.length; i++) {
                    var entry = palette[i];
                    if (handles[i] !== gradient) continue;
                    if (match) throw Error('Ambiguous gradient identity');
                    match = entry;
                }
                if (!match) throw Error('Unbound gradient identity');
                if (!match.fill) throw incomplete;
                return match.fill;
            }
        }
        function path(p) {
            try { return readPath(p); }
            catch (firstRead) {
                if (!/1346458189|\bPARM\b/i.test(String(firstRead))) throw firstRead;
                $.gc();
                app.redraw();
                // Discard stale path/gradient proxies without replaying any mutation.
                $.sleep(60);
                var fresh = p;
                if (parseInt(app.version, 10) >= 25 && p.typename === 'PathItem' &&
                    p.parent.typename !== 'CompoundPathItem' && p.uuid) {
                    fresh = doc.getPageItemFromUuid(p.uuid);
                    if (!fresh || fresh.uuid !== p.uuid) throw Error('Inspection identity changed');
                }
                var restored;
                try { restored = readPath(fresh); }
                catch (again) {
                    if (again === incomplete) throw again;
                    throw Error(p.name+' read failure: '+String(firstRead)+' / '+String(again));
                }
                restored.readback_retry = String(firstRead);
                return restored;
            }
        }
        function readPath(p) {
            var nodes = [];
            for (var j = 0; j < p.pathPoints.length; j++) {
                var n = p.pathPoints[j];
                nodes.push([point(n.anchor), point(n.leftDirection), point(n.rightDirection)]);
            }
            var dashed = false;
            if (p.stroked) for (var dash in p.strokeDashes) {
                if (p.strokeDashes[dash] > 0) dashed = true;
            }
            var paint = p.filled ? p.fillColor : null;
            var row = {closed: p.closed, nodes: nodes, fill: rgb(paint),
                    stroke: p.stroked ? rgb(p.strokeColor) : null, width: p.stroked ? p.strokeWidth : 0,
                    dashed: dashed, clipping: p.clipping, cap: String(p.strokeCap), join: String(p.strokeJoin)};
            if (row.fill === 'GradientColor') {
                var fill = pathDefinition(paint.gradient);
                row.opaque_gradient_fill = fill.opaque;
                var gradient = radial(paint, fill);
                if (gradient) {
                    gradient.origin = point(gradient.origin);
                    row.gradient = gradient;
                }
            }
            return row;
        }
        function children(container, parent, unavailable, unsafe, clipped) {
            var i, child;
            if (container.typename === 'Layer') {
                unavailable = unavailable || !container.visible || container.locked;
                unsafe = unsafe || container.opacity < 100 || container.blendingMode !== BlendModes.NORMAL;
                for (i = 0; i < container.layers.length; i++) children(container.layers[i], parent, unavailable, unsafe, clipped);
            }
            for (i = 0; i < container.pageItems.length; i++) {
                child = container.pageItems[i];
                if (child.parent !== container) continue;
                var id = String(state.rows.length), kind = child.typename, b = child.geometricBounds;
                var locked = unavailable || child.hidden || child.locked;
                var protectedPaint = unsafe || child.opacity < 100 || child.blendingMode !== BlendModes.NORMAL;
                var masked = clipped || (kind === 'GroupItem' && child.clipped);
                var row = {id: id, parent: parent, name: child.name, kind: kind,
                           bounds: point([b[0],b[1]]).concat(point([b[2],b[3]])),
                           editable: child.editable && !locked, safe_paint: !protectedPaint && !masked};
                if (masked && !protectedPaint) row.clip_only=true;
                state.items[id] = child;
                state.rows.push(row);
                if (kind === 'GroupItem') {
                    row.clipped=child.clipped;
                    children(child, id, locked, protectedPaint, masked);
                }
                if (kind === 'PathItem') row.paths = [path(child)];
                if (kind === 'CompoundPathItem') {
                    row.paths = [];
                    for (var p = 0; p < child.pathItems.length; p++) row.paths.push(path(child.pathItems[p]));
                }
                if (kind === 'TextFrame') {
                    row.text = child.contents;
                    if (config.text_styles === true || (config.text_styles && config.text_styles[row.name])) {
                        readStyles(child, row);
                    }
                    readTextFont(child, row);
                    try { row.scripted=readBaselines(child); }
                    catch (firstRead) {
                        if (!/1346458189|\bPARM\b/i.test(String(firstRead))) throw firstRead;
                        row.baseline_retry=String(firstRead);
                        app.redraw();
                        try { row.scripted=readBaselines(child); }
                        catch (again) { throw Error("Baseline read failed: "+row.name+" "+String(again)); }
                    }
                    // Mixed appearances sometimes have no readable uniform fill.
                    // An explicit protected fill still needs a verified color.
                    try { row.fill = rgb(child.textRange.characterAttributes.fillColor); }
                    catch (styleError) { row.fill = null; }
                }
            }
        }
        try {
            for (var i = 0; i < doc.layers.length; i++) children(doc.layers[i], null, false, false);
        } catch (error) {
            if (error !== incomplete) throw error;
            return write({incomplete_palette: palette});
        }
        return write({illustrator_version: app.version, reopened: true, board_count: doc.artboards.length,
                      gradients:doc.gradients.length, mesh:doc.meshItems.length, layers:doc.layers.length,
                      empty_layers:emptyLayers(doc), raster: doc.rasterItems.length, placed: doc.placedItems.length,
                      rows: state.rows, board: state.board,
                      counts: {paths: doc.pathItems.length, text: doc.textFrames.length,
                               compounds: doc.compoundPathItems.length, groups: doc.groupItems.length}});
    }
    var state = $.global[config.key];
    if (config.action === 'open') return open();
    if (config.action === 'close') {
        var disposable = state ? state.doc : null;
        delete $.global[config.key];
        state = null; // Release the page-item proxies before invalidating their document.
        if (disposable) {
            $.gc();
            disposable.activate();
            disposable.close(SaveOptions.DONOTSAVECHANGES);
            disposable = null;
            $.gc();
        }
        return 'closed';
    }
    var items = state.items, results = [];
    function roots(ids) {
        var result = [];
        for (var i = 0; i < ids.length; i++) result.push(items[ids[i]]);
        return result;
    }
    function positions(objects) {
        var out = [];
        for (var i = 0; i < objects.length; i++) out.push(objects[i].position.slice(0));
        return out;
    }
    function positionError(before, after, dx, dy) {
        var error = 0;
        for (var i = 0; i < before.length; i++) {
            error = Math.max(error,Math.abs(after[i][0]-before[i][0]-dx),Math.abs(after[i][1]-before[i][1]-dy));
        }
        return error;
    }
    function geometryBounds(objects) {
        var out = [];
        for (var i = 0; i < objects.length; i++) out.push(objects[i].geometricBounds.slice(0));
        return out;
    }
    function boundsError(before, after, factor) {
        var error = 0;
        for (var i = 0; i < before.length; i++) {
            var b = before[i], c = after[i];
            for (var j = 0; j < 4; j++) {
                var center = (b[j] + b[(j+2)%4])/2;
                error = Math.max(error, Math.abs(c[j]-center-(b[j]-center)*factor));
            }
        }
        return error;
    }
    function resize(item, percent) {
        item.resize(percent, percent, true, true, true, true, 100, Transformation.CENTER);
    }
    function restoreColor(item, property, paint, original) {
        item[property] = paint;
        if (!original) return rgb(item[property]) === rgb(paint);
        var restored = radial(item[property]);
        if (!restored) return false;
        // Reapplying a GradientColor can recenter it in Illustrator 2022.
        var dx = original.origin[0]-restored.origin[0], dy = original.origin[1]-restored.origin[1];
        if (Math.abs(dx) > .001 || Math.abs(dy) > .001) {
            item.translate(dx, dy);
            try { item[property] = paint; }
            finally { item.translate(-dx, -dy, true, false, false, false); }
        }
        restored = radial(item[property]);
        return !!restored && Math.abs(restored.origin[0]-original.origin[0]) < .02 &&
            Math.abs(restored.origin[1]-original.origin[1]) < .02 &&
            Math.abs(restored.radius-original.radius) < .02 &&
            restored.highlight_angle === original.highlight_angle &&
            restored.highlight_length === original.highlight_length && json(restored.stops) === json(original.stops);
    }
    function visibility(objects, operation) {
        var values = [], i;
        try {
            for (i = 0; i < objects.length; i++) { values.push(objects[i].hidden); objects[i].hidden = true; }
            return operation();
        } finally {
            for (i = values.length - 1; i >= 0; i--) objects[i].hidden = values[i];
        }
    }
    function image(file, box) {
        var board = state.doc.artboards[0];
        var a = state.board;
        try {
            board.artboardRect = [a[0]+box[0],a[1]-box[1],a[0]+box[2],a[1]-box[3]];
            var opts = new ExportOptionsPNG24();
            opts.artBoardClipping = true; opts.antiAliasing = true; opts.transparency = false;
            opts.horizontalScale = 200; opts.verticalScale = 200;
            state.doc.exportFile(new File(file), ExportType.PNG24, opts);
        } finally { board.artboardRect = a; }
    }
    for (var k = 0; k < config.probes.length; k++) {
        var probe = config.probes[k], targets = roots(probe.targets), witnesses = roots(probe.witnesses || []);
        var row = {id: probe.id, operation: probe.operation, passed: false};
        try {
            var before, current, i, changed;
            if (probe.operation === 'move') {
                before = positions(witnesses); current = positions(targets); changed = [];
                try {
                    for (i = 0; i < targets.length; i++) {
                        targets[i].translate(7, -3); changed.push(targets[i]);
                    }
                    row.move_error_pt = positionError(current, positions(targets), 7, -3);
                    row.witness_error_pt = positionError(before, positions(witnesses), 0, 0);
                } finally { for (i = changed.length - 1; i >= 0; i--) changed[i].translate(-7, 3); }
                // Point-text composition can round by a fraction of a point.
                row.restore_error_pt = positionError(current, positions(targets), 0, 0);
                row.restored = row.restore_error_pt < .02;
                row.passed = row.restored && row.move_error_pt < .02 && row.witness_error_pt < .02;
            } else if (probe.operation === 'scale') {
                before = geometryBounds(witnesses); current = geometryBounds(targets); changed = [];
                try {
                    for (i = 0; i < targets.length; i++) {
                        resize(targets[i], 125);
                        changed.push(targets[i]);
                    }
                    row.scale_error_pt = boundsError(current, geometryBounds(targets), 1.25);
                    row.witness_error_pt = boundsError(before, geometryBounds(witnesses), 1);
                } finally { for (i = changed.length - 1; i >= 0; i--) resize(changed[i], 80); }
                row.restore_error_pt = boundsError(current, geometryBounds(targets), 1);
                row.restored = row.restore_error_pt < .02;
                row.passed = row.restored && row.scale_error_pt < .02 && row.witness_error_pt < .02;
            } else if (probe.operation === 'edit_text') {
                row.passed = targets.length > 0;
                for (i = 0; i < targets.length; i++) {
                    row.stage = 'read';
                    var text = targets[i];
                    if (text.typename !== 'TextFrame') throw Error('Edit target is not live text');
                    before = text.contents;
                    // On error the entire private document is discarded. Do not
                    // attempt another mutation in a possibly corrupt story.
                    row.stage = 'insert';
                    editScientificText(text,before.length,0,'Q');
                    row.stage = 'check insertion';
                    if (text.contents !== before + 'Q') throw Error('Insertion mismatch');
                    row.stage = 'restore';
                    editScientificText(text,before.length,1,'');
                    row.stage = 'check restoration';
                    if (text.contents !== before) throw Error('Restoration mismatch');
                }
                row.restored = row.passed;
            } else if (probe.operation === 'recolor') {
                row.passed = targets.length > 0;
                for (i = 0; i < targets.length; i++) {
                    var art = targets[i];
                    if (art.typename === 'CompoundPathItem') art = art.pathItems[0];
                    if (art.typename !== 'PathItem' || (!art.filled && !art.stroked))
                        throw Error('A painted path is required for recolor');
                    var property = art.filled ? 'fillColor' : 'strokeColor';
                    before = art[property];
                    var original = radial(before);
                    var color = new RGBColor(); color.red = 23; color.green = 145; color.blue = 199;
                    try { art[property] = color; row.passed = row.passed && rgb(art[property]) === '#1791c7'; }
                    finally { row.passed = restoreColor(art, property, before, original) && row.passed; }
                }
                row.restored = row.passed;
            } else if (probe.operation === 'hide') {
                visibility(targets, function () {
                    row.passed = true;
                    for (var j = 0; j < targets.length; j++) row.passed = row.passed && targets[j].hidden;
                    for (var j = 0; j < witnesses.length; j++) row.passed = row.passed && !witnesses[j].hidden;
                    if (probe.images) {
                        image(probe.images[0], probe.box);
                        visibility(witnesses, function () { image(probe.images[1], probe.box); });
                    }
                });
                row.restored = true;
                for (i = 0; i < targets.length; i++) row.restored = row.restored && !targets[i].hidden;
                row.passed = row.passed && row.restored;
            }
        } catch (e) {
            row.passed = false;
            row.error = String(e);
            row.line = e.line;
            if (row.operation === 'edit_text') {
                // Never classify a validation failure as retryable just because
                // a second, unrelated host error occurred during rollback.
                var parm = /1346458189|\bPARM\b/i;
                if (e.writeFailure && e.restoreFailure) {
                    row.write_failure = e.writeFailure;
                    row.restore_failure = e.restoreFailure;
                    if (parm.test(e.writeFailure.error) && parm.test(e.restoreFailure.error))
                        row.host_code = 1346458189;
                } else if (parm.test(row.error) && row.error.indexOf(' / restore: ') < 0) {
                    row.host_code = 1346458189;
                }
            }
        }
        results.push(row);
        if (!row.passed && row.operation === 'edit_text') break;
    }
    return write(results);
})
