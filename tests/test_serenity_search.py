"""Offline wx checks. Run directly, or pass --baseline <old source tree> for the same benchmark."""
import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid
from time import perf_counter
from types import SimpleNamespace as Event
from unittest.mock import patch


def test_search():
    run_isolated()


def run_isolated(*args):
    # The app uses process-wide DB, settings, image cache and wx singletons.
    # Inherit the parent directory's permissions for the child interpreter on Windows.
    root = Path(tempfile.gettempdir()).resolve()
    work = root / ('pyfa-search-' + uuid.uuid4().hex)
    work.mkdir()
    try:
        env = dict(os.environ)
        for key in ('HOME', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP', 'MPLCONFIGDIR'):
            env[key] = str(work)
        subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--child', work, *args],
                       env=env, check=True, timeout=90)
    finally:
        if work.resolve() == work and work.parent == root:
            shutil.rmtree(work)


def exercise(work, baseline=None):
    src = Path(baseline).resolve() if baseline else Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(src))
    os.chdir(work)
    import socket

    def offline(*args):
        raise AssertionError('Network disabled')

    socket.socket.connect = socket.getaddrinfo = offline
    import wx
    import config
    config.configforced.gameDB = str(shutil.copyfile(src / 'eve.db', work / 'eve.db'))
    config.defPaths(str(work / 'settings'))
    assert Path(config.savePath) == work / 'settings'
    import eos.db
    import eos.events
    eos.db.saveddata_meta.create_all(eos.db.saveddata_engine)
    app = wx.App(False)
    frame = wx.Frame(None, size=(900, 650))
    app.SetTopWindow(frame)
    from gui.mainFrame import MainFrame
    from gui.shipBrowser import ShipBrowser, ShipItem, FitItem
    from gui.marketBrowser import MarketBrowser
    from service.fit import Fit
    from service.market import Market
    MainFrame.getInstance = staticmethod(lambda: frame)
    frame.getActiveFit = lambda: None
    browser = ShipBrowser(frame)
    browser.SetSize((420, 570))
    pane = browser.lpane
    rows = pane.GetWidgetList()
    market = Market.getInstance()
    fits = Fit.getInstance()
    fits.serviceFittingOptions['marketSearchDelay'] = 25
    errors = []
    def report(typ, exc, tb):
        errors.append(exc.with_traceback(tb))
        sys.__excepthook__(typ, exc, tb)

    sys.excepthook = report

    loop = wx.GUIEventLoop()
    activator = wx.EventLoopActivator(loop)

    def wait(until):
        deadline = perf_counter() + 10
        while True:
            app.ProcessPendingEvents()
            if errors:
                raise errors[0]
            if until():
                return
            assert perf_counter() < deadline, (len(rows), pane.itemsHeight, pane.ClientSize, finished())
            if not loop.Pending():
                loop.ProcessIdle()
            loop.DispatchTimeout(5)

    def finished():
        return getattr(pane, '_pendingRows', None) is None

    ship = market.getItem(587)  # Rifter
    now = datetime.datetime.now()
    sample = [(i, 'Test %04d' % i, now, ship, '') for i in range(320)]
    browser.importStage(Event(fits=sample[:1]))  # warm bitmap cache
    browser.importStage(Event(fits=[]))
    wait(finished)

    # Hidden window: measure first dispatch returning with a viewport of positioned
    # controls and longest gap between wx event-loop probes, not physical paint time.
    ticks = []
    heartbeat = wx.Timer(frame)
    frame.Bind(wx.EVT_TIMER, lambda evt: ticks.append(perf_counter()), heartbeat)
    heartbeat.Start(5)
    ticks.append(perf_counter())
    browser.importStage(Event(fits=sample))
    immediate = len(rows)
    wait(lambda: len(rows) * pane.itemsHeight >= pane.ClientSize.height)
    first = perf_counter()
    wait(finished)
    ticks.append(perf_counter())
    heartbeat.Stop()
    assert [row.fitID for row in rows] == list(range(len(sample)))
    assert len({row.Position.y for row in rows}) == len(rows)
    print('baseline' if baseline else 'current', 'rows', len(rows), 'immediate', immediate,
          'first_view_ms', round((first - ticks[0]) * 1000, 1),
          'max_gap_ms', round(max(b-a for a, b in zip(ticks, ticks[1:])) * 1000, 1),
          'complete_ms', round((ticks[-1] - ticks[0]) * 1000, 1), flush=True)
    if not baseline:
        assert 0 < immediate < len(rows) and len(ticks) > 2
        nav = browser.navpanel
        nav.ToggleSearchBox()
        box = nav.BrowserSearchBox
        browser.searchStage(Event(text=ship.name, back=False))
        assert any(isinstance(r, ShipItem) and r.shipID == ship.ID for r in rows)
        assert fits.newFit(ship.ID, 'QA fitting')
        browser.searchStage(Event(text='QA fitting', back=False))
        assert len(rows) == 1 and rows[0].fitName == 'QA fitting'
        browser.searchStage(Event(text=ship.name, back=False))
        browser.stage3(Event(shipID=ship.ID, back=True))
        assert len(rows) == 1 and isinstance(rows[0], FitItem)
        assert rows[0].tcFitName is None
        rows[0].renameBtnCB()
        assert rows[0].tcFitName.IsShown() and rows[0].tcFitName.GetValue() == 'QA fitting'
        rows[0].RestoreEditButton()
        nav.OnHistoryBack()
        wait(lambda: browser.GetActiveStage() == 4 and finished())
        assert box.GetValue() == ship.name
        with patch.object(market, 'searchShips', wraps=market.searchShips) as query:
            box.SetValue('Rif')
            box.SetValue('Rift')
            box.SetValue('Rifter')
            wait(lambda: nav.lastSearch == 'Rifter' and finished())
            assert query.call_count == 1 and any(r.shipID == ship.ID for r in rows)
            box.SetValue(ship.name[0])
            wait(lambda: nav.lastSearch == ship.name[0] and finished())
            assert any(r.shipID == ship.ID for r in rows)
            box.SetValue('ab*?')
            assert not nav.searchTimer.IsRunning() and not rows

        staged = [(i, name, False, now, '', ship.graphicID) for i, name, *_ in reversed(sample)]
        frame.getActiveFit = lambda: 275
        browser.fitIDMustEditName = 275
        with patch.object(fits, 'getFitsWithShip', return_value=staged):
            browser.stage3(Event(shipID=ship.ID))
            wait(finished)
            assert [r.fitID for r in rows] == list(range(len(staged)))
            assert 0 <= rows[275].Position.y < pane.ClientSize.height
            assert rows[275].tcFitName.IsShown() and browser.fitIDMustEditName == -1
        frame.getActiveFit = lambda: None
        matches = [(i, name, ship.ID, ship.name, False, now, '') for i, name, *_ in sample]
        with patch.object(fits, 'searchFits', return_value=matches):
            browser.searchStage(Event(text='test', back=False))
            assert not finished()
            box.SetValue('New')
            box.SetValue('')
            assert finished() and not rows and not nav.searchTimer.IsRunning()
            browser.searchStage(Event(text='test', back=False))
            browser.importStage(Event(fits=sample[-1:]))
            wait(finished)
            assert [r.fitID for r in rows] == [319]

        deferred = []
        with patch.object(market, 'getShipListDelayed', side_effect=lambda cat, cb: deferred.append(cb)):
            browser.stage2(Event(categoryID=25))
            browser.stage2(Event(categoryID=25))
        data = [Event(ID=i, name='%03d' % i, race='amarr', graphicID=ship.graphicID, trait='')
                for i in reversed(range(80))]
        deferred[0]((25, data))
        assert not rows
        deferred[1]((25, data))
        wait(finished)
        assert [r.shipID for r in rows] == list(range(80))

        market_ui = MarketBrowser(frame)
        view = market_ui.itemView
        field = market_ui.search
        callbacks = []
        with patch.object(market, 'searchItems', side_effect=lambda text, cb, mode: callbacks.append(cb)):
            field.SetValue('Shield')
            view.scheduleSearch()
            field.SetValue('Armor')
            field.SetValue('Shield')
            callbacks[0]([2048])  # A -> B -> A, inside the debounce window
            assert not view.unfilteredStore
            wait(lambda: len(callbacks) == 2)
            callbacks[1]([2048])
            callbacks[0]([])
            assert [item.ID for item in view.unfilteredStore] == [2048]
            field.SetValue('')
            callbacks[1]([2048])
            assert not view.unfilteredStore and not view.active and market_ui.mode == 'normal'
            field.SetValue('Armor')
            view.scheduleSearch()
            view.selectionMade('tree')
            callbacks[-1]([2048])
            assert not view.unfilteredStore
        for term in ('Shield', '护盾'):
            field.SetValue(term)
            wait(lambda: bool(view.unfilteredStore))
            field.SetValue('')
        with patch.object(market, 'searchItems', side_effect=lambda text, cb, mode: callbacks.append(cb)):
            field.SetValue('Shield')
            view.scheduleSearch()
        browser.importStage(Event(fits=sample))
        assert not finished()
        market_ui.Destroy()
        browser.Destroy()
        wait(lambda: not view and not browser)
        callbacks[-1]([2048])
        deferred[-1]((25, data))
        print('PASS: market worker and stale results; ship search, history, batching, selection and destruction')
    for worker in (market.searchWorkerThread, market.shipBrowserWorkerThread):
        worker.stop()
        worker.join(5)
    frame.Destroy()
    wait(lambda: not frame)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--child']:
        exercise(Path(sys.argv[2]), sys.argv[4] if len(sys.argv) == 5 else None)
    else:
        run_isolated(*sys.argv[1:])
