/* ES3, native, single-story scientific labels. Offsets use Illustrator CR breaks. */
function scientificStyles(frame) {
    var styles=[], chars=frame.characters;
    if (!chars.length || chars.length !== frame.contents.length || frame.story.textFrames.length !== 1)
        throw Error('Expected a nonempty, unthreaded label with one character per offset');
    for (var i=0; i<chars.length; i++) {
        var ch=chars[i], a=ch.characterAttributes;
        styles.push({font:a.textFont.name, size:a.size, shift:a.baselineShift, fill:a.fillColor,
                     auto:a.autoLeading, leading:a.leading, align:ch.paragraphAttributes.justification});
    }
    return styles;
}

function writeScientificLabel(frame, value, styles) {
    frame.contents=value;
    var chars=frame.characters, i, ch, a, s;
    if (chars.length !== styles.length || frame.contents !== value) throw Error('Text length mismatch');
    for (i=0; i<chars.length; i++) {
        ch=chars[i]; a=ch.characterAttributes; s=styles[i];
        if (!i || value.charAt(i-1)==='\r') ch.paragraphAttributes.justification=s.align;
        if (a.textFont.name !== s.font) a.textFont=app.textFonts.getByName(s.font);
        a.size=s.size;
        a.autoLeading=s.auto;
        if (!s.auto) a.leading=s.leading;
        a.fillColor=s.fill;
        a.baselineShift=s.shift;
    }
    var actual=scientificStyles(frame);
    for (i=0; i<actual.length; i++) {
        a=actual[i]; s=styles[i];
        if (a.font!==s.font || Math.abs(a.size-s.size)>.01 || Math.abs(a.shift-s.shift)>.01 ||
            a.auto!==s.auto || (!s.auto && Math.abs(a.leading-s.leading)>.01) ||
            ((!i || value.charAt(i-1)==='\r') && a.align!==s.align))
            throw Error('Scientific style mismatch at '+i+' in '+frame.name);
    }
}

// Replacement characters inherit corresponding positions. Extra text inherits
// nearby unshifted body type. Optional runs are relative to the inserted span.
function editScientificText(frame, start, length, replacement, runs) {
    var before=frame.contents, old=scientificStyles(frame), end=start+length, i, j;
    if (start!==Math.floor(start) || length!==Math.floor(length) || start<0 || length<0 || end>old.length)
        throw Error('Invalid text range');
    replacement=String(replacement).replace(/\r\n|\n/g,'\r');
    var value=before.slice(0,start)+replacement+before.slice(end);
    if (!value || /[\uD800-\uDFFF]/.test(value)) throw Error('Unsupported character range');
    var body=null;
    for (i=0; i<old.length && !body; i++) {
        var left=old[start-1-i], right=old[start+i];
        if (left && !left.shift) body=left;
        else if (right && !right.shift) body=right;
    }
    var next=old.slice(0,start);
    for (i=0; i<replacement.length; i++) {
        var src=i<length ? old[start+i] : body || old[0], copy={};
        for (var key in src) if (src.hasOwnProperty(key)) copy[key]=src[key];
        if (i>=length) copy.shift=0;
        next.push(copy);
    }
    for (i=0; runs && i<runs.length; i++) {
        var run=runs[i];
        if (run.start!==Math.floor(run.start) || run.length!==Math.floor(run.length) ||
            run.start<0 || run.length<1 || run.start+run.length>replacement.length)
            throw Error('Run outside replacement');
        if (run.font) app.textFonts.getByName(run.font);
        for (j=start+run.start; j<start+run.start+run.length; j++) {
            if (run.font) next[j].font=run.font;
            if (run.size!==undefined) next[j].size=run.size;
            if (run.shift!==undefined) next[j].shift=run.shift;
        }
    }
    next=next.concat(old.slice(end));
    try { writeScientificLabel(frame,value,next); }
    catch (failure) {
        try { writeScientificLabel(frame,before,old); }
        catch (rollback) {
            var combined = Error(String(failure)+' / restore: '+String(rollback));
            combined.writeFailure = {error:String(failure), line:failure.line};
            combined.restoreFailure = {error:String(rollback), line:rollback.line};
            throw combined;
        }
        throw failure;
    }
}
