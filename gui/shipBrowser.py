# noinspection PyPackageRequirements
import wx
from logbook import Logger

import gui.globalEvents as GE
import gui.mainFrame
from gui.builtinShipBrowser.categoryItem import CategoryItem
from gui.builtinShipBrowser.fitItem import FitItem
from gui.builtinShipBrowser.shipItem import ShipItem
from service.fit import Fit
from service.market import Market

from gui.builtinShipBrowser.events import EVT_SB_IMPORT_SEL, EVT_SB_STAGE1_SEL, EVT_SB_STAGE2_SEL, EVT_SB_STAGE3_SEL, EVT_SB_SEARCH_SEL
from gui.builtinShipBrowser.pfWidgetContainer import PFWidgetsContainer
from gui.builtinShipBrowser.navigationPanel import NavigationPanel
from gui.builtinShipBrowser.raceSelector import RaceSelector
from gui.builtinShipBrowser.pfStaticText import PFStaticText

pyfalog = Logger(__name__)


class ShipBrowser(wx.Panel):
    def __init__(self, parent):
        wx.Panel.__init__(self, parent, style=0)

        self._refreshPending = False
        self._activeStage = 1
        self._lastStage = 0
        self.browseHist = []
        self.lastStage = (0, 0)
        self.mainFrame = gui.mainFrame.MainFrame.getInstance()

        self.categoryList = []
        self._shipRequest = 0

        self._stage1Data = -1
        self._stage2Data = -1
        self._stage3Data = -1
        self._stage3ShipName = ""
        self.fitIDMustEditName = -1
        self.filterShipsWithNoFits = False
        self.recentFits = False

        self.racesFilter = {}

        self.showRacesFilterInStage2Only = True

        for race in self.RACE_ORDER:
            if race:
                self.racesFilter[race] = False

        self.SetSizeHints(wx.DefaultSize, wx.DefaultSize)

        mainSizer = wx.BoxSizer(wx.VERTICAL)

        self.navpanel = NavigationPanel(self)
        mainSizer.Add(self.navpanel, 0, wx.EXPAND)

        self.lpane = PFWidgetsContainer(self)
        layout = wx.HORIZONTAL

        self.raceselect = RaceSelector(self, layout=layout, animate=False)
        container = wx.BoxSizer(wx.VERTICAL if layout == wx.HORIZONTAL else wx.HORIZONTAL)

        if layout == wx.HORIZONTAL:
            container.Add(self.lpane, 1, wx.EXPAND)
            container.Add(self.raceselect, 0, wx.EXPAND)
        else:
            container.Add(self.raceselect, 0, wx.EXPAND)
            container.Add(self.lpane, 1, wx.EXPAND)

        mainSizer.Add(container, 1, wx.EXPAND)
        self.SetSizer(mainSizer)
        self.Layout()
        self.Show()

        self.Bind(wx.EVT_SIZE, self.SizeRefreshList)
        self.Bind(EVT_SB_STAGE2_SEL, self.stage2)
        self.Bind(EVT_SB_STAGE1_SEL, self.stage1)
        self.Bind(EVT_SB_STAGE3_SEL, self.stage3)
        self.Bind(EVT_SB_SEARCH_SEL, self.searchStage)
        self.Bind(EVT_SB_IMPORT_SEL, self.importStage)

        self.mainFrame.Bind(GE.FIT_CHANGED, self.RefreshList)
        self.Bind(wx.EVT_WINDOW_DESTROY, self._onDestroy)

        self.stage1(None)

    def GetBrowserContainer(self):
        return self.lpane

    def RefreshContent(self):
        stage = self.GetActiveStage()
        if stage == 1:
            return
        stageData = self.GetStageData(stage)
        self.navpanel.gotoStage(stage, stageData)

    def RefreshList(self, event):
        event.Skip()
        activeFitID = self.mainFrame.getActiveFit()
        if activeFitID is not None and activeFitID not in event.fitIDs:
            return

        stage = self.GetActiveStage()
        if stage in (3, 4, 5):
            self._scheduleRefresh()

    def SizeRefreshList(self, event):
        self._scheduleRefresh()
        event.Skip()

    def _scheduleRefresh(self):
        if not self._refreshPending:
            self._refreshPending = True
            wx.CallAfter(self._refreshRows)

    def _refreshRows(self):
        self._refreshPending = False
        if self and not self.IsBeingDeleted():
            self.lpane.RefreshList(True)

    def _onDestroy(self, event):
        if event.GetEventObject() is self and self.mainFrame:
            self.mainFrame.Unbind(GE.FIT_CHANGED, handler=self.RefreshList)
        event.Skip()

    def GetActiveStage(self):
        return self._activeStage

    def GetLastStage(self):
        return self._lastStage

    def GetStageData(self, stage):
        if stage == 1:
            return self._stage1Data
        if stage == 2:
            return self._stage2Data
        if stage == 3:
            return self._stage3Data
        if stage == 4:
            return self.navpanel.lastSearch
        return -1

    def GetStage3ShipName(self):
        return self._stage3ShipName

    def ToggleRacesFilter(self, race):
        if self.racesFilter[race]:
            self.racesFilter[race] = False
        else:
            self.racesFilter[race] = True

    def GetRaceFilterState(self, race):
        return self.racesFilter[race]

    def stage1(self, event):
        self.navpanel.searchTimer.Stop()
        self.navpanel.ToggleRecentShips(False, False)
        self._lastStage = self._activeStage
        self._activeStage = 1
        self.lastdata = 0
        self.browseHist = [(1, 0)]

        self.navpanel.ShowNewFitButton(False)
        self.navpanel.ShowSwitchEmptyGroupsButton(False)

        sMkt = Market.getInstance()
        sFit = Fit.getInstance()
        self.lpane.ShowLoading(False)

        self.lpane.Freeze()
        self.lpane.RemoveAllChildren()

        pyfalog.debug("Populate ship category list.")
        if not self.categoryList:
            self.categoryList = sorted(sMkt.getShipRoot(), key=lambda group: group.displayName)

        # 仅在隐藏空分类时查询已有配船的船型，不再为初始化界面加载所有舰船。
        if self.filterShipsWithNoFits:
            ship_ids = [ship_id for ship_id, count in sFit.countAllFitsGroupedByShip() if count]
            fitted_groups = {sMkt.getGroupByItem(ship).ID for ship in sMkt.getItems(ship_ids, eager=('group',))
                             if sMkt.getPublicityByItem(ship)}
        for group in self.categoryList:
            if self.filterShipsWithNoFits and group.ID not in fitted_groups:
                continue
            self.lpane.AddWidget(CategoryItem(self.lpane, group.ID, (group.displayName, 0)))

        self.navpanel.ShowSwitchEmptyGroupsButton(True)

        self.lpane.RefreshList()
        self.lpane.Thaw()
        self.raceselect.RebuildRaces(self.RACE_ORDER)
        if self.showRacesFilterInStage2Only:
            self.raceselect.Show(False)
            self.Layout()

    RACE_ORDER = [
        "amarr", "caldari", "gallente", "minmatar",
        "sisters", "ore", "concord",
        "serpentis", "angel", "blood", "sansha", "guristas", "mordu",
        "deathless", "jove", "triglavian", "upwell", None
    ]

    def raceNameKey(self, ship):
        return self.RACE_ORDER.index(ship.race), ship.name

    def stage2Callback(self, data, request):
        category_id, rows = data
        if (not self or self.IsBeingDeleted() or self.GetActiveStage() != 2 or
                category_id != self._stage2Data or request != self._shipRequest):
            return
        self.navpanel.ToggleRecentShips(False, False)
        ships = sorted(rows, key=self.raceNameKey)
        races = list(dict.fromkeys(ship.race for ship in ships if ship.race))
        selected = {race for race in races if self.racesFilter.get(race)}
        counts = dict(Fit.getInstance().countAllFitsGroupedByShip())
        hideEmpty = self.filterShipsWithNoFits

        def widgets():
            for ship in ships:
                fits = counts.get(ship.ID, 0)
                if hideEmpty and not fits:
                    continue
                if selected and ship.race and ship.race not in selected:
                    continue
                info = (ship.name, ship.trait, fits)
                yield ShipItem(self.lpane, ship.ID, info, ship.race, ship.graphicID)

        self.raceselect.RebuildRaces(races)

        self.lpane.ShowLoading(False)

        if self.showRacesFilterInStage2Only:
            self.raceselect.Show(True)
            self.Layout()
        self.lpane.AddWidgets(widgets())

    def stage2(self, event):
        self.navpanel.searchTimer.Stop()
        self._lastStage = self._activeStage
        self._activeStage = 2
        self.lastdata = self._stage2Data = event.categoryID
        self.lpane.ShowLoading()
        self.lpane.RemoveAllChildren()

        # 同一分类也可能连续刷新，丢弃上一次请求排队中的回调。
        self._shipRequest += 1
        request = self._shipRequest
        Market.getInstance().getShipListDelayed(event.categoryID, lambda data: self.stage2Callback(data, request))

        self.navpanel.ShowNewFitButton(False)
        self.navpanel.ShowSwitchEmptyGroupsButton(True)

    @staticmethod
    def nameKey(info):
        return info[1]

    def stage3(self, event):
        self.navpanel.searchTimer.Stop()
        self.navpanel.ToggleRecentShips(False, False)
        self.lpane.ShowLoading(False)

        # Don't append to history on return, creation or copying a fit.
        if getattr(event, "back", False):
            self.browseHist.append((self._activeStage, self.lastdata))

        shipID = event.shipID
        self.lastdata = shipID
        self._lastStage = self._activeStage
        self._activeStage = 3

        sFit = Fit.getInstance()
        sMkt = Market.getInstance()

        ship = sMkt.getItem(shipID)

        self.lpane.RemoveAllChildren()
        fitList = sFit.getFitsWithShip(shipID)

        if len(fitList) == 0:
            stage, data = self.browseHist.pop()
            self.navpanel.gotoStage(stage, data)
            return

        self.navpanel.ShowNewFitButton(True)
        self.navpanel.ShowSwitchEmptyGroupsButton(False)

        if self.showRacesFilterInStage2Only:
            self.raceselect.Show(False)
            self.Layout()

        fitList.sort(key=self.nameKey)
        shipName = ship.name

        self._stage3ShipName = shipName
        self._stage3Data = shipID

        shipTrait = ship.traits.display if (ship.traits is not None) else ""  # empty string if no traits

        self.lpane.AddWidgets(
            FitItem(self.lpane, ID, (shipName, shipTrait, name, booster, timestamp, notes), shipID, graphicID=graphicID)
            for ID, name, booster, timestamp, notes, graphicID in fitList)
        self.raceselect.RebuildRaces(self.RACE_ORDER)

    def searchStage(self, event):
        self.navpanel.searchTimer.Stop()
        self.lpane.ShowLoading(False)

        self.navpanel.ShowNewFitButton(False)
        self.navpanel.ShowSwitchEmptyGroupsButton(False)

        if not event.back and self._activeStage != 4:
            self.browseHist.append((self._activeStage, self.lastdata) if self.browseHist else (1, 0))
        self._lastStage = self._activeStage
        self._activeStage = 4
        self.lastdata = self.navpanel.lastSearch = event.text
        if event.back and self.navpanel.BrowserSearchBox.GetValue() != event.text:
            self.navpanel.BrowserSearchBox.ChangeValue(event.text)
        self.lpane.RemoveAllChildren()
        self.raceselect.RebuildRaces(self.RACE_ORDER)

        if self.showRacesFilterInStage2Only:
            self.raceselect.Show(False)
            self.Layout()
        if event.text:
            self.lpane.AddWidgets(self._searchWidgets(event.text))

    def _searchWidgets(self, query):
        sMkt = Market.getInstance()
        sFit = Fit.getInstance()
        ships = sMkt.searchShips(query)
        fitList = sFit.searchFits(query)
        counts = dict(sFit.countAllFitsGroupedByShip()) if ships else {}
        for ship in ships:
            trait = ship.traits.display if ship.traits is not None else ''
            yield ShipItem(self.lpane, ship.ID, (ship.name, trait, counts.get(ship.ID, 0)), ship.race, ship.graphicID)

        # Look up hulls and their traits once, preserving the fit service's order.
        hulls = {ship.ID: ship for ship in sMkt.getItems({row[2] for row in fitList}, eager='traits')
                 if sMkt.getPublicityByItem(ship)} if fitList else {}
        for ID, name, shipID, shipName, booster, timestamp, notes in fitList:
            ship = hulls.get(shipID)
            if ship is None:
                continue
            trait = ship.traits.display if ship.traits is not None else ''
            yield FitItem(self.lpane, ID, (shipName, trait, name, booster, timestamp, notes), shipID, graphicID=ship.graphicID)
        if not ships and not fitList:
            yield PFStaticText(self.lpane, label="No matching results.")

    def importStage(self, event):
        """
        The import stage handles both displaying fits after importing as well as displaying recent fits. todo: need to
        reconcile these two better into a more uniform function, right now hacked together to get working
        """
        self.navpanel.searchTimer.Stop()
        self.lpane.ShowLoading(False)

        self.navpanel.ShowNewFitButton(False)
        self.navpanel.ShowSwitchEmptyGroupsButton(False)

        if getattr(event, "back", False):
            self.browseHist.append((self._activeStage, self.lastdata))

        self._lastStage = self._activeStage
        self._activeStage = 5

        fits = event.fits

        self.lastdata = fits
        self.lpane.RemoveAllChildren()

        self.raceselect.RebuildRaces(self.RACE_ORDER)

        if self.showRacesFilterInStage2Only:
            self.raceselect.Show(False)
            self.Layout()
        if fits:
            self.lpane.AddWidgets(self._importWidgets(fits))

    def _importWidgets(self, fits):
        for fit in fits:
            ship = fit[3]
            trait = ship.traits.display if ship.traits is not None else ''
            yield FitItem(self.lpane, fit[0], (ship.name, trait, fit[1], False, fit[2], fit[4]),
                          ship.ID, graphicID=ship.graphicID)
