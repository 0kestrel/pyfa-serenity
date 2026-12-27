import base64
import json
import threading
from typing import NamedTuple

import wx
from logbook import Logger

import config
import eos.db
from eos.saveddata.ssocharacter import SsoCharacter
import gui.globalEvents as GE
from service.const import EsiLoginMethod
from service.esiAccess import EsiAccess, GenericSsoError
from service.network import Network, check_access, submit_job
from service.server import StoppableHTTPServer, AuthHandler

pyfalog = Logger(__name__)


class _Credentials(NamedTuple):
    server: str
    characterID: int
    accessToken: str


class RequestHandle:
    """Cancel queued work and UI delivery, not a write already sent to ESI."""
    def __init__(self):
        self.cancelled = threading.Event()

    def cancel(self):
        self.cancelled.set()

    def check(self):
        if self.cancelled.is_set():
            raise GenericSsoError('Request cancelled.')


class Esi(EsiAccess):
    _instance = None

    @classmethod
    def getInstance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__()
        self._refreshing = {}
        self._generation = 0
        self._auth_versions = {}
        self.fittings_deleted = set()
        self.httpd = None
        from gui.mainFrame import MainFrame
        self.mainFrame = MainFrame.getInstance()

    def selectServer(self, server):
        if server != self.server_base:
            self.init(server)
            self._generation += 1
            self.stopServer()

    def _invalidate(self, char_id):
        self._auth_versions[char_id] = self._auth_versions.get(char_id, 0) + 1

    def delSsoCharacter(self, id):
        char = self.getSsoCharacter(id)
        if not char:
            return
        self._invalidate(id)
        for linked in list(char.characters):
            linked._Character__ssoCharacters.remove(char)
        eos.db.remove(char)
        wx.PostEvent(self.mainFrame, GE.SsoLogout(charID=id))

    def getSsoCharacters(self):
        return eos.db.getSsoCharacters(config.getClientSecret())

    def getSsoCharacter(self, id, server=None):
        return eos.db.getSsoCharacter(id, config.getClientSecret(), server)

    def _authorize(self, char_id, ready, failed):
        """Main-thread fan-out. Never block a worker waiting for another refresh."""
        try:
            check_access(Network.EVE)
            char = self.getSsoCharacter(char_id)
            if not char:
                raise GenericSsoError('Character is no longer linked.')
            server = config.supported_servers[char.server]
            credentials = _Credentials(char.server, char.characterID, char.accessToken)
            expired = char.is_token_expired() or not char.accessToken
            encrypted = char.refreshToken
        except Exception as exc:
            wx.CallAfter(failed, exc)
            return
        if not expired:
            ready(credentials)
            return

        version = self._auth_versions.get(char_id, 0)
        key = (server.name, char_id, version)
        if key in self._refreshing:
            self._refreshing[key].append((ready, failed))
            return
        self._refreshing[key] = [(ready, failed)]
        client = EsiAccess(server, self._documents)

        def complete(response=None, error=None):
            callbacks = self._refreshing.pop(key)
            if not self.mainFrame:
                return
            if error is None:
                try:
                    current = self.getSsoCharacter(char_id)
                    if (not current or current.server != server.name or current.characterID != credentials.characterID
                            or version != self._auth_versions.get(char_id, 0) or current.refreshToken != encrypted):
                        raise GenericSsoError('Character authorization changed.')
                    # A rotated refresh token must be saved even if the originating window closed.
                    self.update_token(current, response)
                    eos.db.save(current)
                    updated = credentials._replace(accessToken=current.accessToken)
                except Exception as exc:
                    error = exc
            for success, failure in callbacks:
                # An error dialog or destroyed window must not interrupt the other waiters.
                if error is None:
                    wx.CallAfter(success, updated)
                else:
                    wx.CallAfter(failure, error)

        submit_job(lambda: client.refresh_token(encrypted), complete, lambda exc: complete(error=exc))

    def _submit(self, char_id, work, success, failure, handle):
        generation = self._generation
        version = self._auth_versions.get(char_id, 0)

        def check_current():
            handle.check()
            if generation != self._generation or version != self._auth_versions.get(char_id, 0):
                raise GenericSsoError('Server or character authorization changed.')

        def failed(error):
            if not handle.cancelled.is_set():
                failure(error)

        def authorized(credentials):
            def run():
                check_current()
                return work(credentials)

            def done(result):
                try:
                    check_current()
                except GenericSsoError as exc:
                    failed(exc)
                    return
                success(result)

            if not handle.cancelled.is_set():
                submit_job(run, done, failed)

        self._authorize(char_id, authorized, failed)
        return handle

    def submitFitting(self, action, char_id, payload, on_success, on_error):
        handle = RequestHandle()

        def work(char):
            key = (char.server, char.characterID)
            if action == 'get':
                result = self.getFittings(char).json()
            elif action == 'post':
                result = self.postFitting(char, payload)
            elif action == 'delete':
                self.delFitting(char, payload)
                result = None
            else:
                raise ValueError('Unknown fitting action')
            return key, result

        def done(response):
            key, result = response
            if action == 'delete':
                self.fittings_deleted.add((*key, payload))
            elif action == 'get':
                try:
                    result = [row for row in result if (*key, row['fitting_id']) not in self.fittings_deleted]
                except (KeyError, TypeError) as exc:
                    on_error(exc)
                    return
            on_success(result)

        return self._submit(char_id, work, done, on_error, handle)

    def submitSkills(self, char_id, on_success, on_error, handle):
        def work(char):
            skills = self.getSkills(char).json()['skills']
            handle.check()
            status = self.getSecStatus(char).json()['security_status']
            if not isinstance(skills, list) or type(status) not in (float, int) or not -10 <= status <= 10:
                raise ValueError('Invalid character data')
            rows = []
            for skill in skills:
                item, level = skill['skill_id'], skill['trained_skill_level']
                if type(item) is not int or item <= 0 or type(level) is not int or not 0 <= level <= 5:
                    raise ValueError('Invalid skill data')
                rows.append({'typeID': item, 'level': level})
            return rows, status

        return self._submit(char_id, work, on_success, on_error, handle)

    def login(self):
        from gui.ssoLogin import SsoLogin
        server = self.server_base
        auto = self.settings.get('loginMode') == EsiLoginMethod.SERVER and server.supports_auto_login
        # A login attempt owns its PKCE verifier and state, separate from other requests.
        with SsoLogin(self, EsiAccess(server, self._documents), auto) as dlg:
            try:
                dlg.ShowModal()
            finally:
                dlg.stop()

    def stopServer(self):
        if self.httpd:
            self.httpd.stop()
            self.httpd = None

    def startServer(self, port, callback):
        self.stopServer()
        self.httpd = StoppableHTTPServer(('127.0.0.1', port), AuthHandler)
        threading.Thread(target=self.httpd.serve, args=(callback,), name='SsoCallbackServer', daemon=True).start()
        return 'http://localhost:{}'.format(self.httpd.server_port)

    @staticmethod
    def validateCallback(message, expected_state):
        try:
            state = json.loads(base64.b64decode(message['state']))['state']
            code = message['code']
        except (ValueError, KeyError, TypeError):
            raise GenericSsoError('Could not decode login response.') from None
        if not expected_state or state != expected_state or not isinstance(code, str) or not code:
            raise GenericSsoError('OAUTH State Mismatch or missing authorization code.')
        return code

    def saveLogin(self, server, result):
        if server != self.server_base:
            raise GenericSsoError('SSO server changed.')
        tokens, data = result
        sub = data['sub'].split(':')
        if len(sub) != 3 or not sub[-1].isdigit():
            raise GenericSsoError('Invalid JWT subject.')
        cid = int(sub[-1])
        # The generic name lookup cache does not include the server in its key.
        current = next((c for c in self.getSsoCharacters()
                        if c.server == server.name and int(c.characterID) == cid), None)
        if current is None:
            current = SsoCharacter(cid, data['name'], config.getClientSecret(), server.name)
        self.update_token(current, tokens)
        current.characterName = data['name']
        eos.db.save(current)
        self._invalidate(current.ID)
        wx.PostEvent(self.mainFrame, GE.SsoLogin(character=current))

    @classmethod
    def startTokenValidation(cls):
        if not Network.is_enabled(Network.EVE):
            return
        for char in eos.db.getSsoCharacters(config.getClientSecret()):
            if char.is_token_expired():
                cls.getInstance()._authorize(char.ID, lambda _: None, lambda exc: pyfalog.warn(
                    'ESI token refresh failed: {}', type(exc).__name__))
