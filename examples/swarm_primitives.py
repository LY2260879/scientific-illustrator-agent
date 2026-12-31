"""Plan spatial waves and create native paths/text through the bundled COM renderer."""
from __future__ import annotations

import logging
import math
from urllib.parse import unquote
import re
from pathlib import Path

from illustrator.com_client import IllustratorError, jsx_literal
from illustrator.jsx_builder import NATIVE_TEXT
from layout.occlusion import compile_spatial, group_path
# Preserve the public names used by existing scripts and presentation modes.
from layout.artwork import (item_bounds, item_trace, prepare_arrow, validate_arrow,
                            text_alignment, validate_closed_edges, validate_gradient, validate_scene)

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'src/illustrator/jsx/artwork.jsx'
ARROW_TEMPLATE = ROOT / 'src/illustrator/jsx/native_arrows.jsx'
ARROW_PATH = ROOT / 'src/illustrator/jsx/arrow_path.jsx'

INITIALIZE = '''function initializeSwarm(scene,key){
    var doc=app.activeDocument, layers={}, groups={}, slots=[];
    var blank=doc.layers.length===1 && doc.layers[0].pageItems.length===0 ? doc.layers[0] : null;
    var masks=[];
    for(var order=0;order<scene.items.length;order++){
        var i=scene.stack_order ? scene.stack_order[order] : order;
        var item=scene.items[i], layerKey='L'+item.layer;
        if(!layers[layerKey]){
            var layer=doc.layers.add(); layer.name=item.layer; layers[layerKey]=layer;
        }
        var parent=layers[layerKey], path=item.group_path || (item.group?[item.group]:[]);
        var groupKey=layerKey.length+':'+layerKey;
        for(var g=0;g<path.length;g++){
            groupKey+='|'+path[g].length+':'+path[g];
            if(!groups[groupKey]){
                groups[groupKey]=parent.groupItems.add();
                groups[groupKey].name='SCI_GROUP_'+path[g];
            }
            parent=groups[groupKey];
        }
        slots[i]=parent.groupItems.add();
        slots[i].name='SWARM_SLOT'+('00000'+i).slice(-5);
    }
    var state=$.global[key]={slots:slots,textRecovery:[],swatches:{}};
    state.finish=function(){
        if(app.activeDocument!==doc || state.total!==slots.length)throw Error('Incomplete or inactive scene');
        state.releaseArrows();
        for(var n=0;n<slots.length;n++){
            var slot=slots[n];
            if(slot.pageItems.length!==1)throw Error('Unexpected slot contents: '+n);
            var leaf=slot.pageItems[0];
            leaf.move(slot,ElementPlacement.PLACEBEFORE);
            if(scene.items[n].clipping)masks.push(leaf);
            if(slot.pageItems.length)throw Error('Could not release slot '+n);
            slot.remove();
        }
        for(var m=0;m<masks.length;m++){
            var mask=masks[m], owner=mask.parent;
            mask.move(owner,ElementPlacement.PLACEATBEGINNING);
            mask.stroked=false;mask.filled=false;mask.clipping=true;owner.clipped=true;
        }
        if(blank && !blank.pageItems.length && !blank.layers.length && doc.layers.length>1)blank.remove();
        app.redraw();
        return 'finished|'+masks.length+'|'+doc.gradients.length;
    };
    app.executeMenuCommand('fitin'); app.redraw(); return 'ready';
}'''


