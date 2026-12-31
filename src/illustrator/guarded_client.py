"""A bounded client for render jobs. The child owns the bridge, never the desktop app."""
from __future__ import annotations
import multiprocessing as mp
import logging
import time
from pathlib import Path
import sys

from illustrator.com_client import IllustratorClient, IllustratorError

LOGGER = logging.getLogger(__name__)


def _desktop_identity():
    """The worker must be on the current input desktop, not an isolated desktop."""
    import ctypes
    from ctypes import wintypes

    kernel, user = ctypes.windll.kernel32, ctypes.windll.user32
    kernel.ProcessIdToSessionId.argtypes = [wintypes.DWORD,ctypes.POINTER(wintypes.DWORD)]
    session = wintypes.DWORD()
    if not kernel.ProcessIdToSessionId(kernel.GetCurrentProcessId(),ctypes.byref(session)) or not session.value:
        raise IllustratorError('Illustrator requires a non-service Windows desktop session.',code='DESKTOP_SESSION_UNAVAILABLE')
    user.GetThreadDesktop.argtypes = [wintypes.DWORD]
    user.GetThreadDesktop.restype = wintypes.HANDLE
    user.GetProcessWindowStation.restype = wintypes.HANDLE
    user.OpenInputDesktop.argtypes = [wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    user.OpenInputDesktop.restype = wintypes.HANDLE
    user.CloseDesktop.argtypes = [wintypes.HANDLE]
    user.GetUserObjectInformationW.argtypes = [wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD)]

    def name(handle):
        value = ctypes.create_unicode_buffer(256)
        needed = wintypes.DWORD()
        if not handle or not user.GetUserObjectInformationW(handle,2,value,ctypes.sizeof(value),ctypes.byref(needed)):
            raise IllustratorError('Cannot identify the Windows input or current thread desktop.',code='DESKTOP_SESSION_UNAVAILABLE')
        return value.value

    station = name(user.GetProcessWindowStation())
    if station.casefold()!='winsta0':
        raise IllustratorError(f'Illustrator requires an interactive window station (current={station!r}).',
                               code='DESKTOP_SESSION_UNAVAILABLE')
    current = name(user.GetThreadDesktop(kernel.GetCurrentThreadId()))
    active = user.OpenInputDesktop(0,False,1)  # DESKTOP_READOBJECTS
    try:
        input_name = name(active)
    finally:
        if active:
            user.CloseDesktop(active)  # The current-thread handle is borrowed.
    if current.casefold()!=input_name.casefold():
        raise IllustratorError(f'Illustrator requires the interactive input desktop (session {session.value}; '
                               f'current={current!r}, input={input_name!r}).',code='DESKTOP_SESSION_UNAVAILABLE')
    return {'session':session.value,'window_station':station,'desktop':current}


def _check_window():
    if sys.platform == 'darwin':
        import os
        try:
            signed_in = os.stat('/dev/console').st_uid == os.getuid()
        except OSError as exc:
            raise IllustratorError('Cannot inspect Mac desktop session.', code='DESKTOP_SESSION_UNAVAILABLE') from exc
        if not signed_in:
            raise IllustratorError('Run from the signed-in Mac desktop.', code='DESKTOP_SESSION_UNAVAILABLE')
        return {'session': 'console', 'window_check': 'apple-events'}
    if sys.platform != 'win32':
        raise IllustratorError('Illustrator desktop validation requires interactive Windows.',code='DESKTOP_SESSION_UNAVAILABLE')
    import pywintypes
    import win32gui
    import ctypes

    identity = _desktop_identity()
    hung = ctypes.windll.user32.IsHungAppWindow
    hung.argtypes = [ctypes.c_void_p]
    windows = []
    def collect(hwnd, _):
        try:
            if win32gui.GetClassName(hwnd).lower() == 'illustrator':
                windows.append(hwnd)
        except pywintypes.error as exc:
            if exc.winerror!=1400:  # window closed during enumeration
                raise
        return True

    try:
        win32gui.EnumWindows(collect, None)
    except pywintypes.error as exc:
        if exc.winerror not in (0,126) or getattr(exc,'funcname',None) != 'EnumWindows':
            raise IllustratorError(f'Cannot inspect Illustrator windows: {exc}',code='DESKTOP_WINDOW_CHECK_FAILED') from exc
        # A bounded COM readiness check remains mandatory on the proven input desktop.
        LOGGER.warning('EnumWindows unavailable on the input desktop; relying on bounded COM: %s',exc)
        return {**identity,'window_check':'degraded','windows_error':exc.winerror}
    if any(hung(hwnd) for hwnd in windows):
        raise IllustratorError('Illustrator is unresponsive. No drawing request was submitted.',code='DESKTOP_WINDOW_UNRESPONSIVE')
    return {**identity,'window_check':'enumerated','illustrator_windows':len(windows)}


