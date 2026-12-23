import wx

import gui.fitCommands as cmd
import gui.mainFrame
from gui.contextMenu import ContextMenuSingle
from service.fit import Fit

_t = wx.GetTranslation


class BoosterAdd(ContextMenuSingle):

    def __init__(self):
        self.mainFrame = gui.mainFrame.MainFrame.getInstance()

    def display(self, callingWindow, srcContext, mainItem):
        if srcContext not in ('marketItemGroup', 'marketItemMisc'):
            return False

        if self.mainFrame.getActiveFit() is None:
            return False

        if mainItem is None:
            return False

        if not mainItem.isBooster:
            return False

        fit = Fit.getInstance().getFit(self.mainFrame.getActiveFit())
        if fit is None or fit.isStructure:
            return False

        return True

    def getText(self, callingWindow, itmContext, mainItem):
        return _t('Add {} to Boosters').format(mainItem.name)

    def activate(self, callingWindow, fullContext, mainItem, i):
        command = cmd.GuiAddBoosterCommand(
                fitID=self.mainFrame.getActiveFit(),
                itemID=int(mainItem.ID))
        if self.mainFrame.command.Submit(command):
            self.mainFrame.additionsPane.select('Boosters', focus=False)


BoosterAdd.register()
