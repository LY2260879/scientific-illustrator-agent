"""Synchronous Illustrator bridge compatible with Python 3.9 and legacy JSX.

Use one client on one thread. Disconnect releases session references; it never quits
Illustrator. Mutations target the document created by this client, not selection.
"""

from __future__ import annotations

import json
import logging
import math
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

LOGGER = logging.getLogger(__name__)


class IllustratorError(RuntimeError):
    """Actionable failure in the local Illustrator bridge."""

    def __init__(self, message, *, code='ILLUSTRATOR_OPERATION_FAILED', native_number=None):
        super().__init__(message)
        self.code = code
        self.native_number = native_number


def jsx_literal(value: Any) -> str:
    """Encode data as ES3-compatible literals, including Unicode and paths."""
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def save_ai(execute, destination):
    """Save the active document selected by a caller's owned execution guard."""
    destination = Path(destination).expanduser().resolve()
    if destination.suffix.lower() != '.ai':
        raise ValueError("Save destination must have an .ai extension")
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = execute(
        "(function () { var target = new File(" + jsx_literal(destination.as_posix()) + ");"
        "if (target.exists) return 'EXISTS';"
        "var options = new IllustratorSaveOptions(); options.pdfCompatible = true;"
        "var previous = app.userInteractionLevel;"
        "try { app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;"
        "app.activeDocument.saveAs(target, options); return 'OK'; }"
        "catch (error) { return 'ERROR|' + error.number + '|' + error.message; }"
        "finally { app.userInteractionLevel = previous; } }());"
    )
    if result == 'EXISTS':
        raise FileExistsError(f"Refusing to overwrite: {destination}")
    if result != 'OK':
        failure = result.split('|',2)
        numbered = len(failure)==3 and failure[0]=='ERROR'
        detail = f"Illustrator error {failure[1]}: {failure[2]}" if numbered else result
        number = int(failure[1]) if numbered and failure[1].lstrip('-').isdigit() else None
        raise IllustratorError(f"AI save failed for {destination}: {detail}",
                               code='ILLUSTRATOR_SAVE_FAILED',native_number=number)
    if not destination.is_file() or destination.stat().st_size==0:
        raise IllustratorError(f"saveAs returned but output is absent/empty: {destination}",code='ILLUSTRATOR_SAVE_FAILED')
    return destination


def describe_com_error(exc: Exception) -> str:
    """Explain common HRESULTs without guessing that Illustrator is absent."""
    code = getattr(exc, "hresult", 0) & 0xFFFFFFFF
    hints = {
        0x80040154: "COM class not registered: Illustrator may be missing or its COM registration is damaged. Check installation/repair.",
        0x800401F3: "Invalid COM ProgID: Illustrator.Application is not registered. Check Illustrator installation/repair.",
        0x80080005: "Illustrator startup failed. Launch Illustrator manually and resolve startup/sign-in dialogs.",
        0x80010001: "Illustrator rejected the call. Close modal dialogs and wait until Illustrator is idle.",
        0x8001010A: "Illustrator is busy. Close dialogs and retry when idle.",
        0x800706BA: "Illustrator COM server is unavailable. Check whether Illustrator exited or crashed.",
        0x80010105: "Illustrator reported a server-side exception. Inspect JSX diagnostics and application state before retrying.",
        0x80020003: "Requested COM member is unavailable. Check Illustrator version and scripting support.",
    }
    return f"{hints.get(code, 'Check Illustrator startup, modal dialogs, COM registration and scripting support.')} HRESULT=0x{code:08X}; {exc}"


