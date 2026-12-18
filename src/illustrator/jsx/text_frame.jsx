/* One native point-text object per logical label. Keep paragraph breaks editable. */
function nativeTextContents(value) {
    return String(value).replace(/\r\n|\n/g, "\r");
}

function createNativeTextFrame(doc, parent, name, value, position) {
    var frame=doc.textFrames.pointText(position);
    frame.move(parent,ElementPlacement.PLACEATBEGINNING);
    frame.name=name;
    frame.contents=nativeTextContents(value);
    // Compose the new story before the range receives style writes.
    app.redraw();
    return frame;
}

function verifyNativeTextFrame(frame, value) {
    if (frame.typename !== "TextFrame" || !frame.editable ||
        frame.contents !== nativeTextContents(value))
        throw new Error("Text block integrity failed: " + frame.name);
}

function applyNativeTextFont(frame, name) {
    var font;
    try { font=app.textFonts.getByName(name); }
    catch (lookupError) {
        // A text-engine error is distinct from an unavailable catalog entry.
        if (/1346458189|PARM/i.test(String(lookupError))) throw lookupError;
        return false;
    }
    frame.textRange.characterAttributes.textFont=font;
    return true;
}

function applyNativeParagraphLayout(frame, leading, alignment) {
    if(leading !== undefined && leading !== null){
        frame.textRange.characterAttributes.autoLeading=false;
        frame.textRange.characterAttributes.leading=leading;
    }
    if(alignment){
        var modes={left:Justification.LEFT,center:Justification.CENTER,right:Justification.RIGHT};
        frame.textRange.paragraphAttributes.justification=modes[alignment];
    }
}
