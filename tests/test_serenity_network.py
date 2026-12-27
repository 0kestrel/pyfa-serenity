"""Offline tests: never create a socket, touch a profile or start wx."""
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
import requests
from service import network as n
from service.settings import NetworkSettings

URL = 'https://test.invalid/api'


def response(status, delay=None):
    headers = {} if delay is None else {'Retry-After': delay}
    return SimpleNamespace(status_code=status, headers=headers, close=Mock())


class NetworkTest(unittest.TestCase):
    def setUp(self):
        self.settings = object.__new__(NetworkSettings)
        self.settings.serviceNetworkSettings = {'mode': NetworkSettings.PROXY_MODE_NONE, 'access': 15}
        self.session = Mock()
        self.session.request.return_value = response(200)
        self.enterContext(patch.object(NetworkSettings, 'getInstance', return_value=self.settings))
        self.enterContext(patch.object(n, '_local', SimpleNamespace(session=self.session)))
        self.sleep = self.enterContext(patch.object(n.time, 'sleep'))

    def get(self, **kw):
        return n.request_http('GET', URL, n.Network.EVE, **kw)

    def test_disabled(self):
        for access in (0, 14, 1):
            self.settings.setAccess(access)
            for kind in (n.Network.EVE, n.Network.PRICES, n.Network.UPDATE):
                with self.assertRaises(n.AccessDisabled):
                    n.request_http('GET', URL, kind)
        self.session.request.assert_not_called()

    def test_timeout_and_reuse(self):
        with patch.object(n, '_local', SimpleNamespace()), patch.object(requests, 'Session', return_value=self.session) as create:
            self.get()
            timeout = self.session.request.call_args.kwargs['timeout']
            self.assertEqual((timeout.connect_timeout,timeout.read_timeout),(3,10))
            self.get(budget=.5)
            timeout = self.session.request.call_args.kwargs['timeout']
            self.assertLessEqual(timeout.total,.5)
            create.assert_called_once()
        with self.assertRaises(requests.Timeout):
            self.get(budget=-1)
        self.assertEqual(self.session.request.call_count,2)

    def test_retries(self):
        for error in [response(i) for i in (502, 503, 504)] + [response(429,'1'), requests.ConnectionError(), requests.Timeout()]:
            self.session.request.reset_mock()
            self.session.request.side_effect = [error, response(503)]
            self.assertEqual(self.get().status_code,503)
            self.assertEqual(self.session.request.call_count,2)
        self.sleep.assert_any_call(1)

    def test_no_retry(self):
        for method, code in [('GET',401),('GET',403),('GET',400),('POST',503),('DELETE',429),('GET',429)]:
            self.session.request.reset_mock()
            self.session.request.return_value = response(code,'300' if method=='GET' else '0')
            n.request_http(method,URL,n.Network.EVE)
            self.session.request.assert_called_once()
        for method in ['POST','DELETE']:
            self.session.request.reset_mock()
            self.session.request.side_effect = requests.Timeout()
            with self.assertRaises(requests.Timeout):
                n.request_http(method,URL,n.Network.EVE)
            self.session.request.assert_called_once()
        self.sleep.assert_not_called()

    def test_disable_in_backoff(self):
        self.session.request.return_value = response(429,'1')
        self.sleep.side_effect = lambda delay: self.settings.setAccess(0)
        with self.assertRaises(n.AccessDisabled):
            self.get()
        self.session.request.assert_called_once()

    def test_proxy_and_sanitized_error(self):
        self.settings.setMode(NetworkSettings.PROXY_MODE_MANUAL)
        self.settings.serviceNetworkSettings.update(address='test.invalid',port=8080)
        self.settings.setProxyAuthDetails('a@b','c:d')
        self.get()
        self.assertEqual(self.session.request.call_args.kwargs['proxies']['https'],'http://a%40b:c%3Ad@test.invalid:8080')
        self.settings.setMode(NetworkSettings.PROXY_MODE_AUTODETECT)
        with patch('requests.utils.get_environ_proxies',return_value={'https':'http://auto.invalid'}) as auto:
            self.get()
            auto.assert_called_once_with(URL)
            self.assertEqual(self.session.request.call_args.kwargs['proxies'],auto.return_value)
            self.session.request.side_effect = requests.exceptions.ProxyError('sensitive value')
            with self.assertRaises(n.Error) as result:
                n.Network().get(URL, n.Network.EVE)
            self.assertNotIn('sensitive',str(result.exception))

    def test_queue_full(self):
        jobs = n.queue.Queue(1)
        jobs.put(0)
        with patch.object(n,'_started',True),patch.object(n,'_jobs',jobs),patch.object(n,'_post') as post:
            bad = Mock()
            n.submit_job(Mock(),Mock(),bad)
            post.assert_called_once()
            self.assertIs(post.call_args.args[0],bad)
            self.assertIsInstance(post.call_args.args[1],n.Error)


if __name__ == '__main__':
    unittest.main()