class IllustratorClient:
    """Dispatch Illustrator.Application and execute scripts on an owned document."""

    def __init__(self, *, timeout=60) -> None:
        self._timeout = timeout
        self._mac = None
        self._app: Any = None
        self._document: Any = None
        self._pythoncom: Any = None
        self._thread_id: Optional[int] = None
        self._active_guard = None

    def _check_thread(self) -> None:
        if self._thread_id is not None and self._thread_id != threading.get_ident():
            raise IllustratorError("Use IllustratorClient only on the thread that connected it.")

    def connect(self) -> IllustratorClient:
        """Connect or launch Illustrator without opening or modifying documents."""
        self._check_thread()
        if self._app is not None:
            return self
        if sys.platform == "darwin":
            from .macos import AppleScriptSession
            session = AppleScriptSession(self._timeout)
            version = session.execute("app.version;")
            self._app = self._mac = session
            self._thread_id = threading.get_ident()
            LOGGER.info("Connected to Illustrator %s via AppleScript", version)
            return self
        if sys.platform != "win32":
            raise IllustratorError("Illustrator COM requires Windows and a local desktop session.",code='DESKTOP_SESSION_UNAVAILABLE')
        try:
            import pythoncom
            import win32com.client
        except ImportError as exc:
            raise IllustratorError("pywin32 is missing: run python -m pip install -r requirements.txt",code='COM_CONNECTION_FAILED') from exc
        try:
            pythoncom.CoInitialize()
            self._pythoncom = pythoncom
            self._thread_id = threading.get_ident()
            self._app = win32com.client.Dispatch("Illustrator.Application")
            LOGGER.info("Connected to Illustrator %s", self.get_version())
        except Exception as exc:
            self.disconnect()
            raise IllustratorError(f"Cannot connect to Illustrator: {describe_com_error(exc)}",code='COM_CONNECTION_FAILED') from exc
        return self

    def disconnect(self) -> None:
        """Release this client's references; leave Illustrator and documents open."""
        self._check_thread()
        if self._mac is not None and self._document is not None:
            try:
                self._mac.release(self._active_guard)
            except IllustratorError as exc:
                LOGGER.warning("Could not release Illustrator session references: %s", exc)
        self._mac = self._active_guard = None
        self._document = None
        self._app = None
        if self._pythoncom is not None:
            self._pythoncom.CoUninitialize()
        self._pythoncom = None
        self._thread_id = None

    def _require_app(self) -> Any:
        self._check_thread()
        if self._app is None:
            raise IllustratorError("Not connected. Call connect() first.")
        return self._app

    def get_version(self) -> str:
        """Read the actual installed application version."""
        try:
            app = self._require_app()
            if self._mac is not None:
                return self._mac.execute("app.version;")
            return str(app.Version)
        except IllustratorError:
            raise
        except Exception as exc:
            raise IllustratorError(f"Cannot read Illustrator version: {describe_com_error(exc)}") from exc

    def execute_jsx(self, script: str, *, owned_document: bool = True) -> str:
        """Execute trusted internal JSX, with errors and timings in the log.

        This is a developer escape hatch, not an agent-facing arbitrary-JS tool.
        Scripts are not retried: a failed desktop call may already have made changes.
        """
        app = self._require_app()
        if not script.strip():
            raise ValueError("JSX cannot be empty")
        if self._mac is not None:
            if owned_document and self._document is None:
                raise IllustratorError("Create a new owned document before drawing or saving.")
            return self._mac.execute(script, owned_document)
        started = time.perf_counter()
        LOGGER.debug("Generated JSX:\n%s", script)
        try:
            if owned_document:
                if self._document is None:
                    raise IllustratorError("Create a new owned document before drawing or saving.")
                if self._active_guard is None:
                    self._document.Activate()
                else:
                    script = ("if(!app.documents.length||app.activeDocument!==$.global["+
                              jsx_literal(self._active_guard)+"])throw Error('SCI_DOCUMENT_CHANGED');\n"+script)
            result = str(app.DoJavaScript(script))
            LOGGER.info("DoJavaScript succeeded in %.3fs; result=%s", time.perf_counter() - started, result)
            return result
        except IllustratorError:
            raise
        except Exception as exc:
            LOGGER.exception("DoJavaScript failed after %.3fs", time.perf_counter() - started)
            raise IllustratorError(
                "DoJavaScript unavailable or execution failed. Check scripting support, JSX syntax/API and modal dialogs. "
                + describe_com_error(exc),
                code=('ILLUSTRATOR_DOCUMENT_CHANGED' if 'SCI_DOCUMENT_CHANGED' in str(exc) else
                      'ILLUSTRATOR_PARM' if '1346458189' in str(exc) or "('PARM')" in str(exc)
                      else 'ILLUSTRATOR_JSX_FAILED')
            ) from exc

    def lock_active_document(self) -> None:
        """For interactive sessions that must stop when the user switches documents."""
        if self._active_guard is not None:
            raise IllustratorError('An active-document guard already exists')
        key = 'SCI_ACTIVE_'+uuid4().hex
        self.execute_jsx('$.global['+jsx_literal(key)+']=app.activeDocument; "active guard";')
        self._active_guard = key

    def release_active_document(self) -> None:
        if self._active_guard is not None:
            key, self._active_guard = self._active_guard, None
            self.execute_jsx('delete $.global['+jsx_literal(key)+']; "guard released";',owned_document=False)

    def create_document(self, width: float = 520, height: float = 300) -> Any:
        """Create a fresh RGB document in points and retain its identity (the Mac return value is its name)."""
        if not all(math.isfinite(v) and 1 <= v <= 16383 for v in (width, height)):
            raise ValueError("Document dimensions must be finite and between 1 and 16383 pt")
        if self._mac is not None:
            self._check_thread()
            if self._active_guard is not None:
                raise IllustratorError("Release the active document lock before creating another document.")
            self._document = self._mac.create(width, height)
            return self._document
        self.execute_jsx(
            f"app.documents.add(DocumentColorSpace.RGB, {jsx_literal(width)}, {jsx_literal(height)}); app.activeDocument.name;",
            owned_document=False,
        )
        try:
            self._document = self._require_app().ActiveDocument
            return self._document
        except Exception as exc:
            raise IllustratorError(f"Document created but reference retrieval failed: {describe_com_error(exc)}") from exc

    def get_active_document(self) -> Any:
        """Return a reference (name on Mac) or None; does not adopt ownership."""
        app = self._require_app()
        if self._mac is not None:
            return self._mac.execute("app.documents.length ? app.activeDocument.name : '';") or None
        try:
            return app.ActiveDocument if app.Documents.Count else None
        except Exception as exc:
            raise IllustratorError(f"Cannot inspect active document: {describe_com_error(exc)}") from exc

    def save_document(self, path: Path) -> Path:
        """Save owned artwork to a new .ai path; refuse existing destinations."""
        return save_ai(self.execute_jsx,path)

    def health_check(self) -> dict[str, Any]:
        """Check version and read-only scripting connectivity."""
        return {"version": self.get_version(), "jsx_version": self.execute_jsx("app.version;", owned_document=False)}

    def __enter__(self) -> IllustratorClient:
        return self.connect()

    def __exit__(self, *args: Any) -> None:
        self.disconnect()
