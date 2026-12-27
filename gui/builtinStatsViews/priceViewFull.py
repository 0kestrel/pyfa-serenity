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

# noinspection PyPackageRequirements
from itertools import chain

import wx
import config
from eos.saveddata.price import PriceStatus
from gui.statsView import StatsView
from gui.bitmap_loader import BitmapLoader
from gui.utils.numberFormatter import formatAmount
from service.price import Fit, Price
from service.settings import MarketPriceSettings

_t = wx.GetTranslation


def _text(zh, en):
    return zh if config.language == 'zh_CN' else _t(en)


def priceStatus(service, prices, updating):
    source, system = service.market
    origins = {service.origins.get(p.typeID, (source, system)) for p in prices if p.price}
    sources = sorted({s for s, _ in origins} or {source})
    names = {'ceve-market.org (Serenity)': _text('晨曦 CEVE', 'CEVE CN'),
             'ceve-market.org (Tranquility)': _text('欧服 CEVE', 'CEVE TQ'),
             'fuzzwork market': 'Fuzzwork'}
    label = names.get(sources[0], sources[0]) if len(sources) == 1 else _text('多来源', 'Mixed')
    if any(location is None for _, location in origins):
        system += '/' + _text('全域', 'Global')
    states = []
    if not service.enabled():
        states.append(_text('离线', 'Offline'))
    if updating:
        states.append(_text('更新中', 'Updating'))
    if any(p.price and (p.status != PriceStatus.fetchSuccess or not p.isValid()) for p in prices):
        states.append(_text('已过期', 'Stale'))
    elif any(p.price for p in prices):
        states.append(_text('缓存', 'Cached'))
    if not updating and any(not p.price for p in prices):
        states.append(_text('缺价', 'Missing'))
    info = '\n'.join(sorted(f'{s} · {loc or _text("全域", "Global")}' for s, loc in origins or {service.market}))
    return ' · '.join([label, system, *states]), info


class PriceViewFull(StatsView):
    name = "priceViewFull"
    minimal = False

    def __init__(self, parent):
        StatsView.__init__(self)
        self.parent = parent
        self.settings = MarketPriceSettings.getInstance()
        self._revision = 0

    def getHeaderText(self, fit):
        return _t("Price")

    def populatePanel(self, contentPanel, headerPanel):
        contentSizer = contentPanel.GetSizer()
        self.panel = contentPanel
        self.headerPanel = headerPanel

        headerContentSizer = wx.BoxSizer(wx.HORIZONTAL)
        hsizer = headerPanel.GetSizer()
        hsizer.Add(headerContentSizer, 0, 0, 0)
        self.labelEMStatus = wx.StaticText(headerPanel, wx.ID_ANY, "")
        headerContentSizer.Add(self.labelEMStatus)
        headerPanel.GetParent().AddToggleItem(self.labelEMStatus)

        gridPrice = wx.GridSizer(1 if self.minimal else 2, 3, 0, 0)
        contentSizer.Add(gridPrice, 0, wx.EXPAND | wx.ALL, 0)
        for _type, label in (
                ("ship", _t("Ship")), ("fittings", _t("Fittings")), ("character", _t("Character")),
                ("drones", _t("Drones")), ("cargoBay", _t("Cargo bay")), ("total", _t("Total"))
        ):
            if self.minimal and _type not in ('ship', 'fittings', 'total'):
                continue
            if _type == "ship":
                image = "ship_big"
            elif _type in ("fittings", "total"):
                image = "%sPrice_big" % _type
            else:
                image = "%s_big" % _type

            box = wx.BoxSizer(wx.HORIZONTAL)
            gridPrice.Add(box, 0, wx.ALIGN_TOP)

            box.Add(BitmapLoader.getStaticBitmap(image, contentPanel, "gui"), 0, wx.ALIGN_CENTER)

            vbox = wx.BoxSizer(wx.VERTICAL)
            box.Add(vbox, 1, wx.EXPAND)

            vbox.Add(wx.StaticText(contentPanel, wx.ID_ANY, label.capitalize()), 0, wx.ALIGN_LEFT)

            hbox = wx.BoxSizer(wx.HORIZONTAL)
            vbox.Add(hbox)

            lbl = wx.StaticText(contentPanel, wx.ID_ANY, "—")
            setattr(self, "labelPrice%s" % _type.capitalize(), lbl)
            hbox.Add(lbl, 0, wx.ALIGN_LEFT)

    def refreshPanel(self, fit):
        self._revision += 1
        revision = self._revision
        updating = False
        if fit is not None:
            def done(prices):
                if updating and revision == self._revision and self.panel and self.headerPanel:
                    self.refreshPanelPrices(fit)

            updating = Price.getInstance().getPrices(Fit.fitItemIter(fit), done)
        self.refreshPanelPrices(fit, updating)

    def refreshPanelPrices(self, fit=None, updating=False):
        groups = {key: [] for key in ('Ship', 'Fittings', 'Drones', 'Cargobay', 'Character')}
        if fit is not None:
            service = Price.getInstance()
            groups['Ship'] = [(service.cached(fit.ship.item), 1)]
            groups['Fittings'] = [(service.cached(m.item), 1) for m in fit.modules if not m.isEmpty]
            groups['Drones'] = [(service.cached(d.item), d.amount) for d in chain(fit.drones, fit.fighters)]
            groups['Cargobay'] = [(service.cached(c.item), c.amount) for c in fit.cargo]
            groups['Character'] = [(service.cached(i.item), 1) for i in chain(fit.boosters, fit.appliedImplants)]
            prices = [p for p, amount in chain.from_iterable(groups.values())]
            status, info = priceStatus(service, prices, updating)
        else:
            status, info = '', ''
        self.labelEMStatus.SetLabel(status)
        self.labelEMStatus.SetToolTip(info)

        total = groups['Ship'] + groups['Fittings']
        for key, option in (('Drones', 'drones'), ('Cargobay', 'cargo'), ('Character', 'character')):
            if self.settings.get(option):
                total.extend(groups[key])
        groups['Total'] = total
        for key, entries in groups.items():
            label = getattr(self, 'labelPrice' + key, None)
            if label is None:
                continue
            known = [p.price * count for p, count in entries if p.price]
            if not known:
                label.SetLabel('—')
                label.SetToolTip('—')
                continue
            amount = sum(known)
            suffix = ' +' if len(known) < len(entries) else ''
            label.SetLabel('%s ISK%s' % (formatAmount(amount, 3, 3, 9, currency=True), suffix))
            label.SetToolTip('{:,.2f} ISK'.format(amount) + (_text('（部分缺价）', ' (partial)') if suffix else ''))
        self.layoutIfNeeded()


PriceViewFull.register()
