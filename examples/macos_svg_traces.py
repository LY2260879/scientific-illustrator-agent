"""Use Illustrator's imported geometry for the optional Mac SVG presentation."""
from __future__ import annotations

import math

from illustrator.com_client import jsx_literal


# Sample one contour per unit. Never connect unrelated subpaths or convert
# live text to outlines. Keep the amount of DOM work per unit bounded.
_READ = """(function(key,count){
    var doc=$.global[key], result=[];
    function contour(group) {
        var budget=64, best=null, score=-1;
        function walk(item,depth) {
            if (budget<=0 || depth>8) return;
            budget -= 1;
            var type=item.typename;
            if (type==='PathItem') {
                if (item.guides || item.clipping || (!item.filled && !item.stroked)) return;
                var n=item.pathPoints.length;
                if(n<2 || n>128) return;
                var size=item.width+item.height;
                if(size>score){best=item;score=size;}
                return;
            }
            if(type!=='GroupItem' && type!=='CompoundPathItem') return;
            var children=type==='GroupItem'?item.pageItems:item.pathItems;
            for(var j=0, n=children.length;j<n && budget>0;j++)walk(children[j],depth+1);
        }
        walk(group,0);
        if(!best) return '';
        var parts=[best.closed?1:0], pts=best.pathPoints;
        for(var i=0,n=pts.length;i<n;i++){
            var point=pts[i];
            parts.push(point.anchor.join(','),point.leftDirection.join(','),point.rightDirection.join(','));
        }
        return parts.join(',');
    }
    var board=doc.artboards[0].artboardRect;
    result.push(board.join(','));
    for(var i=0;i<count;i++){
        var unit=doc.groupItems.getByName('SCIUNIT'+('00000'+i).slice(-5));
        result.push(contour(unit));
    }
    return result.join(';');
})"""


def _trace(row, board, bounds):
    if not row:
        # Live text or no simple contour. Move across the group once.
        x, y, right, bottom = bounds
        return [[x, (y+bottom)/2], [right, (y+bottom)/2]]
    from swarm_primitives import item_trace
    closed, *coords = map(float, row.split(','))
    if closed not in (0, 1) or not 12 <= len(coords) <= 768 or len(coords) % 6:
        raise ValueError('Invalid SVG contour')
    left, top, right, bottom = board

    def position(i):
        return [(coords[i]-left)/(right-left), (top-coords[i+1])/(top-bottom)]

    anchors, handles = [], []
    for i in range(0, len(coords), 6):
        anchors.append(position(i))
        handles.append({'left': position(i+2), 'right': position(i+4)})
    if not all(math.isfinite(value) for value in coords):
        raise ValueError('Non-finite SVG contour')
    curved = any(h['left'] != p or h['right'] != p for p, h in zip(anchors, handles))
    return item_trace(dict(kind='path', points=anchors, closed=bool(closed),
                           handles=handles if curved else []))


def add_svg_traces(client, key, waves, count):
    """Read only the prepared SVG, including when the reveal slots are hidden."""
    script = _READ + '(' + jsx_literal(key) + ',' + str(count) + ');'
    header, *rows = client.execute_jsx(script, owned_document=False).split(';')
    board = list(map(float, header.split(',')))
    if (len(rows) != count or len(board) != 4 or not all(map(math.isfinite, board))
            or board[0] >= board[2] or board[1] <= board[3]):
        raise ValueError('Invalid SVG artboard or contour count')
    for wave in waves:
        for job in wave:
            job['trace'] = _trace(rows[job['index']], board, job['bounds'])
    return sum(bool(row) for row in rows)
