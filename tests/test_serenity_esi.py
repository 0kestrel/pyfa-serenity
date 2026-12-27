"""Offline ESI regressions. No wx app, existing profile, real HTTP or OAuth required."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Barrier, Event, get_ident
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch
from urllib.parse import parse_qs, urlsplit

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
import eos.config

# Do not initialize the saved-data engine against a user's profile during test discovery.
with patch.object(eos.config, 'saveddata_connectionstring', 'sqlite:///:memory:'):
    import eos.db
    from service import esi, esiAccess, network
    from service.character import Character
    from gui.ssoLogin import SsoLogin


class OfflineEsi(unittest.TestCase):
    def setUp(self):
        self.settings = dict(server='Serenity', clientID='', enforceJwtExpiration=True, loginMode=0)
        self.patch(esiAccess.EsiSettings, 'getInstance', return_value=self.settings)
        self.enabled = self.patch(network.Network, 'is_enabled', return_value=True)
        self.request = self.patch(esiAccess, 'request_http', side_effect=AssertionError('Unexpected HTTP'))
        self.patch(esi.wx, 'CallAfter', side_effect=lambda fn, *args: fn(*args))
        self.patch(esi.wx, 'PostEvent')
        self.jobs = []
        self.patch(esi, 'submit_job', side_effect=lambda *job: self.jobs.append(job))
        self.patch(sys.modules['gui.ssoLogin'], 'submit_job', side_effect=lambda *job: self.jobs.append(job))
        with patch.dict(sys.modules, {'gui.mainFrame': MagicMock()}):
            self.client = esi.Esi()
        self.patch(esi.Esi, '_instance', new=self.client)
        self.s = config.supported_servers['Serenity']
        self.t = config.supported_servers['Tranquility']
        self.chars = {i: SimpleNamespace(ID=i, characterID=12, server=server.name,
                                        accessToken=f'access{i}', refreshToken=b'old',
                                        is_token_expired=Mock(return_value=False))
                      for i, server in enumerate((self.s, self.t), 1)}
        self.patch(self.client, 'getSsoCharacter', side_effect=self.chars.get)
        self.save = self.patch(eos.db, 'save')
        self.cipher = self.patch(config, 'cipher', create=True)
        self.cipher.decrypt.return_value = b'refresh'
        self.cipher.encrypt.return_value = b'rotated'
        self.success, self.errors = [], []
        self.pool = ThreadPoolExecutor(4)
        self.addCleanup(self.pool.shutdown)

    def patch(self, obj, name, **kwargs):
        p = patch.object(obj, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    @staticmethod
    def response(body, status=200):
        return SimpleNamespace(status_code=status, json=Mock(return_value=body), headers={}, url='https://example.invalid')

    def run_next(self):
        work, success, failed = self.jobs.pop(0)
        try:
            result = self.pool.submit(work).result(timeout=5)
        except Exception as exc:
            failed(exc)
        else:
            success(result)

    def fitting(self, char_id=1, action='get', payload=None):
        return self.client.submitFitting(action, char_id, payload, self.success.append, self.errors.append)

    def test_lazy_init_switch_and_headers(self):
        self.client.selectServer(self.t)
        self.request.assert_not_called()
        self.request.side_effect = [self.response([]), self.response([]), self.response({})]
        self.fitting(1)
        self.fitting(2)
        self.run_next()
        self.run_next()
        self.client.getDynamicItem(1, 2)
        first, second, public = self.request.call_args_list
        self.assertIn(self.s.esi, first.args[1])
        self.assertIn(self.t.esi, second.args[1])
        self.assertEqual(first.kwargs['headers']['Authorization'], 'Bearer access1')
        self.assertEqual(second.kwargs['headers']['Authorization'], 'Bearer access2')
        self.assertNotIn('Authorization', public.kwargs['headers'])
        self.assertEqual(self.success, [[], []])

    def test_document_coalescing_and_isolation(self):
        def load(url):
            if url.endswith('/keys'):
                return {'keys': [{'alg': 'RS256'}]}
            return {'token_endpoint': url + '/token', 'jwks_uri': url + '/keys', 'authorization_endpoint': url + '/auth'}

        loader = self.patch(self.client._documents, '_load', side_effect=load)
        barrier = Barrier(4)

        def login(_):
            client = esiAccess.EsiAccess(self.s, self.client._documents)
            barrier.wait(timeout=3)
            return client.jwks

        self.assertEqual(len(list(self.pool.map(login, range(4)))), 4)
        self.assertEqual(loader.call_count, 2)
        self.client.selectServer(self.t)
        uri = self.client.get_login_uri('http://localhost:1234')
        self.assertIn(self.t.sso, uri)
        self.assertEqual(loader.call_count, 3)  # Authorize does not fetch signing keys.
        params = parse_qs(urlsplit(uri).query)
        self.assertEqual(params['code_challenge_method'], ['S256'])
        message = dict(state=params['state'][0], code='code')
        self.assertEqual(self.client.validateCallback(message, self.client.state), 'code')
        with self.assertRaises(esi.GenericSsoError):
            self.client.validateCallback(message, 'unrelated')
        self.enabled.return_value = False
        with self.assertRaises(network.AccessDisabled):
            self.client.get_login_uri()
        self.request.assert_not_called()

    def test_disabled_no_network_or_refresh(self):
        self.enabled.return_value = False
        self.chars[1].is_token_expired.return_value = True
        esi.Esi.startTokenValidation()
        self.fitting()
        self.assertIsInstance(self.errors[0], network.AccessDisabled)
        self.assertFalse(self.jobs)
        self.request.assert_not_called()

    def test_same_character_single_refresh_and_main_thread_save(self):
        main = get_ident()
        char = self.chars[2]
        char.is_token_expired.return_value = True
        self.patch(self.client._documents, '_load', return_value={'token_endpoint': 'https://example.invalid/token'})
        self.save.side_effect = lambda _: self.assertEqual(get_ident(), main)
        self.request.side_effect = [self.response(dict(access_token='fresh', refresh_token='new', expires_in=900)),
                                    self.response([]), self.response([])]
        self.fitting(2)
        self.fitting(2)
        self.assertEqual(len(self.jobs), 1)
        self.run_next()
        self.assertEqual(char.refreshToken, b'rotated')
        self.save.assert_called_once_with(char)
        self.assertEqual(len(self.jobs), 2)
        self.run_next()
        self.run_next()
        post, a, b = self.request.call_args_list
        self.assertEqual(post.kwargs['headers']['Host'], self.t.sso)
        self.assertNotIn('Authorization', post.kwargs['headers'])
        self.assertFalse(post.kwargs['allow_redirects'])
        self.assertEqual(a.kwargs['headers']['Authorization'], 'Bearer fresh')
        self.assertEqual(b.kwargs['headers']['Authorization'], 'Bearer fresh')
        self.assertEqual(self.success, [[], []])

    def test_refresh_failure_fans_out_and_new_login_wins(self):
        self.chars[1].is_token_expired.return_value = True
        self.patch(esiAccess.EsiAccess, 'refresh_token', side_effect=[TimeoutError(),
                   dict(access_token='late', refresh_token='late', expires_in=900)])
        self.fitting()
        self.fitting()
        self.run_next()
        self.assertEqual(len(self.errors), 2)
        self.fitting()
        self.client._invalidate(1)
        self.run_next()
        self.assertEqual(len(self.errors), 3)
        self.save.assert_not_called()
        self.assertFalse(self.jobs)

    def test_cancel_and_switch_before_write(self):
        self.fitting(1, 'delete', 9).cancel()
        self.fitting(2, 'post', '{}')
        self.client.selectServer(self.t)
        self.run_next()
        self.run_next()
        self.request.assert_not_called()
        self.assertFalse(self.success)
        self.assertEqual(len(self.errors), 1)

    def test_delete_scoped_to_server_and_character(self):
        rows = [{'fitting_id': 9}]
        self.request.side_effect = [self.response(None, 204), self.response(rows), self.response(rows)]
        self.fitting(1, 'delete', 9)
        self.fitting(1)
        self.fitting(2)
        for _ in range(3):
            self.run_next()
        self.assertEqual(self.success, [None, [], rows])

    def test_gateway_error_no_write_replay(self):
        response = self.response(None, 504)
        response.text = '<html>timeout</html>'
        response.json.side_effect = ValueError()
        self.request.side_effect = [response]
        self.fitting(1, 'post', '{}')
        self.run_next()
        self.assertEqual(self.errors[0].status_code, 504)
        self.request.assert_called_once()
        self.assertFalse(self.request.call_args.kwargs['allow_redirects'])
        self.assertEqual(self.request.call_args.kwargs['data'], '{}')

    def test_skills_validate_before_main_thread_commit(self):
        main = get_ident()
        service = Character.__new__(Character)
        service._fetches = {}
        char = Mock()
        char.getSsoCharacter.return_value = self.chars[1]
        self.patch(eos.db, 'getCharacter', return_value=char)
        commit = self.patch(eos.db, 'commit', side_effect=lambda: self.assertEqual(get_ident(), main))
        skills = self.response({'skills': [{'skill_id': 123, 'trained_skill_level': 4}]})
        sec = self.response({'security_status': 2.0})
        self.request.side_effect = [skills, TimeoutError(), skills, sec, skills, sec]
        service.apiFetch(123, self.success.append)
        self.run_next()
        self.assertIsInstance(self.success[0][1], TimeoutError)
        commit.assert_not_called()
        char.apiUpdateCharSheet.assert_not_called()
        service.apiFetch(123, self.success.append)
        self.run_next()
        char.apiUpdateCharSheet.assert_called_once_with([{'typeID': 123, 'level': 4}], 2.0)
        self.assertIsNone(self.success[1])
        service.apiFetch(123, self.success.append)
        char.getSsoCharacter.return_value = self.chars[2]
        self.run_next()
        commit.assert_called_once()
        self.assertIsInstance(self.success[2][1], esi.GenericSsoError)

    def test_login_cancel_ignores_late_completion(self):
        dialog = SimpleNamespace(active=lambda: False, service=Mock())
        SsoLogin.OnLogin(dialog, None)
        dialog.service.saveLogin.assert_not_called()
        SsoLogin.OnError(dialog, RuntimeError())
        SsoLogin.openBrowser(dialog, 'https://example.invalid')

    def test_login_reuses_only_matching_server_and_id(self):
        self.patch(esi.GE, 'SsoLogin')  # No native wx event can outlive an uninitialized wx.App.
        self.patch(self.client, 'getSsoCharacters', return_value=[self.chars[2], self.chars[1]])
        result = (dict(access_token='fresh', expires_in=900), dict(sub='CHARACTER:EVE:12', name='A'))
        self.client.saveLogin(self.s, result)
        self.save.assert_called_once_with(self.chars[1])
        self.assertEqual(self.chars[2].accessToken, 'access2')
        self.assertEqual(self.chars[1].accessToken, 'fresh')
        self.client.selectServer(self.t)
        with self.assertRaises(esi.GenericSsoError):
            self.client.saveLogin(self.s, result)
        self.save.assert_called_once()

    def test_serenity_login_continues_without_blocking(self):
        dialog = Mock(client=SimpleNamespace(server_name='Serenity'), exchanging=False, closed=Event())
        dialog.ssoInfoCtrl.Value = 'https://example.invalid/?code=abc%2D123&state=hilltech'
        with patch('gui.ssoLogin.webbrowser.open') as browser, patch('gui.ssoLogin.wx.CallLater') as later:
            SsoLogin.openBrowser(dialog, 'https://example.invalid/login')
            browser.assert_not_called()
            self.run_next()
            browser.assert_called_once_with(config.SSO_LOGOFF_SERENITY)
            later.assert_called_once_with(1000, dialog.openBrowser, 'https://example.invalid/login', False)
        SsoLogin.OnSubmit(dialog, None)
        dialog.exchange.assert_called_once_with('abc-123')

    def test_callback_socket_timeout_without_global_default(self):
        listener = Mock()
        listener.socket.accept.return_value = (Mock(), ('127.0.0.1', 1234))
        sock, _ = esi.StoppableHTTPServer.get_request(listener)
        sock.settimeout.assert_called_once_with(5)


if __name__ == '__main__':
    unittest.main()
