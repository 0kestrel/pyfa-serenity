"""Offline tests. Load the real price model, sources, service and stats views
against isolated settings, a memory store and a queued wx event loop.
"""
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from queue import Queue
import sys
from threading import current_thread, main_thread, Event
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
CN = 'ceve-market.org (Serenity)'
TQ = 'ceve-market.org (Tranquility)'


def load(name):
    spec = spec_from_file_location(name, ROOT.joinpath(*name.split('.')).with_suffix('.py'))
    mod = sys.modules[name] = module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stub(name, **kwargs):
    mod = sys.modules[name] = ModuleType(name)
    mod.__dict__.update(kwargs)
    return mod


def xml(*prices):
    rows = ''.join(f'<type id="{i}"><sell><percentile>{p}</percentile></sell></type>' for i, p in prices)
    return NS(text=f'<evec_api><marketstat>{rows}</marketstat></evec_api>')


class Options(dict):
    def save(self):
        pass


class PriceTest(unittest.TestCase):
    def setUp(self):
        modules = patch.dict(sys.modules)
        modules.start()
        self.addCleanup(modules.stop)
        for name in list(sys.modules):
            if name.startswith('service.marketSources'):
                sys.modules.pop(name)
        self.events = Queue()
        stub('wx', CallAfter=lambda f, *a: self.events.put((f, a)), GetTranslation=str)
        stub('config', language='zh_CN')
        stub('logbook', Logger=Mock())
        self.store = {}
        self.commits = []
        self.db = stub('eos.db', getPrice=self.store.get, add=lambda p: self.store.update({p.typeID: p}),
                       clearPrices=Mock(side_effect=self.store.clear), commit=lambda: self.commits.append(current_thread()))
        stub('eos', db=self.db)
        stub('eos.const', SYNCHRONIZER_SETS={})
        self.model = load('eos.saveddata.price')
        stub('service', __path__=[str(ROOT / 'service')])
        self.opts = Options(priceSource=CN, priceSystem='Jita', priceCacheMarket=(CN, 'Jita'), priceCacheOrigins={})
        self.fit = NS(serviceFittingOptions=self.opts)
        stub('service.fit', Fit=NS(getInstance=lambda: self.fit, fitItemIter=lambda fit: [fit.ship.item]))
        stub('service.market', Market=NS(getInstance=lambda: NS(getItem=lambda i: i)))
        self.net = NS(PRICES=4, get=Mock(return_value=xml((1, 12.5), (2, 8))), is_enabled=Mock(return_value=True))
        self.disabled = type('AccessDisabled', (Exception,), {})
        stub('service.network', Network=NS(getInstance=lambda: self.net, PRICES=4),
             TimeoutError=TimeoutError, AccessDisabled=self.disabled)
        self.service = load('service.price').Price.getInstance()
        self.addCleanup(self.stop)
        self.one, self.two = [NS(ID=i, marketGroupID=1) for i in (1, 2)]
        self.received = []

    def stop(self):
        thread = self.service.priceWorkerThread
        thread.stop()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())

    def step(self, count=1):
        for _ in range(count):
            f, args = self.events.get(timeout=3)
            f(*args)

    def loadViews(self):
        class StatsView:
            register = staticmethod(lambda: None)
            layoutIfNeeded = staticmethod(lambda: None)
        stub('gui.statsView', StatsView=StatsView)
        stub('gui.bitmap_loader', BitmapLoader=None)
        stub('gui.utils.numberFormatter', formatAmount=lambda n, *a, **kw: str(n))
        stub('service.settings', MarketPriceSettings=NS(getInstance=dict))
        self.full = load('gui.builtinStatsViews.priceViewFull')
        self.mini = load('gui.builtinStatsViews.priceViewMinimal')

    def test_pending_inflight_and_valid_cache(self):
        started, release = Event(), Event()
        def fetch(**kwargs):
            started.set()
            if not release.wait(3):
                raise AssertionError('test did not release request')
            return xml((1, 10), (2, 25))
        self.net.get.side_effect = fetch
        for _ in range(5):
            self.service.getPrices([self.two, self.one, self.one], self.received.append)
        self.step()
        self.assertTrue(started.wait(3))
        for _ in range(5):
            self.service.getPrices([self.two], self.received.append, waitforthread=True)
        release.set()
        self.step()
        self.assertEqual(self.net.get.call_count, 1)
        self.assertEqual(self.net.get.call_args.kwargs['params']['typeid'], [1, 2])
        self.assertEqual(len(self.received), 10)
        self.assertEqual(sum(len(rows) for rows in self.received), 20)
        self.assertEqual(self.commits, [main_thread()])
        self.assertFalse(self.service._waiting)
        self.assertFalse(self.service.getPrices([self.one], self.received.append))
        self.step()
        self.assertEqual(self.net.get.call_count, 1)
        self.assertEqual(len(self.commits), 1)
        self.assertEqual(self.received[-1][0].price, 10)

    def test_serenity_partial_global_no_tq(self):
        self.net.get.side_effect = [xml((1, 'NaN'), (2, 0), (99, 999)), xml((1, 8), (2, 0))]
        self.service.getPrices([self.one, self.two], self.received.append)
        self.step(2)
        self.assertEqual(len(self.received), 1)
        self.assertEqual(self.service.origins, {1: (CN, None)})
        self.assertEqual(self.store[2].status, self.model.PriceStatus.fetchFail)
        self.assertEqual(self.net.get.call_count, 2)
        for call in self.net.get.call_args_list:
            self.assertEqual(call.kwargs['url'], 'https://www.ceve-market.org/api/marketstat')
        self.assertLessEqual(sum(c.kwargs['budget'] for c in self.net.get.call_args_list), 30)

    def test_offline_and_disable_during_request(self):
        self.net.is_enabled.return_value = False
        self.service.getPrices([self.one], self.received.append)
        self.step()
        self.net.get.assert_not_called()
        self.net.is_enabled.return_value = True
        self.net.get.side_effect = self.disabled
        self.service.getPrices([self.one], self.received.append)
        self.step(2)
        self.assertFalse(self.commits)
        self.assertEqual(self.received[-1][0].status, self.model.PriceStatus.initialized)
        self.net.get.side_effect = None
        self.service.getPrices([self.one], self.received.append)
        self.step(2)
        self.assertEqual(self.store[1].price, 12.5)

    def test_timeout_preserves_expired_price_and_force_overrides_backoff(self):
        self.service.getPrices([self.one], self.received.append)
        self.step(2)
        self.store[1].time -= 3 * 3600
        self.net.get.side_effect = TimeoutError()
        self.service.getPrices([self.one], self.received.append, validityOverride=2 * 3600)
        self.step(2)
        self.assertEqual(self.store[1].price, 12.5)
        self.assertEqual(self.store[1].status, self.model.PriceStatus.fetchTimeout)
        self.assertFalse(self.service.getPrices([self.one], self.received.append))
        self.step()
        self.net.get.side_effect = None
        self.assertTrue(self.service.getPrices([self.one], self.received.append, validityOverride=0))
        self.step(2)
        self.assertEqual(self.store[1].status, self.model.PriceStatus.fetchSuccess)

    def test_switch_discards_old_delivery_and_cache(self):
        self.service.getPrices([self.one], self.received.append)
        self.step()
        # Wait for the result to be queued without executing the UI callback.
        delivery = self.events.get(timeout=3)
        self.opts['priceSource'] = TQ
        self.service.syncMarket()
        f, args = delivery
        f(*args)
        self.assertFalse(self.commits or self.received or self.service._waiting)
        self.service.getPrices([self.one], self.received.append)
        self.step(2)
        self.assertIn('/tqapi/', self.net.get.call_args.kwargs['url'])
        self.opts['priceSystem'] = 'Amarr'
        self.service.syncMarket()
        self.assertEqual(self.service.cached(self.one).price, 0)
        self.assertEqual(self.opts['priceCacheMarket'], (TQ, 'Amarr'))
        self.assertEqual(self.db.clearPrices.call_count, 2)

    def test_partly_overlapping_requests_complete_once(self):
        self.service.getPrices([self.one], self.received.append)
        self.step()
        first, args = self.events.get(timeout=3)
        self.service.getPrices([self.one, self.two], self.received.append)
        first(*args)
        self.assertEqual(len(self.received), 1)
        self.step(2)
        self.assertEqual([c.kwargs['params']['typeid'] for c in self.net.get.call_args_list], [[1], [2]])
        self.assertEqual(len(self.received), 2)
        self.assertEqual([p.price for p in self.received[-1]], [12.5, 8])
        self.assertFalse(self.service._waiting)

    def test_cache_reused_across_service_restart(self):
        self.service.getPrices([self.one], self.received.append)
        self.step(2)
        self.stop()
        self.service = type(self.service)()
        self.assertFalse(self.service.getPrices([self.one], self.received.append))
        self.step()
        self.assertEqual(self.received[-1][0].price, 12.5)
        self.assertEqual(self.net.get.call_count, 1)
        self.db.clearPrices.assert_not_called()

    def test_legacy_cache_and_invalid_source_do_not_fall_back(self):
        self.store[1] = self.model.Price(1)
        self.store[1].update(self.model.PriceStatus.fetchSuccess, 123)
        self.opts.update(priceCacheMarket=None, priceSource='unavailable')
        self.service.syncMarket()
        self.service.getPrices([self.one], self.received.append)
        self.step(2)
        self.assertEqual(self.received[0][0].price, 0)
        self.net.get.assert_not_called()

    def test_panel_states_and_no_late_updates(self):
        self.loadViews()
        panel = self.mini.PriceViewMinimal(None)
        panel.panel = panel.headerPanel = True
        for key in ('PriceShip', 'PriceFittings', 'PriceTotal', 'EMStatus'):
            setattr(panel, 'label' + key, Mock())
        fit = NS(ship=NS(item=self.one), modules=[], fighters=[], drones=[], boosters=[], appliedImplants=[], cargo=[])
        panel.refreshPanel(fit)
        panel.refreshPanel(None)
        self.step(2)
        panel.labelPriceShip.SetLabel.assert_called_with('—')
        panel.refreshPanel(fit)
        self.step()
        panel.labelPriceShip.SetLabel.assert_called_with('12.5 ISK')
        self.assertIn('缓存', panel.labelEMStatus.SetLabel.call_args.args[0])
        self.store[1].update(self.model.PriceStatus.fetchFail)
        sys.modules['config'].language = 'en_US'
        panel.refreshPanel(fit)
        self.step()
        self.assertIn('Stale', panel.labelEMStatus.SetLabel.call_args.args[0])
        panel.labelPriceShip.SetLabel.assert_called_with('12.5 ISK')


if __name__ == '__main__':
    unittest.main()
