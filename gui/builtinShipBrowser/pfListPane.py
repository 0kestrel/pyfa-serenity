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

from time import perf_counter

# noinspection PyPackageRequirements
import wx
from gui.utils.dark import bindBackgroundToTheme


class PFListPane(wx.ScrolledWindow):

    def __init__(self, parent):
        wx.ScrolledWindow.__init__(self, parent, pos=wx.DefaultPosition, style=wx.TAB_TRAVERSAL)

        self._wList = []
        self.itemsHeight = 1
        self._contentHeight = 0
        self._rowWidth = 0
        self._pendingRows = None
        self._batchTimer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._appendBatch, self._batchTimer)
        self.Bind(wx.EVT_WINDOW_DESTROY, self._onDestroy)

        bindBackgroundToTheme(self)

        self.SetVirtualSize((1, 1))
        self.SetScrollRate(0, 1)

        self.Bind(wx.EVT_SCROLLWIN_LINEUP, self.MScrollUp)
        self.Bind(wx.EVT_SCROLLWIN_LINEDOWN, self.MScrollDown)
        # self.Bind(wx.EVT_CHILD_FOCUS, self.OnChildFocus)
        # self.Bind(wx.EVT_LEFT_DOWN, self.ForceFocus)
        self.SetFocus()
        # self.Bind(wx.EVT_MOUSE_CAPTURE_CHANGED, self.ForceFocus)
        self.Bind(wx.EVT_SCROLLWIN_THUMBRELEASE, self.ForceFocus)

    def ForceFocus(self, event):
        if self.FindFocus() and self.FindFocus().Parent != self:
            self.SetFocus()
        event.Skip()

    def OnChildFocus(self, event):
        event.Skip()
        child = event.GetWindow()
        self.ScrollChildIntoView(child)

    def MScrollUp(self, event):

        posy = self.GetScrollPos(wx.VERTICAL)
        posy -= self.itemsHeight
        self.Scroll(0, round(posy))

        event.Skip()

    def MScrollDown(self, event):

        posy = self.GetScrollPos(wx.VERTICAL)
        posy += self.itemsHeight
        self.Scroll(0, round(posy))

        event.Skip()

    def ScrollChildIntoView(self, child):
        """
        Scrolls the panel such that the specified child window is in view.
        """
        sppu_x, sppu_y = self.GetScrollPixelsPerUnit()
        vs_x, vs_y = self.GetViewStart()
        cr = child.GetRect()
        clntsz = self.GetSize()
        new_vs_x, new_vs_y = -1, -1

        # is it before the left edge?
        if cr.x < 0 < sppu_x:
            new_vs_x = vs_x + (cr.x / sppu_x)

        # is it above the top?
        if cr.y < 0 < sppu_y:
            new_vs_y = vs_y + (cr.y / sppu_y)

        # For the right and bottom edges, scroll enough to show the
        # whole control if possible, but if not just scroll such that
        # the top/left edges are still visible

        # is it past the right edge ?
        if cr.right > clntsz.width and sppu_x > 0:
            diff = (cr.right - clntsz.width + 1) / sppu_x
            if cr.x - diff * sppu_x > 0:
                new_vs_x = vs_x + diff
            else:
                new_vs_x = vs_x + (cr.x / sppu_x)

        # is it below the bottom ?
        if cr.bottom > clntsz.height and sppu_y > 0:
            diff = (cr.bottom - clntsz.height + 1) / sppu_y
            if cr.y - diff * sppu_y > 0:
                new_vs_y = vs_y + diff
            else:
                new_vs_y = vs_y + (cr.y / sppu_y)

        # if we need to adjust
        if new_vs_x != -1 or new_vs_y != -1:
            self.Scroll(round(new_vs_x), round(new_vs_y))

    def AddWidget(self, widget):
        if widget.Parent is not self:
            widget.Reparent(self)
        self._wList.append(widget)

    def AddWidgets(self, widgets):
        """Consume a lazy widget iterator on the UI thread, yielding between batches."""
        self._pendingRows = iter(widgets)
        self._appendBatch()

    def _appendBatch(self, event=None):
        if self._pendingRows is None or self.IsBeingDeleted():
            return
        start = len(self._wList)
        deadline = perf_counter() + 0.010
        # Freezing the entire pane here traverses every old control on each append.
        for _ in range(24):
            widget = next(self._pendingRows, None)
            if widget is None:
                self._pendingRows = None
                break
            self.AddWidget(widget)
            if len(self._wList) - start >= 4 and perf_counter() >= deadline:
                break
        self.RefreshList(start=start)
        if self._pendingRows is not None:
            # A one-shot timer allows paint/input to run even on a busy wx queue.
            self._batchTimer.StartOnce(1)

    def _stopBatch(self):
        self._batchTimer.Stop()
        self._pendingRows = None

    def _onDestroy(self, event):
        if event.GetEventObject() is self:
            self._stopBatch()
        event.Skip()

    def GetWidgetList(self):
        return self._wList

    # Override this method if needed ( return False by default if we do not want to scroll to selected widget)
    def IsWidgetSelectedByContext(self, widget):
        return False

    def RefreshList(self, doRefresh=False, doFocus=False, start=0):
        # Appending a batch must not reposition or reselect all previous batches.
        maxy = self._contentHeight if start else 0
        selected = None
        for i in range(start, len(self._wList)):
            widget = self._wList[i]
            self.itemsHeight = widget.GetSize().height
            widget.SetPosition(self.CalcScrolledPosition((0, maxy)))
            if self.IsWidgetSelectedByContext(i):
                selected = widget
            maxy += self.itemsHeight

        self._contentHeight = maxy
        self.SetVirtualSize((1, maxy))
        cwidth = self.GetVirtualSize().width

        if selected:
            self.ScrollChildIntoView(selected)
            # selected.SetFocus()
        elif doFocus:
            self.SetFocus()

        if cwidth != self._rowWidth:  # e.g. a scrollbar just appeared
            start = 0
            self._rowWidth = cwidth
        for i in range(start, len(self._wList)):
            self._wList[i].SetSize((cwidth, self._wList[i].GetSize().height))
            if doRefresh is True:
                self._wList[i].Refresh()

        # This is needed as under GTK wx does not emit scroll up/scroll down
        # events, see issue #1909 for more info
        if 'wxGTK' in wx.PlatformInfo:
            self.SetScrollRate(0, self.itemsHeight)

    def RemoveWidget(self, child):
        self._wList.remove(child)
        child.DestroyLater()

    def RemoveAllChildren(self):
        # 由容器统一释放原生窗口及其 Python 包装对象，不逐行覆盖控件内部状态。
        self._stopBatch()
        self._wList.clear()
        self.DestroyChildren()
        self._contentHeight = 0
        self.SetVirtualSize((1, 1))
        self.Scroll(0, 0)
