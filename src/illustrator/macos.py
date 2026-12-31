"""Apple events for the local Illustrator JSX client. No shell or GUI scripting."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote
from uuid import uuid4

from .com_client import IllustratorError, jsx_literal


# Only the filename crosses argv. Large JSX and multiline results stay in files.
_APPLESCRIPT = """on run argv
    set payload to POSIX file (item 1 of argv) as alias
    with timeout of {seconds} seconds
        tell application id "com.adobe.illustrator"
            do javascript payload
        end tell
    end timeout
end run
"""

# Keep ownership checks and mutations in one event. Never guess the owner
# from a filename, an artboard name, a selection or a document index.
_PROGRAM = r"""
(function (source, output, key, owned) {
    var previous = app.userInteractionLevel, response;
    try {
        app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;
        if (owned && (!app.documents.length || !$.global[key] ||
                      app.activeDocument !== $.global[key])) {
            response = "changed\n";
        } else {
            // File.write normalizes line endings on Mac. Protect Illustrator
            // paragraph breaks (CR) before writing a multiline result.
            response = String(eval(source));
            response = response.indexOf("\r") < 0 ? "ok\n" + response : "encoded\n" + encodeURIComponent(response);
        }
    } catch (e) {
        response = "error\n" + e.number + "\n" + e.message + " (JSX line " + e.line + ")";
    } finally {
        app.userInteractionLevel = previous;
    }
    var file = new File(output);
    file.encoding = "UTF-8";
    if (!file.open("w")) throw Error("Unable to write JSX response");
    try { file.write(response); } finally { file.close(); }
    return "done";
})
"""


def _apple_error(detail):
    if '-1743' in detail or '-1744' in detail:
        return IllustratorError(
            'Allow the calling app to control Illustrator in System Settings > '
            'Privacy & Security > Automation. ' + detail, code='MAC_AUTOMATION_DENIED')
    if '-1712' in detail:
        return _timeout()
    if '-10814' in detail or '-1728' in detail:
        return IllustratorError('Check that desktop Illustrator is installed and can launch. ' + detail,
                                code='MAC_ILLUSTRATOR_UNAVAILABLE')
    return IllustratorError('Check Illustrator startup and modal dialogs. ' + detail,
                            code='MAC_APPLE_EVENT_FAILED')


def _timeout():
    return IllustratorError('Illustrator timed out. Inspect the document before any new operation.',
                            code='ILLUSTRATOR_COMMAND_TIMEOUT')


def _decode(response):
    status, sep, data = response.partition('\n')
    if sep and status == 'ok':
        return data
    if sep and status == 'encoded':
        return unquote(data, errors='strict')
    if status == 'changed':
        raise IllustratorError('The active Illustrator document changed. Drawing stopped.',
                               code='ILLUSTRATOR_DOCUMENT_CHANGED')
    if status == 'error':
        number, _, message = data.partition('\n')
        code = 'ILLUSTRATOR_JSX_FAILED'
        if 'SCI_DOCUMENT_CHANGED' in message:
            code = 'ILLUSTRATOR_DOCUMENT_CHANGED'
        elif '1346458189' in message or number == '1346458189' or "('PARM')" in message:
            code = 'ILLUSTRATOR_PARM'
        raise IllustratorError(f'Illustrator JSX error {number}: {message}', code=code,
                               native_number=int(number) if number.lstrip('-').isdigit() else None)
    raise IllustratorError('Missing or incomplete Illustrator response.', code='MAC_INVALID_RESPONSE')


class AppleScriptSession:
    """One session key per client, retained by Illustrator across Apple events."""

    def __init__(self, timeout):
        self.key = 'SCI_MAC_' + uuid4().hex
        self.seconds = max(1, int(timeout) - 5)
        self.stopped = False

    def execute(self, script, owned=False):
        if self.stopped:
            raise IllustratorError('AppleScript session stopped after an uncertain result.')
        try:
            with TemporaryDirectory(prefix='sia-') as folder:
                source = Path(folder) / 'request.jsx'
                reply = Path(folder) / 'response.txt'
                args = (script, reply.as_posix(), self.key, owned)
                source.write_text(_PROGRAM + '(' + ','.join(map(jsx_literal, args)) + ');',
                                  encoding='ascii')
                result = subprocess.run(
                    ['osascript', '-', str(source)], input=_APPLESCRIPT.format(seconds=self.seconds),
                    capture_output=True, encoding='utf-8', errors='replace', timeout=self.seconds + 2)
                if result.returncode:
                    self.stopped = True
                    raise _apple_error(result.stderr.strip())
                if not reply.is_file():
                    self.stopped = True
                    raise IllustratorError('Illustrator did not return a result. Check scripting permissions.',
                                           code='MAC_INVALID_RESPONSE')
                try:
                    return _decode(reply.read_text(encoding='utf-8-sig'))
                except IllustratorError as exc:
                    if exc.code == 'MAC_INVALID_RESPONSE':
                        self.stopped = True
                    raise
        except subprocess.TimeoutExpired as exc:
            self.stopped = True
            raise _timeout() from exc
        except OSError as exc:
            self.stopped = True
            raise IllustratorError(f'Cannot run osascript or access its temporary files: {exc}',
                                   code='MAC_SCRIPT_IO_FAILED') from exc

    def create(self, width, height):
        key = jsx_literal(self.key)
        return self.execute(
            f'$.global[{key}] = app.documents.add(DocumentColorSpace.RGB, '
            f'{jsx_literal(width)}, {jsx_literal(height)}); $.global[{key}].name;')

    def release(self, guard):
        if not self.stopped:
            keys = [self.key] + ([guard] if guard else [])
            self.execute(''.join(f'delete $.global[{jsx_literal(key)}];' for key in keys))


def _export_png(client, path, scale):
    """Isolate Illustrator's Mac filename rewrite and saved-document dirty flag."""
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    with TemporaryDirectory(prefix='sia-png-', dir=path.parent) as folder:
        output = Path(folder) / 'preview.png'
        copy = Path(folder) / 'preview.ai'
        # Reopen a copy for saved AI files. Unsaved animation stages must be
        # exported live, otherwise they would lose the most recent changes.
        script = """(function (output, copy, scale) {
            var doc = app.activeDocument, count = app.documents.length, temp = null;
            if (doc.saved && /\\.ai$/i.test(doc.name)) {
                var file = new File(copy);
                if (!doc.fullName.copy(file.fsName)) throw Error('Cannot copy saved AI');
                doc = app.open(file);
                if (app.documents.length !== count + 1 || doc.fullName.fsName !== file.fsName)
                    throw Error('Cannot identify preview copy');
                temp = doc;
            }
            try {
                var opts = new ExportOptionsPNG24();
                opts.antiAliasing = true; opts.transparency = false;
                opts.artBoardClipping = true;
                opts.horizontalScale = scale; opts.verticalScale = scale;
                doc.exportFile(new File(output), ExportType.PNG24, opts);
            } finally {
                if (temp) temp.close(SaveOptions.DONOTSAVECHANGES);
            }
            return 'OK';
        })"""
        args = [output.as_posix(), copy.as_posix(), scale]
        client.execute_jsx(script + '(' + ','.join(map(jsx_literal, args)) + ');')
        if not output.is_file() or not output.stat().st_size:
            raise IllustratorError(f'PNG export missing for {path}')
        with output.open('rb') as source, path.open('xb') as destination:
            shutil.copyfileobj(source, destination)
