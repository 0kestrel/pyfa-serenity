from gui.builtinShipBrowser.pfListPane import PFListPane
import gui.mainFrame
import gui.utils.anim as animUtils


class PFWidgetsContainer(PFListPane):
    def __init__(self, parent):
        PFListPane.__init__(self, parent)

        # 进度条属于浏览器，切换分类时只销毁列表中的行。
        self.anim = animUtils.LoadAnimation(parent, label="", size=(100, 12))
        self.anim.Stop()
        self.anim.Show(False)

    def ShowLoading(self, mode=True):
        if mode:
            rect = self.GetRect()
            width, height = self.anim.GetSize()
            self.anim.SetPosition((rect.x + (rect.width - width) // 2, rect.y + (rect.height - height) // 2))
            self.anim.Show()
            self.anim.Raise()
            self.anim.Play()
        else:
            self.anim.Stop()
            self.anim.Show(False)

    def IsWidgetSelectedByContext(self, widget):
        mainFrame = gui.mainFrame.MainFrame.getInstance()
        stage = self.Parent.GetActiveStage()
        fit = mainFrame.getActiveFit()
        if stage == 3 or stage == 4:
            if self._wList[widget].GetType() == 3:
                if fit == self._wList[widget].fitID:
                    return True
        return False
