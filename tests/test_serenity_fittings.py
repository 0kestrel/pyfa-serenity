"""Offline wx regression tests: real hidden frames, no app initialization or player data."""

import importlib.util
import json
from pathlib import Path
from statistics import quantiles
import sys
import threading
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import requests
import wx


ROOT = Path(__file__).resolve().parents[1]
FITS = [dict(fitting_id=i, name='Test {}'.format(i), ship_type_id=42, items=[]) for i in (1, 2, 3)]
PAYLOAD = '{"name":"snapshot","items":[{"flag":"HiSlot0"}]}'


def load_dialogs():
    # Import only the actual GUI under test and its real auxiliary window/event classes.
    # Do not import the application package initializers, config, databases or ESI client.
    gui = ModuleType('gui')
    gui.__path__ = [str(ROOT / 'gui')]
    gui.mainFrame = ModuleType('gui.mainFrame')

    class Display(wx.ListCtrl):
        def __init__(self, parent, style):
            super().__init__(parent, style=wx.LC_REPORT | style)

        def update(self, data):
            self.items = data

    modules = {
        'gui': gui, 'gui.mainFrame': gui.mainFrame,
        'gui.utils.dark': SimpleNamespace(bindBackgroundToTheme=Mock()),
        'gui.display': SimpleNamespace(Display=Display),
        'gui.characterEditor': SimpleNamespace(APIView=Mock()),
        'config': SimpleNamespace(language='zh_CN'),
        'eos.db': SimpleNamespace(getItem=lambda i: SimpleNamespace(name='Ship')),
        'eos.saveddata.cargo': SimpleNamespace(Cargo=Mock()),
        'service.character': SimpleNamespace(Character=Mock()),
        'service.esi': SimpleNamespace(Esi=Mock()),
        'service.esiAccess': SimpleNamespace(APIException=type('APIException', (Exception,), {})),
        'service.fit': SimpleNamespace(Fit=Mock()),
        'service.port': SimpleNamespace(Port=Mock()),
        'service.port.esi': SimpleNamespace(ESIExportException=ValueError),
        'service.settings': SimpleNamespace(EsiSettings=Mock()),
    }
    with patch.dict(sys.modules, modules):
        spec = importlib.util.spec_from_file_location('offline_fittings', ROOT / 'gui' / 'esiFittings.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class FittingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = wx.GetApp() or wx.App(False)
        cls.ui = load_dialogs()

    def setUp(self):
        self.parent = wx.Frame(None)
        self.parent.getActiveFit = Mock(return_value=45)
        self.parent._openAfterImport = Mock()
        self.ui.Port.getInstance.return_value = Mock()
        self.port = self.ui.Port.getInstance()
        self.port.exportESI.return_value = PAYLOAD
        self.settings = dict(server='Serenity', exportCharges=True, exportImplants=False, exportBoosters=True)
        self.ui.EsiSettings.getInstance.return_value = self.settings
        self.esi = Mock()
        self.ui.Esi.getInstance.return_value = self.esi
        self.esi.getSsoCharacters.return_value = [SimpleNamespace(ID=i, characterDisplay=str(i)) for i in (44, 55)]
        self.calls = []

        def submit(action, char, payload, success, failure):
            self.assertTrue(wx.IsMainThread())
            request = SimpleNamespace(action=action, char=char, payload=payload, success=success,
                                      failure=failure, cancel=Mock())
            self.calls.append(request)
            return request

        self.esi.submitFitting.side_effect = submit
        self.browser = self.ui.EveFittings(self.parent)
        self.export = self.ui.ExportToEve(self.parent)
        dialog = patch.object(wx, 'MessageDialog')
        self.confirm = dialog.start().return_value.__enter__.return_value.ShowModal
        self.confirm.return_value = wx.ID_YES
        self.addCleanup(dialog.stop)

    def tearDown(self):
        self.parent.Destroy()
        wx.Yield()

    def populate(self):
        self.browser.fetchFittings(None)
        self.calls[-1].success(FITS.copy())

    def test_import_and_single_delete(self):
        self.populate()
        tree = self.browser.fitTree.fittingsTreeCtrl
        ship, _ = tree.GetFirstChild(tree.GetRootItem())
        fit, _ = tree.GetFirstChild(ship)
        tree.SelectItem(fit)
        self.assertTrue(self.browser.importBtn.IsEnabled())
        self.port.importFitFromBuffer.return_value = ('esi', ['imported'])
        self.browser.importFitting(None)
        self.assertEqual(json.loads(self.port.importFitFromBuffer.call_args.args[0]), FITS[0])
        self.parent._openAfterImport.assert_called_once_with(['imported'])
        tree.SelectItem(ship)
        self.assertFalse(self.browser.deleteBtn.IsEnabled())
        tree.SelectItem(fit)
        self.confirm.return_value = wx.ID_NO
        self.browser.deleteFitting(None)
        self.assertEqual(len(self.calls), 1)
        self.confirm.return_value = wx.ID_YES
        self.browser.deleteFitting(None)
        self.assertEqual(self.calls[-1].payload, 1)
        self.assertFalse(self.browser.deleteBtn.IsEnabled())
        self.calls[-1].success(None)
        self.assertEqual(self.browser.fittings, FITS[1:])
        self.assertIsNone(self.browser.fitView.fitSelection)

    def test_batch_serial_cancel_error_and_retry(self):
        self.populate()
        self.browser.deleteAllFittings(None)
        self.browser.deleteAllFittings(None)
        self.assertEqual([req.payload for req in self.calls], [None, 1])
        self.assertTrue(self.browser.stopBtn.IsEnabled())
        self.browser._stopDeleting(None)
        self.calls[-1].success(None)
        self.assertEqual(len(self.calls), 2)
        self.assertIn('成功 1，失败 0，未执行 2', self.browser.statusbar.GetStatusText())
        self.browser.deleteAllFittings(None)
        self.calls[-1].success(None)
        self.calls[-1].failure(requests.exceptions.ReadTimeout())
        self.assertIn('成功 1，失败 1，未执行 0', self.browser.statusbar.GetStatusText())
        self.assertIn('结果未确认', self.browser.statusbar.GetStatusText())
        self.assertEqual([req.payload for req in self.calls], [None, 1, 2, 3])
        self.assertEqual(self.browser.fittings, FITS[2:])
        self.assertTrue(self.browser.fetchBtn.IsEnabled())
        self.browser.fetchFittings(None)
        self.calls[-1].success([])
        self.assertFalse(self.browser.deleteAllBtn.IsEnabled())

    def test_stale_character_server_close_and_modal(self):
        self.browser.fetchFittings(None)
        first = self.calls[-1]
        self.browser.charChoice.SetSelection(1)
        self.browser.charChoice.ProcessEvent(wx.CommandEvent(wx.EVT_CHOICE.typeId))
        first.cancel.assert_called_once()
        self.browser.fetchFittings(None)
        self.assertEqual(self.calls[-1].char, 55)
        first.success(FITS)
        self.assertFalse(self.browser.fittings)
        self.settings['server'] = 'Tranquility'
        self.calls[-1].success(FITS)
        self.assertFalse(self.browser.fittings)
        self.populate()
        self.confirm.side_effect = lambda: self.browser.updateCharList() or wx.ID_YES
        self.browser.deleteAllFittings(None)
        self.assertEqual(len(self.calls), 3)
        self.confirm.side_effect = None
        self.populate()
        self.browser.deleteAllFittings(None)
        self.browser.Close()
        wx.Yield()
        self.calls[-1].cancel.assert_called_once()
        self.calls[-1].success(None)
        self.assertEqual(len(self.calls), 5)

    def test_export_snapshot_timeout_and_duplicate(self):
        self.export.exportFitting(None)
        self.export.exportFitting(None)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0].payload, PAYLOAD)
        self.assertEqual(self.port.exportESI.call_args.args[1:], (True, False, True))
        self.assertFalse(self.export.exportBtn.IsEnabled())
        self.calls[0].failure(requests.exceptions.Timeout())
        self.assertIn('结果未确认', self.export.statusbar.GetStatusText(1))
        self.assertTrue(self.export.exportBtn.IsEnabled())
        self.export.exportFitting(None)
        self.esi.getSsoCharacters.return_value = []
        self.parent.ProcessEvent(self.ui.GE.SsoLogout(charID=44))
        self.calls[-1].cancel.assert_called_once()
        self.calls[-1].failure(ValueError())
        self.assertEqual(self.export.statusbar.GetStatusText(1), '')
        self.assertFalse(self.export.exportBtn.IsEnabled())

    def test_fetch_rejection_and_retry(self):
        submit = self.esi.submitFitting.side_effect
        self.esi.submitFitting.side_effect = RuntimeError('queue full')
        self.browser.fetchFittings(None)
        self.assertTrue(self.browser.fetchBtn.IsEnabled())
        self.esi.submitFitting.side_effect = submit
        self.populate()
        self.browser.fetchFittings(None)
        self.calls[-1].success([{'fitting_id': 999}])
        self.assertEqual(self.browser.fittings, FITS)

    def test_five_second_offline_heartbeat(self):
        # Three concurrent, simulated slow I/O operations; wx receives completions via CallAfter.
        self.populate()
        delete = self.browser
        fetch = self.ui.EveFittings(self.parent)
        posted = Mock(reason='Created')
        ticks = []
        timer = wx.Timer(self.parent)
        self.parent.Bind(wx.EVT_TIMER, lambda event: ticks.append(time.perf_counter()), timer)

        def complete():
            time.sleep(5)
            wx.CallAfter(self.calls[1].success, FITS)
            wx.CallAfter(self.calls[2].success, posted)
            wx.CallAfter(self.calls[3].success, None)
            wx.CallAfter(self.app.ExitMainLoop)

        ticks.append(time.perf_counter())
        timer.Start(50)
        fetch.fetchFittings(None)
        self.export.exportFitting(None)
        delete.deleteAllFittings(None)
        delete._stopDeleting(None)
        self.assertEqual([req.action for req in self.calls[1:]], ['get', 'post', 'delete'])
        worker = threading.Thread(target=complete, daemon=True)
        worker.start()
        watchdog = wx.CallLater(9000, self.app.ExitMainLoop)
        try:
            self.app.MainLoop()
            ticks.append(time.perf_counter())
        finally:
            timer.Stop()
            watchdog.Stop()
            worker.join(1)
        self.assertEqual(fetch.fittings, FITS)
        self.assertEqual(delete.fittings, FITS[1:])
        self.assertEqual(self.export.statusbar.GetStatusText(1), 'Created')
        gaps = [(b - a) * 1000 for a, b in zip(ticks, ticks[1:])]
        self.assertGreaterEqual(len(gaps), 35)
        p95 = quantiles(gaps, n=100, method='inclusive')[94]
        print('Offline fittings, 5s delay, 50ms wx.Timer: n={}, p95={:.1f}ms, max={:.1f}ms'.format(
            len(gaps), p95, max(gaps)))
        self.assertLessEqual(p95, 150)
        self.assertLessEqual(max(gaps), 500)


if __name__ == '__main__':
    unittest.main()
