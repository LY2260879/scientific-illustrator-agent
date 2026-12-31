/* Draw a live pen trail, then commit the actual Artwork primitive in its slot. */
(function(key, sprite, handWidth, handHeight, initial, nib){
    var state=$.global[key], doc=app.activeDocument, board=doc.artboards[0].artboardRect;
    var layer=doc.layers.add(), paint=new ExportOptionsPNG24();
    layer.name='Single pen - live hand';
    var inks=[], fixed=[], ink=null;
    function clearInk(){
        while(inks.length)inks.pop().remove();
        ink=null;fixed=[];
    }
    state.releasePen=function(){clearInk();if(layer){layer.remove();layer=null;app.redraw();}};
    var hand=layer.placedItems.add();
    hand.file=new File(sprite);hand.name='Cartoon hand';
    hand.width=handWidth;hand.height=handHeight;
    paint.antiAliasing=true;paint.artBoardClipping=true;paint.transparency=false;
    paint.horizontalScale=paint.verticalScale=Math.min(300,160000/Math.max(board[2]-board[0],board[1]-board[3]));
    function xy(p){return [board[0]+p[0],board[1]-p[1]];}
    function move(p){
        hand.position=xy([p[0]-handWidth*nib[0],p[1]-handHeight*nib[1]]);
    }
    function capture(path){
        doc.exportFile(new File(path),ExportType.PNG24,paint);
    }
    state.penGesture=function(index, color, width, frames, preview, fps){
        var prior=app.coordinateSystem, result='continue';
        app.coordinateSystem=CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
        try {
            var start=new Date().getTime(), rgb=new RGBColor();
            rgb.red=color[0];rgb.green=color[1];rgb.blue=color[2];
            for(var i=0;i<frames.length;i++){
                var frame=frames[i];
                if(frame.phase==='commit'){
                    clearInk();
                    result=state.draw([index]);
                    if(result.indexOf('OK|')!==0)throw Error(result);
                }else if(width && frame.phase==='draw'){
                    if(frame.begin){
                        fixed=[xy(frame.vertices[0])];
                        ink=state.slots[index].pathItems.add();inks.push(ink);
                        ink.name='Wet ink';ink.filled=false;ink.stroked=true;
                        ink.strokeColor=rgb;ink.strokeWidth=width;
                        ink.strokeCap=StrokeCap.ROUNDENDCAP;
                        ink.strokeJoin=StrokeJoin.ROUNDENDJOIN;
                    }
                    for(var j=1;j<frame.vertices.length;j++)fixed.push(xy(frame.vertices[j]));
                    ink.setEntirePath(fixed);
                }
                move(frame.tip);app.redraw();
                if(preview && frame.preview)capture(preview);
                pace(start,i+1,fps);
            }
            return result;
        } finally {
            app.coordinateSystem=prior;
        }
    };
    function pace(start,index,fps){
        var remaining=start+1000*index/fps-new Date().getTime();
        if(remaining>0)$.sleep(Math.round(remaining));
    }
    state.penFinish=function(motion,fps){
        var start=new Date().getTime(), prior=app.coordinateSystem;
        app.coordinateSystem=CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
        try {
            for(var i=0;i<motion.length;i++){
                hand.opacity=100*motion[i][2];move(motion[i]);
                app.redraw();pace(start,i+1,fps);
            }
        } finally {app.coordinateSystem=prior;state.releasePen();}
        return 'finished';
    };
    try {
        var prior=app.coordinateSystem;
        app.coordinateSystem=CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
        move(initial);
        app.coordinateSystem=prior;
        app.redraw();return 'pen ready';
    } catch (error) {
        app.coordinateSystem=prior;
        state.releasePen();throw error;
    }
})
