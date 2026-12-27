# =============================================================================
# Copyright (C) 2010 Diego Duclos
#
# This file is part of pyfa.
#
# pyfa is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# pyfa is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with pyfa.  If not, see <http://www.gnu.org/licenses/>.
# =============================================================================


import queue
import threading
from time import monotonic
from itertools import chain

import math
import wx
from logbook import Logger

from eos import db
from eos.const import SYNCHRONIZER_SETS
from eos.saveddata.price import Price as SavedPrice, PriceStatus
from service.fit import Fit
from service.market import Market
from service.network import AccessDisabled, Network, TimeoutError


pyfalog = Logger(__name__)


class Quote:
    """Worker-local result. Never pass an ORM instance to a price source."""
    def __init__(self, typeID):
        self.typeID = typeID
        self.status = PriceStatus.initialized
        self.price = 0
        self.source = None
        self.system = None

    def update(self, status, price=0):
        self.status = status
        self.price = price


class Price:
    instance = None

    systemsList = {
        "Jita": 30000142,
        "Amarr": 30002187,
        "Dodixie": 30002659,
        "Rens": 30002510,
        "Hek": 30002053
    }

    sources = {}

    def __init__(self):
        # All mutable state except the Queue lives on the wx thread. A typeID
        # stays in _waiting from first submission through delivery on wx.
        self._generation = 0
        self._cache = {}
        self._waiting = {}
        self._pending = {}
        self._cancelled = threading.Event()
        self._market = None
        self.syncMarket()
        self.priceWorkerThread = PriceWorkerThread(self._deliver)
        self.priceWorkerThread.daemon = True
        self.priceWorkerThread.start()

    @classmethod
    def register(cls, source):
        cls.sources[source.name] = source

    @classmethod
    def getInstance(cls):
        if cls.instance is None:
            cls.instance = Price()
        return cls.instance

    def syncMarket(self, clear=False):
        options = Fit.getInstance().serviceFittingOptions
        market = options['priceSource'], options['priceSystem']
        if market == self._market and not clear:
            return
        # Legacy rows have no market identity. Never label them as the new market.
        if clear or options['priceCacheMarket'] != market:
            db.clearPrices()
            options['priceCacheMarket'] = market
            options['priceCacheOrigins'] = {}
            # Persist before accepting any new rows, even if the app later crashes.
            options.save()
        self._market = market
        self.origins = options['priceCacheOrigins']
        self._cancelled.set()
        self._cancelled = threading.Event()
        self._generation += 1
        self._cache.clear()
        self._pending.clear()
        self._waiting.clear()

    @property
    def market(self):
        return self._market

    @staticmethod
    def enabled():
        return Network.getInstance().is_enabled(Network.PRICES)

    @classmethod
    def fetchPrices(cls, typeIDs, market, fetchTimeout, cancelled=None):
        """Fetch worker-local quotes within one monotonic deadline."""
        primary, system = market
        results = {key: Quote(key) for key in typeIDs}
        if primary not in cls.sources or system not in cls.systemsList:
            return results
        selected = cls.sources[primary]
        sources = [selected] + [s for s in cls.sources.values() if s != selected and s.group == selected.group]
        missing = results.copy()
        deadline = monotonic() + fetchTimeout
        failure = PriceStatus.fetchTimeout
        for index, source in enumerate(sources):
            remaining = deadline - monotonic()
            if not missing or remaining <= 0:
                break
            if (cancelled is not None and cancelled.is_set()) or not cls.enabled():
                return results
            for quote in missing.values():
                quote.source, quote.system = source.name, system
            try:
                # Descending weights n, n-1, ... 1, reusing unspent time.
                source(missing, cls.systemsList[system], remaining * 2 / (len(sources) - index + 1))
                failure = PriceStatus.fetchFail
            except AccessDisabled:
                return results
            except TimeoutError:
                pyfalog.warning('Price fetch timeout for {}', source.name)
            except Exception as exc:
                failure = PriceStatus.fetchFail
                pyfalog.warning('Price fetch failed for {}: {}', source.name, type(exc).__name__)
        for quote in missing.values():
            quote.update(failure)
        return results

    def cached(self, item):
        # Item.price creates and flushes a DB row on every miss, even offline.
        if item.ID not in self._cache:
            price = db.getPrice(item.ID) or SavedPrice(item.ID)
            if not item.marketGroupID and price.status != PriceStatus.notSupported:
                price.update(PriceStatus.notSupported)
            self._cache[item.ID] = price
        return self._cache[item.ID]

    def getPriceNow(self, objitem):
        """Get price for provided typeID"""
        sMkt = Market.getInstance()
        item = sMkt.getItem(objitem)

        return self.cached(item).price

    def getPrices(self, objitems, callback, fetchTimeout=30, waitforthread=False, validityOverride=None):
        """Return whether network work is pending; always deliver once on wx.

        A column (waitforthread) also schedules missing prices: the stats panel
        may be hidden, so there may be no other producer to wait for.
        """
        self.syncMarket()
        sMkt = Market.getInstance()
        requests = [self.cached(sMkt.getItem(obj)) for obj in objitems]
        generation = self._generation
        needed = {p.typeID for p in requests if p.status != PriceStatus.notSupported and
                  (validityOverride == 0 or not p.isValid(validityOverride))} if self.enabled() else set()

        def cb(typeID=None):
            needed.discard(typeID)
            if needed or generation != self._generation:
                return
            try:
                callback(requests)
            except Exception:
                pyfalog.exception('Price callback failed')

        if not needed:
            wx.CallAfter(cb)
            return False
        schedule = not self._pending
        for key in needed:
            if key not in self._waiting:
                self._pending[key] = fetchTimeout
                self._waiting[key] = []
            self._waiting[key].append(cb)
        if schedule and self._pending:
            wx.CallAfter(self._dispatch, generation)
        return True

    def _dispatch(self, generation):
        if generation != self._generation or not self._pending:
            return
        batch = tuple(self._pending)
        timeout = min(self._pending.values())
        self._pending.clear()
        self.priceWorkerThread.queue.put((generation, self.market, batch, timeout, self._cancelled))

    def _deliver(self, generation, batch, results):
        self.syncMarket()
        if generation != self._generation:
            return
        listeners = [(key, self._waiting.pop(key, ())) for key in batch]
        changed = False
        origins = {}
        try:
            for key, quote in results.items():
                if quote.status == PriceStatus.initialized:
                    continue
                price = self._cache[key]
                price.update(quote.status, quote.price)
                if quote.status == PriceStatus.fetchSuccess:
                    origins[key] = (quote.source, quote.system)
                db.add(price)
                changed = True
            if changed:
                db.commit()
                self.origins.update(origins)
        except Exception:
            # db.commit() rolls back. Do not let detached results become cache hits.
            for key in batch:
                self._cache.pop(key, None)
            pyfalog.exception('Unable to commit price batch')
        finally:
            for key, callbacks in listeners:
                for cb in callbacks:
                    cb(key)

    def clearPriceCache(self):
        pyfalog.debug("Clearing Prices")
        self.syncMarket(clear=True)

    def findCheaperReplacements(self, items, callback, fit=None, fetchTimeout=10):
        sMkt = Market.getInstance()

        # With a synchronizer rig fitted, modules of its set amplify its bonuses, so they cannot be swapped for
        # modules outside of the set (and the other way around); without one, set membership makes no difference
        setEffectIDs = set()
        if fit is not None:
            fitTypeIDs = {mod.item.ID for mod in fit.modules if not mod.isEmpty}
            setEffectIDs = {effectID for effectID, s in SYNCHRONIZER_SETS.items() if fitTypeIDs & s.rigTypeIDs}

        replacementsAll = {}  # All possible item replacements
        for item in items:
            if item in replacementsAll:
                continue
            itemRepls = sMkt.getReplacements(item, setEffectIDs=setEffectIDs)
            if itemRepls:
                replacementsAll[item] = itemRepls
        itemsToFetch = {i for i in chain(replacementsAll.keys(), *replacementsAll.values())}

        def makeCheapMapCb(requests):
            # Decide what we are going to replace
            replacementsCheaper = {}  # Items which should be replaced
            for replacee, replacers in replacementsAll.items():
                replacer = min(replacers, key=lambda i: self.cached(i).price or math.inf)
                if (self.cached(replacer).price or math.inf) < (self.cached(replacee).price or math.inf):
                    replacementsCheaper[replacee] = replacer
            try:
                callback(replacementsCheaper)
            except (KeyboardInterrupt, SystemExit):
                raise
            except Exception as e:
                pyfalog.critical("Execution of callback from findCheaperReplacements failed.")
                pyfalog.critical(e)

        # Prices older than 2 hours have to be refetched
        validityOverride = 2 * 60 * 60
        self.getPrices(itemsToFetch, makeCheapMapCb, fetchTimeout=fetchTimeout, validityOverride=validityOverride)


class PriceWorkerThread(threading.Thread):

    def __init__(self, deliver):
        super().__init__(name='PriceWorker')
        self.deliver = deliver
        self.queue = queue.Queue()
        self.stopping = threading.Event()

    def run(self):
        while True:
            job = self.queue.get()
            try:
                if job is None or self.stopping.is_set():
                    return
                generation, market, batch, timeout, cancelled = job
                if cancelled.is_set():
                    continue
                try:
                    results = Price.fetchPrices(batch, market, timeout, cancelled)
                except Exception:
                    pyfalog.exception('Price worker failed')
                    results = {}
                if not self.stopping.is_set() and not cancelled.is_set():
                    try:
                        wx.CallAfter(self.deliver, generation, batch, results)
                    except (AssertionError, RuntimeError):
                        return  # wx was torn down during the last network request
            finally:
                self.queue.task_done()

    def stop(self):
        self.stopping.set()
        self.queue.put(None)


# Import market sources only to initialize price source modules, they register on their own
from service.marketSources import evemarketdata, fuzzwork, cevemarket, evetycoon  # noqa: E402
