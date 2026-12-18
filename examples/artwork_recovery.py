"""One bounded save recovery for a verified, session-owned Artwork document."""
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
from shutil import copyfile
from urllib.parse import unquote
from uuid import uuid4

from PIL import Image, ImageChops, ImageDraw

from illustrator.com_client import IllustratorError, jsx_literal, save_ai
from progressive_svg import export_png
from renderer.delivery_evidence import file_hash
from swarm_primitives import verify_scene


def _read_text(client):
    script = r"""(function(){
        var d=app.activeDocument,b=d.artboards[0].artboardRect,out=[];
        for(var i=0;i<d.textFrames.length;i++){
            var t=d.textFrames[i], a=t.geometricBounds, f='', size='', leading='';
            try{
                var c=t.textRange.characterAttributes;
                f=c.textFont.name;size=c.size;leading=c.leading;
            }catch(e){f='';}
            out.push([encodeURIComponent(t.name), a[0]-b[0], b[1]-a[1], a[2]-b[0], b[1]-a[3],
                      encodeURIComponent(f),size,leading].join('|'));
        }
        return out.join('\n');
    })();"""
    fields = [row.split('|') for row in client.execute_jsx(script).splitlines() if row]
    return {unquote(row[0]):dict(bounds=list(map(float,row[1:5])),font=unquote(row[5]),
                                  size=row[6],leading=row[7]) for row in fields}


def compare_recovery(before, after, png_before, png_after, scene):
    requested = {'SCI_TEXT_'+item['id']:item['font'] for item in scene['items'] if item['kind']=='text'}
    text_match = before.keys()==after.keys()==requested.keys()
    max_drift = max((abs(x-y) for name in before.keys() & after.keys()
                     for x,y in zip(before[name]['bounds'],after[name]['bounds'])),default=0)
    fonts_match = text_match and all(
        before[k]['font']==after[k]['font']==font and before[k]['size']==after[k]['size']
        and before[k]['leading']==after[k]['leading'] for k,font in requested.items())
    with Image.open(png_before) as original, Image.open(png_after) as recovered:
        if original.size!=recovered.size:
            return dict(non_text_changed_pixels=None,max_text_bounds_drift_pt=max_drift,font_match=fonts_match)
        mask = Image.new('L',original.size,255)
        painter = ImageDraw.Draw(mask)
        sx,sy = original.width/scene['width'],original.height/scene['height']
        for row in list(before.values())+list(after.values()):
            x,y,x2,y2=row['bounds']
            painter.rectangle((floor(x*sx)-2,floor(y*sy)-2,ceil(x2*sx)+2,ceil(y2*sy)+2),fill=0)
        bands = ImageChops.difference(original.convert('RGB'),recovered.convert('RGB')).split()
        combined = ImageChops.lighter(bands[0],ImageChops.lighter(bands[1],bands[2]))
        changed = ImageChops.multiply(combined,mask).histogram()[0]
        return dict(non_text_changed_pixels=original.width*original.height-changed,
                    max_text_bounds_drift_pt=max_drift,font_match=fonts_match,pixel_text_margin=2)


class _SnapshotDocument:
    def __init__(self,client,key):
        self.client,self.key=client,key

    def execute_jsx(self, script):
        return self.client.execute_jsx(
            "if(!app.documents.length||app.activeDocument!==$.global["+jsx_literal(self.key)+
            "])throw Error('SCI_DOCUMENT_CHANGED');\n"+script,owned_document=False)


def _write_record(folder,record):
    (folder/'recovery.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')


def save_artwork(client, output, preview, scene, original_counts, *, scale=100, allow_recovery=False,
                 cancelled=lambda:False):
    """Export a snapshot only after a known, completed 8700 in the owned document."""
    try:
        client.save_document(output)
    except IllustratorError as original:
        if (not allow_recovery or original.code!='ILLUSTRATOR_SAVE_FAILED' or
                original.native_number!=8700 or output.exists() or not client.available or cancelled()):
            raise
        return _recover(client,output,preview,scene,original_counts,scale,cancelled,original)
    export_png(client,preview,scale=scale)
    return None