def _failure(exc):
    result = {'code':getattr(exc,'code','ILLUSTRATOR_OPERATION_FAILED'),'message':str(exc)}
    if getattr(exc,'native_number',None) is not None:
        result['native_number'] = exc.native_number
    return result


def _serve(channel, timeout=60):
    try:
        desktop = _check_window()
        with IllustratorClient(timeout=timeout) as client:
            channel.send((True, {'version':client.get_version(),'desktop':desktop}))
            while True:
                method, args, kwargs = channel.recv()
                if method == 'disconnect':
                    return
                _check_window()
                try:
                    result = getattr(client, method)(*args, **kwargs)
                    if method == 'create_document':
                        result = None  # The document reference stays in this apartment.
                    channel.send((True, result))
                except Exception as exc:
                    if getattr(exc, 'code', None) in ('ILLUSTRATOR_COMMAND_TIMEOUT', 'MAC_INVALID_RESPONSE'):
                        channel.send((None, _failure(exc)))
                        return
                    channel.send((False, _failure(exc)))
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        try:
            channel.send((None, _failure(exc)))
        except (EOFError, OSError):
            pass
    finally:
        channel.close()


class GuardedIllustratorClient:
    """No command is retried. A timed-out operation may still be running in Illustrator."""
    def __init__(self, timeout=60, worker=_serve):
        self.timeout = timeout
        self.worker = worker
        self.process = self.channel = None
        self.version = None
        self.desktop_probe = None

    @property
    def available(self):
        return self.channel is not None

    def __enter__(self):
        ctx = mp.get_context('spawn')
        self.channel, child = ctx.Pipe()
        args = (child, self.timeout) if self.worker is _serve else (child,)
        self.process = ctx.Process(target=self.worker, args=args, daemon=True)
        self.process.start()
        child.close()
        try:
            ready = self._receive('connect')
            if isinstance(ready,dict):
                self.version, self.desktop_probe = ready['version'], ready['desktop']
            else:
                self.version = ready
        except BaseException:
            self._stop()
            raise
        return self

    def _stop(self):
        if self.channel is not None:
            self.channel.close()
            self.channel = None
        if self.process is not None:
            if self.process.is_alive():
                self.process.terminate()
            self.process.join(2)
            self.process = None

    def _receive(self, operation):
        try:
            if not self.channel.poll(self.timeout):
                self._stop()
                raise IllustratorError(f'Illustrator timed out during {operation} after {self.timeout}s. '
                                       'This client is stopped. Illustrator may still be processing the last request.',
                                       code='COM_CONNECTION_TIMEOUT' if operation=='connect' else 'ILLUSTRATOR_COMMAND_TIMEOUT')
            ok, value = self.channel.recv()
        except (EOFError, OSError) as exc:
            self._stop()
            raise IllustratorError(f'Illustrator worker disconnected during {operation}',code='ILLUSTRATOR_WORKER_DISCONNECTED') from exc
        if ok is None:
            self._stop()
        if not ok:
            if isinstance(value,dict):
                raise IllustratorError(value['message'],code=value['code'],native_number=value.get('native_number'))
            raise IllustratorError(value)
        return value

    def _call(self, operation, *args, **kwargs):
        if self.channel is None:
            raise IllustratorError('Illustrator client is stopped')
        try:
            self.channel.send((operation,args,kwargs))
        except (OSError, EOFError) as exc:
            self._stop()
            raise IllustratorError(f'Illustrator worker disconnected during {operation}') from exc
        started = time.perf_counter()
        try:
            return self._receive(operation)
        except Exception:
            LOGGER.exception('Illustrator worker failed during %s', operation)
            raise
        finally:
            LOGGER.info('Illustrator worker %s round trip %.4fs', operation, time.perf_counter()-started)

    def create_document(self,*args):
        self._call('create_document',*args)

    def lock_active_document(self):
        self._call('lock_active_document')

    def release_active_document(self):
        self._call('release_active_document')

    def execute_jsx(self,script,*,owned_document=True):
        return self._call('execute_jsx',script,owned_document=owned_document)

    def save_document(self,path):
        return self._call('save_document',Path(path))

    def get_version(self):
        return self.version

    def __exit__(self,*exc):
        if self.channel is not None:
            try:
                self.channel.send(('disconnect',(),{}))
                self.process.join(2)
            except (OSError, EOFError):
                pass
        self._stop()
