import base64
import json
import webbrowser
from threading import Event
from urllib.parse import parse_qs, urlsplit

import wx
import config
from service.esiAccess import APIException, GenericSsoError
from service.network import AccessDisabled, Network, check_access, submit_job

_t = wx.GetTranslation


class SsoLogin(wx.Dialog):

    def __init__(self, service, client, start_local_server=True):
        self.mainFrame = service.mainFrame
        self.service = service
        self.client = client
        server = client.server_base
        super().__init__(
                self.mainFrame, id=wx.ID_ANY, title=_t("SSO Login"), style=wx.DEFAULT_DIALOG_STYLE,
                size=wx.Size(450, 240) if "wxGTK" in wx.PlatformInfo else wx.Size(400, 240))

        bSizer1 = wx.BoxSizer(wx.VERTICAL)

        if start_local_server:
            text = wx.StaticText(self, wx.ID_ANY, _t("Waiting for character login through EVE Single Sign-On."))
            bSizer1.Add(text, 0, wx.ALL | wx.EXPAND, 10)
            bSizer1.Add(wx.StaticLine(self, wx.ID_ANY), 0, wx.EXPAND, 15)
            text = wx.StaticText(self, wx.ID_ANY, _t("If auto-login fails, copy and paste the token provided by pyfa.io"))
            bSizer1.Add(text, 0, wx.ALL | wx.EXPAND, 10)
        elif server.name == "Serenity":
            text = wx.StaticText(self, wx.ID_ANY, _t("Please copy and paste the url when your authorization is completed"))
            bSizer1.Add(text, 0, wx.ALL | wx.EXPAND, 10)

        else:
            text = wx.StaticText(self, wx.ID_ANY, _t("Please copy and paste the token provided by pyfa.io"))
            bSizer1.Add(text, 0, wx.ALL | wx.EXPAND, 10)

        self.ssoInfoCtrl = wx.TextCtrl(self, wx.ID_ANY, wx.EmptyString, wx.DefaultPosition, (-1, -1), style=wx.TE_MULTILINE)
        self.ssoInfoCtrl.SetFont(wx.Font(8, wx.FONTFAMILY_TELETYPE, wx.NORMAL, wx.NORMAL))
        self.ssoInfoCtrl.Layout()
        self.ssoInfoCtrl.Bind(wx.EVT_TEXT, self.OnTextEnter)

        bSizer1.Add(self.ssoInfoCtrl, 1, wx.LEFT | wx.RIGHT | wx.EXPAND, 10)

        bSizer3 = wx.BoxSizer(wx.VERTICAL)
        bSizer3.Add(wx.StaticLine(self, wx.ID_ANY), 0, wx.BOTTOM | wx.EXPAND, 10)

        bSizer3.Add(self.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND)
        bSizer1.Add(bSizer3, 0, wx.ALL | wx.EXPAND, 10)

        self.SetSizer(bSizer1)
        self.Center()
        self.closed = Event()
        self.exchanging = False
        self.timer = None
        self.okBtn = self.FindWindow(wx.ID_OK)
        self.okBtn.Disable()
        self.ssoInfoCtrl.Disable()
        self.Bind(wx.EVT_BUTTON, self.OnSubmit, id=wx.ID_OK)
        wx.CallAfter(self.prepare, start_local_server)

    def active(self):
        return not self.closed.is_set() and self and self.IsModal() and self.service.server_base == self.client.server_base

    def prepare(self, auto):
        if not self.active():
            return
        client = self.client
        validate = self.service.validateCallback

        def received(message):
            # The local HTTP handler never uses the database or any window methods.
            code = validate(message, getattr(client, 'state', None))
            wx.CallAfter(self.exchange, code)

        try:
            check_access(Network.EVE)
            redirect = self.service.startServer(0, received) if auto else None
        except Exception as exc:
            self.OnError(exc)
            return
        submit_job(lambda: client.get_login_uri(redirect), self.openBrowser, self.OnError)

    def openBrowser(self, uri, logout=True):
        if not self.active() or self.exchanging:
            return
        logoff = logout and self.client.server_name == 'Serenity'
        closed = self.closed

        def launch():
            check_access(Network.EVE)
            if not closed.is_set():
                webbrowser.open(config.SSO_LOGOFF_SERENITY if logoff else uri)

        def opened(_):
            if not self.active() or self.exchanging:
                return
            if logoff:
                self.timer = wx.CallLater(1000, self.openBrowser, uri, False)
                return
            self.ssoInfoCtrl.Enable()
            self.ssoInfoCtrl.SetFocus()

        submit_job(launch, opened, self.OnError)

    def OnTextEnter(self, event):
        self.okBtn.Enable(not self.exchanging and bool(event.String.strip()))
        event.Skip()

    def OnSubmit(self, event):
        text = self.ssoInfoCtrl.Value.strip()
        try:
            if self.client.server_name == 'Serenity':
                parts = urlsplit(text)
                code = parse_qs(parts.query or parts.fragment or text)['code'][0]
            else:
                code = self.service.validateCallback(json.loads(base64.b64decode(text)), self.client.state)
        except (ValueError, KeyError, TypeError, GenericSsoError):
            wx.MessageBox(_t('Invalid login response.'), _t('SSO Error'), wx.OK | wx.ICON_ERROR, self)
            return
        self.exchange(code)

    def exchange(self, code):
        if not self.active() or self.exchanging:
            return
        self.exchanging = True
        self.okBtn.Disable()
        self.ssoInfoCtrl.Disable()
        client = self.client
        submit_job(lambda: client.auth(code), self.OnLogin, self.OnError)

    def OnLogin(self, result):
        if not self.active():
            return
        try:
            self.service.saveLogin(self.client.server_base, result)
        except Exception as exc:
            self.OnError(exc)
            return
        self.EndModal(wx.ID_OK)

    def OnError(self, exc):
        if not self.active():
            return
        # Transport exception messages may contain private URLs or proxy credentials.
        message = str(exc) if isinstance(exc, (GenericSsoError, AccessDisabled)) else type(exc).__name__
        if isinstance(exc, APIException):
            message = 'HTTP {}'.format(exc.status_code)
        wx.MessageBox(message, _t('SSO Error'), wx.OK | wx.ICON_ERROR, self)
        if self.active():
            self.EndModal(wx.ID_CANCEL)

    def stop(self):
        self.closed.set()
        if self.timer:
            self.timer.Stop()
        self.service.stopServer()