def _recover(client,output,preview,scene,counts,scale,cancelled,original):
    folder = output.parent/(output.stem+'-recovery-'+uuid4().hex[:8])
    folder.mkdir()
    record = dict(mode='editable_svg_snapshot',original_error=str(original),native_number=8700,
                  status='started',steps=[])
    _write_record(folder,record)
    key = 'SCI_SNAPSHOT_'+uuid4().hex
    snapshot = folder/'editable.svg'
    try:
        if verify_scene(client,scene)!=counts:
            raise RuntimeError('Original artboard verification changed after failed save')
        before = _read_text(client)
        png_before = folder/'before.png'
        export_png(client,png_before,scale=scale)
        record['steps'].append('owned_artwork_reverified')
        if cancelled():
            raise InterruptedError('Cancelled before saving recovery snapshot')
        client.execute_jsx("""(function(path){
            var file=new File(path), doc=app.activeDocument;
            if(file.exists)throw Error('Snapshot destination already exists');
            var options=new ExportOptionsSVG();
            options.coordinatePrecision=7;options.embedRasterImages=false;options.preserveEditability=true;
            doc.exportFile(file,ExportType.SVG,options);
            if(app.activeDocument!==doc)throw Error('SCI_DOCUMENT_CHANGED');
            return 'snapshot complete';
        })(DATA);""".replace('DATA',jsx_literal(snapshot.as_posix())))
        if cancelled():
            raise InterruptedError('Cancelled after recovery snapshot')
        content = snapshot.read_bytes()
        if b'<i:aipgf' not in content or not content.rstrip().endswith(b'</svg>'):
            raise RuntimeError('Editable SVG snapshot has no complete Illustrator edit data')
        record['snapshot_sha256'] = sha256(content).hexdigest()
        record['steps'].append('editable_svg_verified')
        _write_record(folder,record)
        # The captured SVG can change the original owned document's name.
        # Open a byte-for-byte copy under a different path to obtain a separate document.
        borrowed_file = folder/'restore-copy.svg'
        copyfile(snapshot,borrowed_file)
        client.execute_jsx("""(function(path,key){
            var original=app.activeDocument, restored=app.open(new File(path));
            if(restored===original)throw Error('Backup did not create an independent document');
            $.global[key]=restored;return 'restored copy opened';
        })(DATA);""".replace('DATA',jsx_literal(borrowed_file.as_posix())+','+jsx_literal(key)))
        restored = _SnapshotDocument(client,key)
        verified = verify_scene(restored,scene)
        if verified!=counts:
            raise RuntimeError('Recovered artboard has different verified objects')
        if cancelled():
            raise InterruptedError('Cancelled before native recovery save')
        save_ai(restored.execute_jsx,output)
        record['steps'].append('restored_copy_saved')
        if cancelled():
            raise InterruptedError('Cancelled after native recovery save')
        readback = folder/'readback.ai'
        saved_digest = file_hash(output)
        copyfile(output,readback)
        if file_hash(readback)!=saved_digest:
            raise RuntimeError('Recovered AI changed while copying for readback')
        restored.execute_jsx("""(function(path,key){
            var draft=$.global[key];delete $.global[key];
            draft.close(SaveOptions.DONOTSAVECHANGES);
            $.global[key]=app.open(new File(path));
            return 'native recovery copy reopened';
        })(DATA);""".replace('DATA',jsx_literal(readback.as_posix())+','+jsx_literal(key)))
        if verify_scene(restored,scene)!=counts or file_hash(output)!=saved_digest:
            raise RuntimeError('Reopened recovery does not match the original verified artwork')
        export_png(restored,preview,scale=scale)
        after = _read_text(restored)
        comparison = compare_recovery(before,after,png_before,preview,scene)
        record.update(comparison,native_match=True,ai_sha256=saved_digest,before_png_sha256=file_hash(png_before),
                      final_png_sha256=file_hash(preview),status='saved')
        record['steps'].append('reopened_native_copy_verified')
    except InterruptedError:
        record['status']='cancelled'
        raise
    except (RuntimeError,OSError,ValueError) as failure:
        record.update(status='failed',failure=str(failure))
        raise IllustratorError(f'{original}; editable SVG recovery: {failure}',
                               code=original.code,native_number=8700) from original
    finally:
        _write_record(folder,record)
        if client.available:
            client.execute_jsx("""(function(key){
                var doc=$.global[key];delete $.global[key];
                if(doc&&app.documents.length&&app.activeDocument===doc)
                    doc.close(SaveOptions.DONOTSAVECHANGES);
                return 'recovery copy released';
            })(KEY);""".replace('KEY',jsx_literal(key)),owned_document=False)
    return record
