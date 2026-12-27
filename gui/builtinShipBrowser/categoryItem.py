import wx

from gui.builtinShipBrowser.sfBrowserItem import SFBrowserItem
from gui.bitmap_loader import BitmapLoader
from gui.utils import color as colorUtils, draw as drawUtils, fonts
from .events import Stage2Selected


class CategoryItem(SFBrowserItem):
    def __init__(self, parent, categoryID, fittingInfo, size=(0, 16)):
        super().__init__(parent, size=size)
        self.categoryID = categoryID
        self.fittingInfo = fittingInfo
        self.shipBrowser = self.Parent.Parent
        self.padding = 4
        self.fontBig = wx.Font(fonts.BIG, wx.SWISS, wx.NORMAL, wx.NORMAL)
        self.shipBmp = BitmapLoader.getBitmap('ship_small', 'gui') if categoryID else wx.Bitmap(16, 16)
        self.dropShadowBitmap = drawUtils.CreateDropShadowBitmap(self.shipBmp, 0.2)

    def OnKeyUp(self, event):
        if event.GetKeyCode() in (wx.WXK_SPACE, wx.WXK_RETURN):
            self.selectCategory(event)
        event.Skip()

    def GetType(self):
        return 1

    def selectCategory(self, event):
        wx.PostEvent(self.shipBrowser, Stage2Selected(categoryID=self.categoryID, back=False))

    def MouseLeftUp(self, event):
        self.selectCategory(event)

    def DrawItem(self, mdc):
        height = self.GetRect().height
        name = self.fittingInfo[0]
        mdc.SetFont(self.fontBig)
        mdc.SetTextForeground(colorUtils.GetSuitable(wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW), 1))
        y = round((height - self.shipBmp.GetHeight()) / 2)
        mdc.DrawBitmap(self.dropShadowBitmap, self.padding + 1, y + 1)
        mdc.DrawBitmap(self.shipBmp, self.padding, y, 0)
        mdc.DrawText(name, self.shipBmp.GetWidth() + 2 * self.padding, round((height - mdc.GetTextExtent(name)[1]) / 2))
