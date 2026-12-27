# ===============================================================================
# Copyright (C) 2014 Alexandros Kosiaris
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
# ===============================================================================

import wx

import eos.config
from eos.utils.spoolSupport import SpoolType, SpoolOptions
from gui.statsView import StatsView
from gui.bitmap_loader import BitmapLoader
from gui.utils.numberFormatter import formatAmount, roundToPrec

_t = wx.GetTranslation

# Field on the repair result, title, unit, icon, tooltip.
stats = (
    ('capacitor', 'Capacitor:', 'GJ/s', 'capacitorInfo', _t('Capacitor restored')),
    ('shield', 'Shield:', 'HP/s', 'shieldActive', _t('Shield restored')),
    ('armor', 'Armor:', 'HP/s', 'armorActive', _t('Armor restored')),
    ('hull', 'Hull:', 'HP/s', 'hullActive', _t('Hull restored')),
)


class OutgoingViewFull(StatsView):
    name = 'outgoingViewFull'

    def __init__(self, parent):
        super().__init__()
        self.parent = parent
        self._cachedValues = {}

    def getHeaderText(self, fit):
        return _t('Remote Reps')

    def makeHeading(self, parent, text, image):
        return BitmapLoader.getStaticBitmap(image + '_big', parent, 'gui')

    def populatePanel(self, contentPanel, headerPanel):
        self.panel = contentPanel
        self.headerPanel = headerPanel
        self._cachedValues.clear()
        grid = wx.GridSizer(1, len(stats), 0, 0)
        contentPanel.GetSizer().Add(grid, 0, wx.EXPAND)
        for field, title, unit, image, tooltip in stats:
            column = wx.BoxSizer(wx.VERTICAL)
            column.Add(self.makeHeading(contentPanel, title, image), 0, wx.ALIGN_CENTER)
            label = wx.StaticText(contentPanel, label='0 ' + unit)
            label.SetToolTip(tooltip)
            setattr(self, 'labelRemote' + field.title(), label)
            column.Add(label, 0, wx.ALIGN_CENTER)
            grid.Add(column, 1, wx.ALIGN_LEFT)

    def refreshPanel(self, fit):
        # Each spool setting returns all four repair rates together.
        values = ()
        if fit is not None:
            default = eos.config.settings['globalDefaultSpoolupPercentage']
            values = tuple(fit.getRemoteReps(spoolOptions=SpoolOptions(SpoolType.SPOOL_SCALE, scale, force))
                           for scale, force in ((default, False), (0, True), (1, True)))
        for field, _, unit, _, tooltip in stats:
            rates = tuple(getattr(row, field) for row in values) if values else (0, 0, 0)
            if self._cachedValues.get(field) == rates:
                continue
            current, start, end = rates
            spools = roundToPrec(start, 3) != roundToPrec(end, 3)
            if spools:
                tooltip += '\nSpool up: {}-{}'.format(formatAmount(start, 3, 0, 0), formatAmount(end, 3, 0, 0))
            label = getattr(self, 'labelRemote' + field.title())
            suffix = '\u02e2' if spools else ''
            label.SetLabel(f'{formatAmount(current, 3, 0, 0)}{suffix} {unit}')
            label.SetToolTip(tooltip)
            self._cachedValues[field] = rates
        self.layoutIfNeeded()


OutgoingViewFull.register()
