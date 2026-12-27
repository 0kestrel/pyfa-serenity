# =============================================================================
# Copyright (C) 2014 Ryan Holmes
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

import queue
import threading
import time
from email.utils import parsedate_to_datetime

import requests
from urllib3.util import Timeout

import config
from service.settings import NetworkSettings


class Error(Exception):
    def __init__(self, msg=None):
        super().__init__(msg)
        self.message = msg


class AccessDisabled(Error):
    pass


class RequestError(Exception):
    pass


class AuthenticationError(Exception):
    pass


class ServerError(Exception):
    pass


class TimeoutError(Exception):
    pass


class Network:
    ENABLED = 1
    EVE = 2
    PRICES = 4
    UPDATE = 8
    _instance = None

    @classmethod
    def getInstance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @staticmethod
    def is_enabled(access_type):
        required = Network.ENABLED | access_type
        return NetworkSettings.getInstance().getAccess() & required == required

    def get(self, url, type, **kwargs):
        return self._request('GET', url, type, **kwargs)

    def post(self, url, type, jsonData, **kwargs):
        return self._request('POST', url, type, json=jsonData, **kwargs)

    @staticmethod
    def _request(method, url, access_type, **kwargs):
        try:
            resp = request_http(method, url, access_type, **kwargs)
        except requests.Timeout:
            raise TimeoutError('Request timed out') from None
        except requests.RequestException as error:
            # Requests exception strings may contain proxy credentials or query parameters.
            raise Error(error.__class__.__name__) from None
        status = resp.status_code
        if status >= 400:
            error = {404: RequestError, 401: AuthenticationError, 403: AuthenticationError}.get(
                status, ServerError if status >= 500 else Error)
            raise error('HTTP {}'.format(status))
        return resp


def check_access(access_type):
    if not Network.is_enabled(access_type):
        raise AccessDisabled('Access not enabled - please enable in Preferences > Network')


_local = threading.local()


def _retry_delay(value):
    if value is None:
        return 0.25
    try:
        if value.strip().isdigit():
            return float(value)
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        return 0.25


def request_http(method, url, access_type, *, session=None, budget=None, timeout=None, headers=None, **kwargs):
    """Return the raw response; callers (especially ESI) decode their own error bodies."""
    check_access(access_type)
    if session is None:
        if not hasattr(_local, 'session'):
            _local.session = requests.Session()
        session = _local.session
    # Application proxy settings, not .netrc, decide the route and credentials.
    session.trust_env = False
    method = method.upper()
    safe = method in ('GET', 'HEAD')
    kwargs.setdefault('allow_redirects', safe)
    headers = dict(headers or {})
    headers.setdefault('User-Agent', f'pyfa {config.version} (python-requests {requests.__version__})')
    if isinstance(timeout, (tuple, list)):
        connect, read = timeout
    else:
        connect, read = 3, 10 if timeout is None else timeout
        connect = min(connect, read)
    deadline = time.monotonic() + (budget if budget is not None else connect + read)
    for attempt in range(2):
        check_access(access_type)
        proxies = NetworkSettings.getInstance().getProxySettingsInRequestsFormat(url)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise requests.Timeout('Request budget exhausted')
        limits = Timeout(total=remaining, connect=min(connect, remaining), read=min(read, remaining))
        try:
            response = session.request(method, url, headers=headers, proxies=proxies, timeout=limits, **kwargs)
        except (requests.exceptions.SSLError, requests.exceptions.ProxyError):
            raise
        except (requests.ConnectionError, requests.Timeout):
            delay = 0.25
            if not safe or attempt or time.monotonic() + delay >= deadline:
                raise
        else:
            if not safe or attempt or response.status_code not in (429, 502, 503, 504):
                return response
            delay = _retry_delay(response.headers.get('Retry-After'))
            if time.monotonic() + delay >= deadline:
                return response
            response.close()
        time.sleep(delay)


# Bounded daemon workers: neither queue saturation nor a slow DNS lookup may hold up wx exit.
_jobs = queue.Queue(maxsize=32)
_start_lock = threading.Lock()
_started = False


def _post(callback, value):
    import wx
    try:
        if wx.GetApp():
            wx.CallAfter(callback, value)
    except (AssertionError, RuntimeError):
        # wx can exit between GetApp and CallAfter.
        pass


def _worker():
    while True:
        work, success, failure = _jobs.get()
        try:
            _run_job(work, success, failure)
        finally:
            del work, success, failure
            _jobs.task_done()


def _run_job(work, success, failure):
    try:
        result = work()
    except Exception as error:
        _post(failure, error)
    else:
        _post(success, result)


def submit_job(work, on_success, on_error):
    global _started
    with _start_lock:
        if not _started:
            for index in range(4):
                threading.Thread(target=_worker, name=f'Network-{index}', daemon=True).start()
            _started = True
    try:
        _jobs.put_nowait((work, on_success, on_error))
    except queue.Full:
        _post(on_error, Error('Network queue full; please retry'))
