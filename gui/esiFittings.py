import json

import requests
# noinspection PyPackageRequirements
import wx
from logbook import Logger

import config
import gui.globalEvents as GE
from eos.db import getItem
from eos.saveddata.cargo import Cargo
import gui.mainFrame
from gui.auxWindow import AuxiliaryFrame
from gui.display import Display
from gui.characterEditor import APIView
from service.character import Character
from service.esi import Esi
from service.esiAccess import APIException
from service.fit import Fit
from service.port import Port
from service.port.esi import ESIExportException
from service.settings import EsiSettings


_t = wx.GetTranslation
pyfalog = Logger(__name__)


def _message(zh, en):
    return zh if config.language == 'zh_CN' else _t(en)


class _FittingFrame(AuxiliaryFrame):
    """One outstanding ESI request per window. All methods run on the wx thread."""

    def _initRequests(self):
        self._closing = False
        self._generation = 0
        self._pending = None
        self._handle = None
        self.charChoice.Bind(wx.EVT_CHOICE, self._reset)
        self.mainFrame.Bind(GE.EVT_SSO_LOGIN, self.updateCharList)
        self.mainFrame.Bind(GE.EVT_SSO_LOGOUT, self.updateCharList)
        self.Bind(wx.EVT_CLOSE, self._onClose)
        self.Bind(wx.EVT_WINDOW_DESTROY, self._onClose)
        self.Bind(wx.EVT_CHAR_HOOK, self.kbEvent)
        self.updateCharList()

    def kbEvent(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE and event.GetModifiers() == wx.MOD_NONE:
            self.Close()
            return
        event.Skip()

    def _onClose(self, event):
        event.Skip()
        if self._closing or event.GetEventObject() is not self:
            return
        self._closing = True
        self._invalidate()
        if self.mainFrame:
            self.mainFrame.Unbind(GE.EVT_SSO_LOGIN, handler=self.updateCharList)
            self.mainFrame.Unbind(GE.EVT_SSO_LOGOUT, handler=self.updateCharList)

    def _invalidate(self):
        self._generation += 1
        self._pending = None
        handle, self._handle = self._handle, None
        if handle is not None:
            handle.cancel()

    def updateCharList(self, event=None):
        if event is not None:
            event.Skip()
        if self._closing:
            return
        active = self.getActiveCharacter()
        self.charChoice.Clear()
        selected = 0
        for char in Esi.getInstance().getSsoCharacters():
            index = self.charChoice.Append(char.characterDisplay, char.ID)
            if char.ID == active:
                selected = index
        if self.charChoice.GetCount():
            self.charChoice.SetSelection(selected)
        self._reset()

    def _reset(self, event=None):
        self._invalidate()
        self._clearSelection()
        self._status('')
        self._syncControls()

    def _clearSelection(self):
        pass

    def getActiveCharacter(self):
        selection = self.charChoice.GetSelection()
        return self.charChoice.GetClientData(selection) if selection != wx.NOT_FOUND else None

    def _submit(self, action, payload, success, failure=None):
        charID = self.getActiveCharacter()
        server = EsiSettings.getInstance().get('server')
        self._generation += 1
        generation = self._generation
        self._pending = action
        self._syncControls()

        def finish(callback, result):
            if generation != self._generation or not self or self.IsBeingDeleted() or not self._pending:
                return
            self._handle = self._pending = None
            if charID != self.getActiveCharacter() or server != EsiSettings.getInstance().get('server'):
                self._reset()
                return
            try:
                callback(result)
            finally:
                if self and not self._closing and generation == self._generation:
                    self._syncControls()

        def onError(ex):
            finish(failure or self._failure, ex)

        try:
            handle = Esi.getInstance().submitFitting(
                action, charID, payload, lambda result: finish(success, result), onError)
        except Exception as ex:
            # Local validation or a full queue can reject submission immediately.
            onError(ex)
        else:
            if self._pending and generation == self._generation:
                self._handle = handle

    def _status(self, text, error=False):
        field = self.statusbar.GetFieldsCount() - 1
        if field:
            self.statusbar.SetStatusText(_t('ERROR') if error else '', 0)
        self.statusbar.SetStatusText(text, field)

    def _failure(self, ex, prefix='', write=False):
        networkError = isinstance(ex, (requests.exceptions.ConnectionError, requests.exceptions.Timeout, TimeoutError))
        uncertain = write and (networkError or getattr(ex, 'status_code', None) in (408, 504))
        if uncertain:
            msg = _message('结果未确认，请先刷新核对', 'Result unconfirmed. Refresh and verify before retrying.')
        elif networkError:
            msg = _t('Connection error, please check your internet connection')
        elif isinstance(ex, APIException):
            msg = 'HTTP {}: {}'.format(ex.status_code, ex.error or _t('Error'))
        else:
            msg = _message('请求失败，请重试', 'Request failed. Please retry.')
        pyfalog.error('ESI fitting request failed: {} {}', type(ex).__name__, getattr(ex, 'status_code', ''))
        self._status(prefix + msg, error=True)
        if isinstance(ex, APIException) and not uncertain:
            try:
                ESIExceptionHandler(ex)
            except APIException:
                pass  # Already shown in the status bar.


class EveFittings(_FittingFrame):

    def __init__(self, parent):
        super().__init__(
            parent, id=wx.ID_ANY, title=_t("Browse EVE Fittings"), pos=wx.DefaultPosition,
            size=wx.Size(750, 450), resizeable=True)

        self.mainFrame = parent
        mainSizer = wx.BoxSizer(wx.VERTICAL)

        characterSelectSizer = wx.BoxSizer(wx.HORIZONTAL)

        self.charChoice = wx.Choice(self, wx.ID_ANY, wx.DefaultPosition, wx.DefaultSize, [])
        characterSelectSizer.Add(self.charChoice, 1, wx.ALIGN_CENTER_VERTICAL | wx.ALL, 5)
        self.fetchBtn = wx.Button(self, wx.ID_ANY, _t("Fetch Fits"), wx.DefaultPosition, wx.DefaultSize, 5)
        characterSelectSizer.Add(self.fetchBtn, 0, wx.ALL, 5)
        self.stopBtn = wx.Button(self, label=_message('停止后续删除', 'Stop after current'))
        characterSelectSizer.Add(self.stopBtn, 0, wx.ALL, 5)
        mainSizer.Add(characterSelectSizer, 0, wx.EXPAND, 5)

        self.sl = wx.StaticLine(self, wx.ID_ANY, wx.DefaultPosition, wx.DefaultSize, wx.LI_HORIZONTAL)
        mainSizer.Add(self.sl, 0, wx.EXPAND | wx.ALL, 5)

        contentSizer = wx.BoxSizer(wx.HORIZONTAL)
        browserSizer = wx.BoxSizer(wx.VERTICAL)

        self.fitTree = FittingsTreeView(self)
        browserSizer.Add(self.fitTree, 1, wx.ALL | wx.EXPAND, 5)
        browserSizer.SetItemMinSize(0, 200, 0)
        contentSizer.Add(browserSizer, 0, wx.EXPAND, 0)
        fitSizer = wx.BoxSizer(wx.VERTICAL)

        self.fitView = FitView(self)
        fitSizer.Add(self.fitView, 1, wx.ALL | wx.EXPAND, 5)

        btnSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.importBtn = wx.Button(self, wx.ID_ANY, _t("Import to pyfa"), wx.DefaultPosition, wx.DefaultSize, 5)
        self.deleteBtn = wx.Button(self, wx.ID_ANY, _t("Delete from EVE"), wx.DefaultPosition, wx.DefaultSize, 5)
        self.deleteAllBtn = wx.Button(self, wx.ID_ANY, _t("Delete all from Eve"), wx.DefaultPosition, wx.DefaultSize, 5)
        btnSizer.Add(self.importBtn, 1, wx.ALL, 5)
        btnSizer.Add(self.deleteBtn, 1, wx.ALL, 5)
        btnSizer.Add(self.deleteAllBtn, 1, wx.ALL, 5)
        fitSizer.Add(btnSizer, 0, wx.EXPAND)

        contentSizer.Add(fitSizer, 1, wx.EXPAND, 0)
        mainSizer.Add(contentSizer, 1, wx.EXPAND, 5)

        self.fetchBtn.Bind(wx.EVT_BUTTON, self.fetchFittings)
        self.importBtn.Bind(wx.EVT_BUTTON, self.importFitting)
        self.deleteBtn.Bind(wx.EVT_BUTTON, self.deleteFitting)
        self.deleteAllBtn.Bind(wx.EVT_BUTTON, self.deleteAllFittings)

        self.stopBtn.Bind(wx.EVT_BUTTON, self._stopDeleting)

        self.statusbar = wx.StatusBar(self)
        self.statusbar.SetFieldsCount()
        self.SetStatusBar(self.statusbar)
        self._initRequests()

        self.SetSizer(mainSizer)
        self.Layout()
        self.SetMinSize(self.GetSize())

        self.Centre(wx.BOTH)

    def _clearSelection(self):
        self._deleteIDs = ()
        self._stop = False
        self._showFittings([])

    def _showFittings(self, fittings):
        self.fittings = fittings
        self.fitView.fitSelection = None
        self.fitView.update([])
        self.fitTree.populateSkillTree(fittings)

    def _syncControls(self):
        selected = bool(self.fitView.fitSelection)
        idle = not self._pending
        deleting = self._pending == 'delete'
        self.charChoice.Enable(not deleting)
        self.fetchBtn.Enable(idle and self.getActiveCharacter() is not None)
        self.importBtn.Enable(selected and not deleting)
        self.deleteBtn.Enable(idle and selected)
        self.deleteAllBtn.Enable(idle and bool(self.fittings))
        self.stopBtn.Enable(deleting and not self._stop and self._deleted + 1 < len(self._deleteIDs))

    def fetchFittings(self, event):
        if self._pending:
            return
        if self.getActiveCharacter() is None:
            self._status(_t('Need at least one ESI character to fetch'))
            return
        self._status(_t('Fetching fits, please wait...'))
        self._submit('get', None, self._fetched)

    def _fetched(self, fittings):
        # A malformed response must not replace the list or become a delete target.
        if not isinstance(fittings, list) or any(
                not isinstance(fit, dict) or type(fit.get('fitting_id')) is not int
                or type(fit.get('ship_type_id')) is not int or not isinstance(fit.get('name'), str)
                or not isinstance(fit.get('items'), list) for fit in fittings):
            self._failure(ValueError('Invalid fittings response'))
            return
        self._showFittings(fittings)
        self._status('{}: {}'.format(_t('Fittings'), len(fittings)))

    def importFitting(self, event):
        selection = self.fitView.fitSelection
        if not selection or self._pending == 'delete':
            return
        data = self.fitTree.fittingsTreeCtrl.GetItemData(selection)
        sPort = Port.getInstance()
        import_type, fits = sPort.importFitFromBuffer(data)
        self.mainFrame._openAfterImport(fits)

    def deleteFitting(self, event):
        selection = self.fitView.fitSelection
        if self._pending or not selection:
            return
        data = json.loads(self.fitTree.fittingsTreeCtrl.GetItemData(selection))
        question = _t('Do you really want to delete {} ({}) from EVE?').format(
            data['name'], getItem(data['ship_type_id']).name)
        self._confirmDelete((data['fitting_id'],), question)

    def deleteAllFittings(self, event):
        if self._pending or not self.fittings:
            return
        ids = tuple(dict.fromkeys(fit['fitting_id'] for fit in self.fittings))
        question = _message('确认从 EVE 删除 {} 的全部 {} 个装配？',
                            'Delete all fittings for {} from EVE ({} total)?').format(
                                self.charChoice.GetStringSelection(), len(ids))
        self._confirmDelete(ids, question)

    def _confirmDelete(self, ids, question):
        generation = self._generation
        charID = self.getActiveCharacter()
        if charID is None:
            return
        with wx.MessageDialog(self, question, _t('Confirm Delete'),
                              wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION) as dlg:
            if dlg.ShowModal() != wx.ID_YES:
                return
        # ShowModal runs a nested event loop: the account may have changed.
        if generation != self._generation or charID != self.getActiveCharacter():
            return
        self._deleteIDs = ids
        self._deleted = 0
        self._stop = False
        self._deleteNext()

    def _deleteNext(self):
        self._status('{}: {}/{}…'.format(_t('Delete from EVE'), self._deleted + 1, len(self._deleteIDs)))
        self._submit('delete', self._deleteIDs[self._deleted], self._deleteSuccess, self._finishDeleting)

    def _stopDeleting(self, event):
        if self._pending == 'delete':
            # Do not suppress the in-flight response: it counts towards the summary.
            self._stop = True
            self._status(_message('正在等待当前删除结果，后续已停止', 'Stopping after the current deletion…'))
            self._syncControls()

    def _deleteSuccess(self, result):
        self._deleted += 1
        if self._stop or self._deleted == len(self._deleteIDs):
            self._finishDeleting()
        else:
            self._deleteNext()

    def _finishDeleting(self, ex=None):
        failed = int(ex is not None)
        remaining = len(self._deleteIDs) - self._deleted - failed
        deleted = set(self._deleteIDs[:self._deleted])
        self._deleteIDs = ()
        if deleted:
            self._showFittings([fit for fit in self.fittings if fit['fitting_id'] not in deleted])
        summary = _message('删除成功 {}，失败 {}，未执行 {}', 'Deleted: {}, failed: {}, not attempted: {}').format(
            self._deleted, failed, remaining)
        if ex is not None:
            self._failure(ex, summary + ' — ', write=True)
        else:
            self._status(summary)


class ESIExceptionHandler:
    # todo: make this a generate excetpion handler for all calls
    def __init__(self, ex):
        # raise ex
        error = ex.error
        if error is None:
            # 响应体里没有可读错误文本：5xx 的网关响应常见。按状态码给一句人话，
            # 不要往上抛 —— 抛给全局错误处理器用户只会看到崩溃窗口。
            pyfalog.error("ESI error without readable body: HTTP {} {}".format(ex.status_code, ex.url))
            if ex.status_code >= 500:
                with wx.MessageDialog(
                        gui.mainFrame.MainFrame.getInstance(),
                        "HTTP {}\n\n".format(ex.status_code)
                        + _t("The EVE server rejected the request or is having problems. "
                             "Please try again in a moment."),
                        _t("Server Error"),
                        wx.OK | wx.ICON_ERROR
                ) as dlg:
                    dlg.ShowModal()
                return
            raise ex

        if error.startswith('Token is not valid') \
                or error == 'invalid_token' \
                or error == 'invalid_grant':  # todo: this seems messy, figure out a better response
            pyfalog.error(ex)
            with wx.MessageDialog(
                gui.mainFrame.MainFrame.getInstance(),
                _t("There was an error validating characters' SSO token. Please try "
                "logging into the character again to reset the token."),
                _t("Invalid Token"),
                wx.OK | wx.ICON_ERROR | wx.CANCEL
            ) as dlg:
                dlg.SetOKLabel("Manage ESI Characters")
                ret = dlg.ShowModal()
                if ret == wx.ID_OK:
                    SsoCharacterMgmt.openOne(parent=gui.mainFrame.MainFrame.getInstance())
                    # todo: spawn manage esi characters
                    pass
        elif error.startswith('Timeout contacting'):
            pyfalog.error(ex)
            with wx.MessageDialog(
                    gui.mainFrame.MainFrame.getInstance(),
                    "HTTP %s: %s\n\n" % (ex.status_code, error)
                    + _t("The server took too long to response. Please try again in a moment."),
                    _t("Timeout"),
                    wx.OK | wx.ICON_ERROR
            ) as dlg:
                dlg.ShowModal()
        elif ex.status_code >= 500:
            # 5xx / 520 属于「服务端拒绝了这单数据」而不是 pyfa 崩了，弹窗说清楚。
            # 之前走 else: raise ex，用户只看到一个异常窗口。
            pyfalog.error(ex)
            with wx.MessageDialog(
                    gui.mainFrame.MainFrame.getInstance(),
                    "HTTP %s: %s\n\n" % (ex.status_code, error)
                    + _t("The EVE server rejected this fitting. This usually means an item or "
                         "slot it could not accept. Check the log for details."),
                    _t("Server Error"),
                    wx.OK | wx.ICON_ERROR
            ) as dlg:
                dlg.ShowModal()
        else:
            # We don't know how to handle the error, raise it for the global error handler to pick it up
            raise ex


class ExportToEve(_FittingFrame):

    def __init__(self, parent):
        super().__init__(
            parent, id=wx.ID_ANY, title=_t("Export fit to EVE"), pos=wx.DefaultPosition,
            size=wx.Size(400, 175) if "wxGTK" in wx.PlatformInfo else wx.Size(350, 145), resizeable=True)

        self.mainFrame = parent

        mainSizer = wx.BoxSizer(wx.VERTICAL)
        hSizer = wx.BoxSizer(wx.HORIZONTAL)

        self.charChoice = wx.Choice(self, wx.ID_ANY, wx.DefaultPosition, wx.DefaultSize, [])
        hSizer.Add(self.charChoice, 1, wx.ALIGN_CENTER_VERTICAL | wx.ALL, 5)

        self.exportBtn = wx.Button(self, wx.ID_ANY, _t("Export Fit"), wx.DefaultPosition, wx.DefaultSize, 5)
        hSizer.Add(self.exportBtn, 0, wx.ALL, 5)

        mainSizer.Add(hSizer, 0, wx.EXPAND, 5)

        self.exportChargesCb = wx.CheckBox(self, wx.ID_ANY, _t('Export Loaded Charges'), wx.DefaultPosition, wx.DefaultSize, 0)
        self.exportChargesCb.SetValue(EsiSettings.getInstance().get('exportCharges'))
        self.exportChargesCb.Bind(wx.EVT_CHECKBOX, self.OnChargeExportChange)
        mainSizer.Add(self.exportChargesCb, 0, 0, 5)

        self.exportImplantsCb = wx.CheckBox(self, wx.ID_ANY, _t('Export Implants'), wx.DefaultPosition, wx.DefaultSize, 0)
        self.exportImplantsCb.SetValue(EsiSettings.getInstance().get('exportImplants'))
        self.exportImplantsCb.Bind(wx.EVT_CHECKBOX, self.OnImplantsExportChange)
        mainSizer.Add(self.exportImplantsCb, 0, 0, 5)

        self.exportBoostersCb = wx.CheckBox(self, wx.ID_ANY, _t('Export Boosters'), wx.DefaultPosition, wx.DefaultSize, 0)
        self.exportBoostersCb.SetValue(EsiSettings.getInstance().get('exportBoosters'))
        self.exportBoostersCb.Bind(wx.EVT_CHECKBOX, self.OnBoostersExportChange)
        mainSizer.Add(self.exportBoostersCb, 0, 0, 5)

        self.exportBtn.Bind(wx.EVT_BUTTON, self.exportFitting)

        self.statusbar = wx.StatusBar(self)
        self.statusbar.SetFieldsCount(2)
        self.statusbar.SetStatusWidths([100, -1])

        self._initRequests()

        self.SetSizer(mainSizer)
        self.SetStatusBar(self.statusbar)
        self.Layout()
        self.SetMinSize(self.GetSize())

        self.Center(wx.BOTH)

    def OnChargeExportChange(self, event):
        EsiSettings.getInstance().set('exportCharges', self.exportChargesCb.GetValue())
        event.Skip()

    def OnImplantsExportChange(self, event):
        EsiSettings.getInstance().set('exportImplants', self.exportImplantsCb.GetValue())
        event.Skip()

    def OnBoostersExportChange(self, event):
        EsiSettings.getInstance().set('exportBoosters', self.exportBoostersCb.GetValue())
        event.Skip()

    def _syncControls(self):
        self.exportBtn.Enable(not self._pending and self.getActiveCharacter() is not None)
        self.charChoice.Enable(not self._pending)

    def exportFitting(self, event):
        if self._pending:
            return
        fitID = self.mainFrame.getActiveFit()
        if fitID is None:
            self._status(_t('Please select an active fitting in the main window'))
            return
        if self.getActiveCharacter() is None:
            self._status(_t('Need at least one ESI character to export'))
            return
        # Keep ORM access and serialization here; only the completed JSON is submitted.
        try:
            data = Port.getInstance().exportESI(
                Fit.getInstance().getFit(fitID), self.exportChargesCb.GetValue(),
                self.exportImplantsCb.GetValue(), self.exportBoostersCb.GetValue())
        except ESIExportException as ex:
            self._status(str(ex) or _t('Failed to generate export data'), error=True)
            return
        self._status(_t('Sending request and awaiting response'))
        self._submit('post', data, self._exported, lambda ex: self._failure(ex, write=True))

    def _exported(self, response):
        try:
            response.raise_for_status()
        except requests.exceptions.HTTPError as ex:
            self._failure(ex, write=True)
        else:
            self._status(response.reason or _message('已导出', 'Exported'))


class SsoCharacterMgmt(AuxiliaryFrame):

    def __init__(self, parent):
        super().__init__(
            parent, id=wx.ID_ANY, title=_t("SSO Character Management"), pos=wx.DefaultPosition,
            size=wx.Size(550, 250), resizeable=True)
        self.mainFrame = parent
        mainSizer = wx.BoxSizer(wx.HORIZONTAL)

        self.lcCharacters = wx.ListCtrl(self, wx.ID_ANY, wx.DefaultPosition, wx.DefaultSize, wx.LC_REPORT)

        self.lcCharacters.InsertColumn(0, heading=_t('Character'))
        self.lcCharacters.InsertColumn(1, heading=_t('Character ID'))
        self.lcCharacters.InsertColumn(2, heading=_t('Server'))

        self.popCharList()

        mainSizer.Add(self.lcCharacters, 1, wx.ALL | wx.EXPAND, 5)

        btnSizer = wx.BoxSizer(wx.VERTICAL)

        self.addBtn = wx.Button(self, wx.ID_ANY, _t("Add Character"), wx.DefaultPosition, wx.DefaultSize, 0)
        btnSizer.Add(self.addBtn, 0, wx.ALL | wx.EXPAND, 5)

        self.deleteBtn = wx.Button(self, wx.ID_ANY, _t("Remove Character"), wx.DefaultPosition, wx.DefaultSize, 0)
        btnSizer.Add(self.deleteBtn, 0, wx.ALL | wx.EXPAND, 5)

        mainSizer.Add(btnSizer, 0, wx.EXPAND, 5)

        self.addBtn.Bind(wx.EVT_BUTTON, self.addChar)
        self.deleteBtn.Bind(wx.EVT_BUTTON, self.delChar)

        self.mainFrame.Bind(GE.EVT_SSO_LOGIN, self.ssoLogin)
        self.Bind(wx.EVT_CLOSE, self.OnClose)
        self.Bind(wx.EVT_CHAR_HOOK, self.kbEvent)

        self.SetSizer(mainSizer)
        self.Layout()
        self.SetMinSize(self.GetSize())

        self.Centre(wx.BOTH)

    def ssoLogin(self, event):
        self.popCharList()
        sChar = Character.getInstance()
        # Update existing pyfa character, if it doesn't exist - create new
        char = sChar.getCharacter(event.character.characterName)
        if char is None:
            char = sChar.new(event.character.characterName)
        sChar.setSsoCharacter(char.ID, event.character.ID)
        sChar.apiFetch(char.ID, APIView.fetchCallback)
        wx.PostEvent(self.mainFrame, GE.CharListUpdated())
        event.Skip()

    def kbEvent(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE and event.GetModifiers() == wx.MOD_NONE:
            self.Close()
            return
        event.Skip()

    def OnClose(self, event):
        self.mainFrame.Unbind(GE.EVT_SSO_LOGIN, handler=self.ssoLogin)
        event.Skip()

    def popCharList(self):
        sEsi = Esi.getInstance()
        chars = sEsi.getSsoCharacters()

        self.lcCharacters.DeleteAllItems()

        for index, char in enumerate(chars):
            self.lcCharacters.InsertItem(index, char.characterName)
            self.lcCharacters.SetItem(index, 1, str(char.characterID))
            self.lcCharacters.SetItemData(index, char.ID)
            self.lcCharacters.SetItem(index, 2, char.server or "<unknown>")

        self.lcCharacters.SetColumnWidth(0, wx.LIST_AUTOSIZE)
        self.lcCharacters.SetColumnWidth(1, wx.LIST_AUTOSIZE)
        self.lcCharacters.SetColumnWidth(2, wx.LIST_AUTOSIZE)

    def addChar(self, event):
        try:
            sEsi = Esi.getInstance()
            sEsi.login()
        except (KeyboardInterrupt, SystemExit):
            raise

    def delChar(self, event):
        item = self.lcCharacters.GetFirstSelected()
        if item > -1:
            charID = self.lcCharacters.GetItemData(item)
            sEsi = Esi.getInstance()
            sEsi.delSsoCharacter(charID)
            self.popCharList()


class FittingsTreeView(wx.Panel):
    def __init__(self, parent):
        wx.Panel.__init__(self, parent, id=wx.ID_ANY)
        self.parent = parent
        pmainSizer = wx.BoxSizer(wx.VERTICAL)

        tree = self.fittingsTreeCtrl = wx.TreeCtrl(self, wx.ID_ANY, style=wx.TR_DEFAULT_STYLE | wx.TR_HIDE_ROOT)
        pmainSizer.Add(tree, 1, wx.EXPAND | wx.ALL, 0)

        self.root = tree.AddRoot("Fits")
        self.Bind(wx.EVT_TREE_SEL_CHANGED, self.displayFit)

        self.SetSizer(pmainSizer)

        self.Layout()

    def populateSkillTree(self, data):
        root = self.root
        tree = self.fittingsTreeCtrl
        ships = {}
        grouped = {}
        for fit in data:
            typeID = fit['ship_type_id']
            if typeID not in ships:
                ships[typeID] = getItem(typeID)
            ship = ships[typeID]
            if ship is None:
                pyfalog.debug('Cannot find ship type id: {}'.format(fit['ship_type_id']))
                continue
            grouped.setdefault(ship.name, []).append(fit)

        tree.Freeze()
        try:
            tree.DeleteChildren(root)
            for name, fits in grouped.items():
                shipID = tree.AppendItem(root, name)
                for fit in fits:
                    fitId = tree.AppendItem(shipID, fit['name'])
                    tree.SetItemData(fitId, json.dumps(fit))
            if len(grouped) > 1:
                tree.SortChildren(root)
        finally:
            tree.Thaw()

    def displayFit(self, event):
        selection = self.fittingsTreeCtrl.GetSelection()
        data = self.fittingsTreeCtrl.GetItemData(selection) if selection.IsOk() else None

        if data is None:
            self.parent.fitView.fitSelection = None
            self.parent.fitView.update([])
            self.parent._syncControls()
            event.Skip()
            return

        fit = json.loads(data)
        list = []

        for item in fit['items']:
            try:
                cargo = Cargo(getItem(item['type_id']))
                cargo.amount = item['quantity']
                list.append(cargo)
            except (KeyboardInterrupt, SystemExit):
                raise
            except Exception as e:
                pyfalog.critical("Exception caught in displayFit")
                pyfalog.critical(e)

        self.parent.fitView.fitSelection = selection
        self.parent.fitView.update(list)
        self.parent._syncControls()


class FitView(Display):
    DEFAULT_COLS = ["Base Icon",
                    "Base Name"]

    def __init__(self, parent):
        Display.__init__(self, parent, style=wx.LC_SINGLE_SEL)
        self.fitSelection = None
