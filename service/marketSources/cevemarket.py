# =============================================================================
# Copyright (C) 2020 Copy Liu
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


from math import isfinite
from xml.etree import ElementTree

from logbook import Logger

from eos.saveddata.price import PriceStatus
from service.network import Network
from service.price import Price

pyfalog = Logger(__name__)



class CEveMarketBase:

    @staticmethod
    def fetchPrices(priceMap, fetchTimeout, system=None, serenity=False):
        params = {'typeid': sorted(priceMap)}
        if system is not None:
            params['usesystem'] = system
        baseurl = 'https://www.ceve-market.org/api/marketstat' if serenity else 'https://www.ceve-market.org/tqapi/marketstat'
        network = Network.getInstance()
        data = network.get(url=baseurl, type=network.PRICES, params=params, budget=fetchTimeout)
        for type_ in ElementTree.fromstring(data.text).iter('type'):
            try:
                typeID = int(type_.get('id'))
                percprice = float(type_.findtext('sell/percentile'))
            except (TypeError, ValueError):
                continue
            if typeID not in priceMap or not isfinite(percprice) or percprice <= 0:
                continue
            if system is None:
                priceMap[typeID].system = None
            priceMap[typeID].update(PriceStatus.fetchSuccess, percprice)
            del priceMap[typeID]


class CEveMarketTq(CEveMarketBase):

    name = 'ceve-market.org (Tranquility)'
    group = 'tranquility'

    def __init__(self, priceMap, system, fetchTimeout):
        # Try selected system first
        self.fetchPrices(priceMap, 2 * fetchTimeout / 3, system, serenity=False)
        # If price was not available - try globally
        if priceMap:
            self.fetchPrices(priceMap, fetchTimeout / 3, serenity=False)


class CEveMarketCn(CEveMarketBase):

    name = 'ceve-market.org (Serenity)'
    group = 'serenity'

    def __init__(self, priceMap, system, fetchTimeout):
        # Try selected system first
        self.fetchPrices(priceMap, 2 * fetchTimeout / 3, system, serenity=True)
        # If price was not available - try globally
        if priceMap:
            self.fetchPrices(priceMap, fetchTimeout / 3, serenity=True)


Price.register(CEveMarketCn)
Price.register(CEveMarketTq)