def plan_primitive_waves(scene, agents, max_waves=72):
    """Split the densest spatial axis by work, then batch in stable paint order."""
    scene = compile_spatial(scene)
    if not 2 <= agents <= 30 or max_waves < 1:
        raise ValueError('agents must be 2..30 and max_waves must be positive')
    width, height = scene['width'], scene['height']
    items = scene['items']
    boxes, centers, traces, costs = [], [], [], []
    for item in items:
        box = item_bounds(item, width, height)
        boxes.append(box)
        centers.append(((box[0]+box[2])*width/2, (box[1]+box[3])*height/2))
        route = item_trace(item)
        length = sum(math.dist(a,b) for a,b in zip(route,route[1:]))
        traces.append([[x/width, y/height] for x,y in route])
        costs.append(1 + .65*('gradient' in item) + 3*(item['kind']=='text') +
                     .12*len(item.get('points',())) + min(2,length/math.hypot(width,height)*3))
    order = scene.get('stack_order', range(len(items)))
    rank = {i:n for n,i in enumerate(order)}

    def split_region(region, count):
        if count == 1:
            return [sorted(region, key=rank.get)]
        axis = max(range(2), key=lambda a: max(centers[i][a] for i in region) -
                   min(centers[i][a] for i in region))
        region.sort(key=lambda i: centers[i][axis])
        left = count//2
        goal = sum(costs[i] for i in region)*left/count
        prefix = [0.]
        for i in region:
            prefix.append(prefix[-1]+costs[i])
        cut = min(range(left, len(region)-(count-left)+1), key=lambda n: abs(prefix[n]-goal))
        return split_region(region[:cut],left)+split_region(region[cut:],count-left)

    lanes = split_region(list(order), min(len(items),agents))
    # Keep enough motion per commit to see short paths; avoid 1 redraw per trivial part.
    count = min(max_waves, max(map(len,lanes)), max(1, math.ceil(len(items)/len(lanes)/1.65)))
    waves = []
    for step in range(count):
        jobs = []
        for agent,lane in enumerate(lanes):
            indices = lane[step*len(lane)//count:(step+1)*len(lane)//count]
            if not indices:
                continue
            strokes = [traces[i] for i in indices]
            bounds = [fn(boxes[i][axis] for i in indices) for axis,fn in enumerate((min,min,max,max))]
            jobs.append(dict(agent=agent, indices=indices, bounds=bounds, strokes=strokes,
                             trace=strokes[0], cost=round(sum(costs[i] for i in indices),3)))
        waves.append(jobs)
    return waves


def initialize_scene(client, scene, key, *, fresh=False, locked=False):
    """Only explicitly fresh jobs may replace a damaged, still-empty palette document."""
    palette = fresh and any(item.get('gradient') for item in scene['items'])
    if not palette:
        return client.execute_jsx(installation_script(scene, key))
    failures = []
    try:
        for attempt in range(3):
            result = client.execute_jsx(installation_script(scene, key, reserve=True, failures=failures))
            if not result.startswith('PALETTE|'):
                if not result.startswith('cached|'):
                    raise RuntimeError(result)
                return result
            failures.append(result)
            logging.warning('Blank palette attempt %d: %s', attempt + 1, result)
            # Ignore earlier PARMs and errors reported by remove() itself.
            terminal, _, rest = result.partition('; cleanup=')
            cleanup = rest.partition('; prior=')[0]
            parm = re.search(r'\b(?:1346458189|PARM)\b', terminal, re.I)
            exhausted = re.search(r'Gradient setup .+ setStops attempt 3 line \d+: ', terminal)
            isolated = cleanup == 'removed' or cleanup.startswith('failed:')
            if not (parm and exhausted and isolated and attempt < 2):
                raise IllustratorError('; '.join(failures), code='ILLUSTRATOR_PARM' if parm else 'ILLUSTRATOR_JSX_FAILED')
            if locked:
                client.release_active_document()
            client.create_document(scene['width'], scene['height'])
            if locked:
                client.lock_active_document()
    finally:
        if failures and client.available:
            # References are recorded synchronously before the first drawing wave.
            closed = client.execute_jsx(r"""(function(k){
                var pending=$.global[k], notes=[];
                if(!pending)throw Error('Missing blank palette ownership');
                while(pending.length){
                    var d=pending[pending.length-1];
                    if(d.pageItems.length)throw Error('Refusing to discard nonempty document');
                    for(var n=0;n<2;n++){
                        try { d.close(SaveOptions.DONOTSAVECHANGES); break; }
                        catch(e){
                            if(!/1346458189|\bPARM\b/i.test(String(e)))throw e;
                            notes.push(String(e));
                            var open=false;
                            for(var i=0;i<app.documents.length;i++)if(app.documents[i]===d)open=true;
                            if(!open)break;
                            if(n || d.pageItems.length)throw Error(notes.join(' | '));
                            $.gc();
                        }
                    }
                    pending.pop();
                }
                delete $.global[k];
                return notes.join(' | ');
            })(KEY);""".replace('KEY',jsx_literal(key+'FailedPalettes')),owned_document=False)
            if closed:
                logging.warning('Blank palette close recovered: %s', closed)


def finish_scene(client, key):
    result=client.execute_jsx('$.global['+jsx_literal(key)+'].finish();')
    if not result.startswith('finished|'):
        raise RuntimeError(result)
    return dict(zip(('masks','document_gradients'), map(int,result.split('|')[1:])))


def installation_script(scene, key, *, reserve=False, failures=()):
    scene = dict(compile_spatial(scene), arrow_library=(ROOT/'src/illustrator/assets/arrow-styles.ai').as_posix())
    scene = {k:v for k,v in scene.items() if k in ('items','width','height','stack_order','arrow_library')}
    scene['items']=[prepare_arrow(o) for o in scene['items']]
    scene['items'] = [dict(o, block_align=text_alignment(o)[0]) if o['kind']=='text' else o
                      for o in scene['items']]
    # Keep the scene and renderer in one ExtendScript closure for the entire run.
    setup = '(function(){' + INITIALIZE + '\n' + NATIVE_TEXT + '\n'
    setup += '\n'.join(t.read_text(encoding='utf-8') for t in (ARROW_TEMPLATE,ARROW_PATH,TEMPLATE))
    setup += '\nvar scene=' + jsx_literal(scene) + ', key=' + jsx_literal(key) + ';\n'
    setup += 'var reserved=null, notice=' + jsx_literal('; '.join(failures)) + ';'
    if reserve:
        setup += '''
        var owner=app.activeDocument;
        if(owner.pageItems.length)throw Error('Palette preparation requires a new blank document');
        reserved={};
        $.global[key]={swatches:reserved,textRecovery:[]};
        var palette=renderArtwork({items:scene.items,session_key:key,palette_only:true});
        if(palette.indexOf('OK|')!==0){
            if(app.activeDocument!==owner || owner.pageItems.length)throw Error(palette);
            var failed=key+'FailedPalettes';
            if(!$.global[failed])$.global[failed]=[];
            $.global[failed].push(owner);
            return 'PALETTE|'+palette;
        }
        if(palette.length>3)notice+=palette.substr(3);
        '''
    return setup + '''
        initializeSwarm(scene,key);
        $.gc();
        var state=$.global[key]; state.total=0; state.texts=0;
        if(reserved)state.swatches=reserved;
        installNativeArrowTemplates(scene,state,key);
        state.draw=function(indices){
            $.gc();
            var items=[], texts=state.texts;
            for(var i=0;i<indices.length;i++){
                var index=indices[i], item=scene.items[index];
                item.swarm_index=index; items.push(item);
                if(item.kind==='text') texts++;
            }
            var total=state.total+items.length;
            var result=renderArtwork({items:items,session_key:key,defer_redraw:true,
                defer_validation:true,expected_total:total,expected_text_total:texts});
            if(result.indexOf('OK|')===0){
                if(notice){result+=' Palette preparation: '+notice; notice='';}
                state.total=total;state.texts=texts;
            }
            return result;
        };
        return 'cached|'+scene.items.length;
    })();'''


def draw_primitive_wave(client, scene, key, indices, completed, texts):
    script = '$.global[' + jsx_literal(key) + '].draw(' + jsx_literal(indices) + ');'
    result = client.execute_jsx(script)
    if not result.startswith(f'OK|{completed}|{texts}|'):
        if '1346458189' in result or "('PARM')" in result:
            raise IllustratorError(result, code='ILLUSTRATOR_PARM')
        raise RuntimeError(result)
    return result.split('|', 3)[3]


def text_recovery_events(client,key):
    payload = client.execute_jsx(r"""(function(key){
        var events=$.global[key].textRecovery,out=[];
        for(var i=0;i<events.length;i++){
            var e=events[i], row=[e.object,e.stage,e.status,e.original,e.final||''];
            for(var j=0;j<row.length;j++)row[j]=encodeURIComponent(row[j]);
            out.push(row.join('|'));
        }
        return out.join('\n');
    })(KEY);""".replace('KEY',jsx_literal(key)))
    return [dict(zip(('object','stage','status','original','final'),map(unquote,row.split('|'))))
            for row in payload.splitlines() if row]


def verify_scene(client, scene):
    scene = compile_spatial(scene)
    expected = {('SCI_TEXT_' if item['kind'] == 'text' else 'SCI_PATH_') + item['id']:
                item['text'] if item['kind']=='text' else None for item in scene['items']}
    gradients = {'SCI_PATH_' + item['id']: item['gradient'] for item in scene['items'] if 'gradient' in item}
    arrows = {item['id']: prepare_arrow(item) for item in scene['items'] if item['kind']=='arrow'}
    basic_shapes = {'SCI_PATH_' + item['id']: 8 if item.get('radius') and item['kind']=='rect' else 4
                    for item in scene['items'] if item['kind'] in ('rect','ellipse')}
    clips = {'SCI_PATH_'+i['id']:True for i in scene['items'] if i.get('clipping')}
    compounds = ['SCI_PATH_' + item['id'] for item in scene['items'] if 'hole' in item]
    script = '''(function(expected,gradients,arrows,basicShapes,compounds,clips){
        NATIVE_TEXT
        var doc=app.activeDocument, seen={}, leaves=0, heads={}, nativeCount=0, geometryCount=0, backends=[];
        var board=doc.artboards[0].artboardRect;
        if(doc.rasterItems.length || doc.placedItems.length) throw new Error('Raster output');
        for(var id in arrows){
            if(!arrows.hasOwnProperty(id))continue;
            var spec=arrows[id], shaft=doc.pathItems.getByName('SCI_PATH_'+id);
            var geometry=spec.geometry, dashed=shaft.parent.name==='SCI_ARROW_'+id;
            if(!shaft.editable)throw Error('Uneditable arrow: '+id);
            if(shaft.closed || dashed){
                geometryCount++;
                backends.push(encodeURIComponent(id)+'=geometric_arrows');
                if(!geometry || spec.arrow_backend==='native')throw Error('Unexpected geometric arrow: '+id);
                if(dashed){
                    if(!geometry.shaft || !shaft.parent.editable || shaft.closed || !shaft.stroked ||
                       shaft.parent.pathItems.length!==1+geometry.heads.length)throw Error('Invalid dashed shaft: '+id);
                    for(var j=0;j<geometry.heads.length;j++){
                        var name='SCI_HEAD_'+id+'_'+j, head=shaft.parent.pathItems.getByName(name);
                        if(!head.editable || !head.closed || !head.filled || head.stroked || head.pathPoints.length!==3)
                            throw Error('Invalid geometry arrowhead: '+name);
                        heads[name]=true;
                    }
                }else if(!geometry.outline || !shaft.filled || shaft.stroked){
                    throw Error('Expected a single filled arrow outline: '+id);
                }
            }else{
                nativeCount++;
                backends.push(encodeURIComponent(id)+'=native_arrow_styles');
                if(!spec.attempt_native || !shaft.stroked)throw Error('Native arrow was not requested: '+id);
            }
        }
        for(var i=0;i<doc.pageItems.length;i++){
            var item=doc.pageItems[i];
            if(item.typename==='GroupItem' || item.parent.typename==='CompoundPathItem') continue;
            if(heads[item.name]){delete heads[item.name];continue;}
            if(!expected.hasOwnProperty(item.name) || seen[item.name]) throw new Error('Unexpected primitive');
            if(expected[item.name]!==null) verifyNativeTextFrame(item,expected[item.name]);
            else {
                var kind='PathItem';
                for(var j=0;j<compounds.length;j++) if(compounds[j]===item.name) kind='CompoundPathItem';
                if(item.typename!==kind) throw Error('Expected '+kind+': '+item.name);
            }
            if(basicShapes.hasOwnProperty(item.name) &&
               (!item.editable || !item.closed || item.clipping!==!!clips[item.name] || item.pathPoints.length!==basicShapes[item.name]))
                throw Error('Incomplete basic shape: '+item.name);
            if(gradients.hasOwnProperty(item.name)){
                var spec=gradients[item.name], paint=item.fillColor, stops=spec.stops;
                if(paint.typename!=='GradientColor' || paint.gradient.gradientStops.length!==stops.length)
                    throw new Error('Native gradient missing: '+item.name);
                if(spec.type==='radial'){
                    var bounds=item.geometricBounds, radius=(bounds[2]-bounds[0])/2;
                    var focus=[paint.origin[0]-board[0],board[1]-paint.origin[1]];
                    // Illustrator 26 reports gradient origins at integer-point precision.
                    if(paint.gradient.type!==GradientType.RADIAL ||
                       Math.abs(focus[0]-spec.center[0])>1.001 || Math.abs(focus[1]-spec.center[1])>1.001 ||
                       Math.abs(paint.length-radius)>.02)
                        throw Error('Radial geometry changed: '+item.name+' focus '+focus+
                                    ' expected '+spec.center+' radius '+paint.length+' expected '+radius);
                } else {
                    var expectedAngle=Math.atan2(spec.start[1]-spec.end[1],spec.end[0]-spec.start[0]);
                    var actualAngle=Math.atan2(paint.matrix.mValueB,paint.matrix.mValueA);
                    var difference=actualAngle-expectedAngle;
                    if(paint.gradient.type!==GradientType.LINEAR ||
                       Math.abs(Math.atan2(Math.sin(difference),Math.cos(difference)))>.0001)
                        throw new Error('Gradient direction changed: '+item.name);
                }
                for(var j=0;j<stops.length;j++){
                    var actual=paint.gradient.gradientStops[j], ink=actual.color;
                    var stop=stops[j], rgb=parseInt(stop.color.substring(1),16);
                    if(Math.abs(actual.rampPoint-stop.offset)>.01 ||
                       Math.abs(actual.opacity-(stop.opacity===undefined ? 100 : stop.opacity))>.01 ||
                       ink.typename!=='RGBColor' || Math.abs(ink.red-(rgb>>>16))>.51 ||
                       Math.abs(ink.green-((rgb>>>8)&255))>.51 || Math.abs(ink.blue-(rgb&255))>.51)
                        throw new Error('Gradient stop changed: '+item.name);
                }
            }
            seen[item.name]=true; leaves++;
        }
        var count=0; for(var name in expected){if(expected.hasOwnProperty(name)) count++;}
        if(count!==leaves) throw new Error('Missing primitive');
        return 'verified|'+leaves+'|'+nativeCount+'|'+geometryCount+'|'+doc.pathItems.length+'|'+backends.join(',');
    })'''.replace('NATIVE_TEXT',NATIVE_TEXT) + '(' + ','.join(map(jsx_literal, (expected,gradients,arrows,basic_shapes,compounds,clips))) + ');'
    result = client.execute_jsx(script).split('|')
    if result[:2] != ['verified',str(len(scene['items']))]:
        raise RuntimeError(result)

    if scene.get('occlusions') or arrows or any(item['kind']=='path' or group_path(item) for item in scene['items']):
        objects = []
        for item in scene['items']:
            prefix = 'SCI_TEXT_' if item['kind']=='text' else 'SCI_PATH_'
            objects.append(dict(id=item['id'], name=prefix+item['id'], layer=item['layer'],
                                group_path=group_path(item), clipping=item.get('clipping',False), points=item.get('points'), handles=item.get('handles'),
                                hole=item.get('hole'), closed=bool(item.get('closed')),
                                geometry=arrows.get(item['id'],{}).get('geometry')))
        verifier = (ROOT/'src/illustrator/jsx/verify_occlusion.jsx').read_text(encoding='utf-8-sig')
        relations=scene.get('occlusions',[])
        check = verifier+'('+jsx_literal(relations)+','+jsx_literal(objects)+');'
        if client.execute_jsx(check) != 'verified|'+str(len(relations)):
            raise RuntimeError('Native occlusion inspection failed')
    return dict(native_arrows=int(result[2]), geometric_arrows=int(result[3]), path_items=int(result[4]),
                verified_basic_shapes=len(basic_shapes),
                arrow_backends={unquote(name): backend for name, backend in
                                (pair.split('=',1) for pair in result[5].split(',') if pair)})


def write_commands(scene, path, agents, duration, waves=None):
    """Emit a standalone JSX command file for app.DoJavaScriptFile(path)."""
    waves = waves or plan_primitive_waves(scene, agents)
    key = 'SCI_SWARM_COMMANDS'
    parts = ['// Native Illustrator primitive reconstruction. Native Artwork replay.',
             '// Run with Illustrator.Application.DoJavaScriptFile using an absolute path.',
             '(function(){',
             f"app.documents.add(DocumentColorSpace.RGB,{scene['width']},{scene['height']});",
             installation_script(scene, key), 'var result;']
    for jobs in waves:
        indices = [index for job in jobs for index in job['indices']]
        parts.append(f'result=$.global[{jsx_literal(key)}].draw({jsx_literal(indices)});')
        parts.append("if(result.indexOf('OK|')!==0) throw new Error(result);")
        parts.append(f'$.sleep({round(duration * 1000 / len(waves))});')
    parts.extend([f'$.global[{jsx_literal(key)}].finish();',
                  f'delete $.global[{jsx_literal(key)}];', 'return result;', '})();'])
    path.write_text('\n'.join(parts), encoding='utf-8')
