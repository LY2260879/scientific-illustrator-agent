import sys
from pathlib import Path
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from illustrator.com_client import IllustratorError
from illustrator.guarded_client import GuardedIllustratorClient
from illustrator import guarded_client as guard


def stalled(pipe):
    pipe.send((True,'test'))
    pipe.recv()
    time.sleep(10)


def disconnected(pipe):
    pipe.send((True,'test'))
    pipe.recv()
    pipe.close()


def hung_window(pipe):
    pipe.send((True,'test'))
    pipe.recv()
    pipe.send((None,'Illustrator is unresponsive. No drawing request was submitted.'))
    pipe.close()


class GuardTests(unittest.TestCase):
    def test_timeout_revokes_worker_and_rejects_follow_up(self):
        with GuardedIllustratorClient(timeout=5,worker=stalled) as client:
            client.timeout=.1
            with self.assertRaisesRegex(IllustratorError,'timed out during execute_jsx'):
                client.execute_jsx('sample')
            self.assertFalse(client.available)
            with self.assertRaisesRegex(IllustratorError,'stopped'):
                client.execute_jsx('next')

    def test_worker_disconnect_and_hung_window_stop_submission(self):
        for worker,reason in [(disconnected,'disconnected'),(hung_window,'unresponsive')]:
            with self.subTest(reason=reason),GuardedIllustratorClient(timeout=5,worker=worker) as client:
                with self.assertRaisesRegex(IllustratorError,reason):
                    client.create_document(100,100)
                self.assertFalse(client.available)

    def test_enum_callback_and_interactive_degradation(self):
        class WinError(Exception):
            def __init__(self,code,funcname):
                super().__init__(code,funcname)
                self.winerror,self.funcname=code,funcname

        hung=MagicMock(return_value=False)
        gui=MagicMock()
        gui.GetClassName.side_effect=lambda h: ('other','Illustrator')[h]
        def enumerate_windows(callback,data):
            self.assertIs(callback(0,data),True)
            self.assertIs(callback(1,data),True)
        mods={'pywintypes':SimpleNamespace(error=WinError),'win32gui':gui,
              'ctypes':SimpleNamespace(windll=SimpleNamespace(user32=SimpleNamespace(IsHungAppWindow=hung)),c_void_p=object)}
        with patch.dict(sys.modules,mods),patch.object(sys,'platform','win32'),patch.object(
                guard,'_desktop_identity',return_value={'session':1,'desktop':'Default'}):
            gui.EnumWindows.side_effect=enumerate_windows
            self.assertEqual(guard._check_window()['illustrator_windows'],1)
            hung.assert_called_once_with(1)
            hung.return_value=True
            with self.assertRaises(IllustratorError) as alarm:
                guard._check_window()
            self.assertEqual(alarm.exception.code,'DESKTOP_WINDOW_UNRESPONSIVE')
            for number in (0,126):
                gui.EnumWindows.side_effect=WinError(number,'EnumWindows')
                self.assertEqual(guard._check_window()['window_check'],'degraded')
            gui.EnumWindows.side_effect=WinError(5,'EnumWindows')
            with self.assertRaises(IllustratorError) as failure:
                guard._check_window()
            self.assertEqual(failure.exception.code,'DESKTOP_WINDOW_CHECK_FAILED')

    def test_unavailable_desktop_never_calls_com(self):
        pipe=MagicMock()
        problem=IllustratorError('input desktop mismatch',code='DESKTOP_SESSION_UNAVAILABLE')
        with patch.object(guard,'_check_window',side_effect=problem),patch.object(guard,'IllustratorClient') as client:
            guard._serve(pipe)
        client.assert_not_called()
        pipe.send.assert_called_once_with((None,{'code':'DESKTOP_SESSION_UNAVAILABLE','message':'input desktop mismatch'}))

    def test_com_connection_and_jsx_errors_remain_distinct(self):
        pipe=MagicMock()
        desktop={'session':1,'desktop':'Default','window_check':'degraded'}
        with patch.object(guard,'_check_window',return_value=desktop),patch.object(guard,'IllustratorClient') as client:
            client.return_value.__enter__.side_effect=IllustratorError('Dispatch failed',code='COM_CONNECTION_FAILED')
            guard._serve(pipe)
            pipe.send.assert_called_once_with((None,{'code':'COM_CONNECTION_FAILED','message':'Dispatch failed'}))
            pipe.reset_mock()
            client.return_value.__enter__.side_effect=None
            live=client.return_value.__enter__.return_value
            live.get_version.return_value='26.3.1'
            live.execute_jsx.side_effect=IllustratorError('Native font PARM',code='ILLUSTRATOR_PARM')
            pipe.recv.side_effect=[('execute_jsx',('sample',),{}),('disconnect',(),{})]
            guard._serve(pipe)
        self.assertEqual([call.args[0] for call in pipe.send.call_args_list],
                         [(True,{'version':'26.3.1','desktop':desktop}),
                          (False,{'code':'ILLUSTRATOR_PARM','message':'Native font PARM'})])
