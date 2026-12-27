# noinspection PyPackageRequirements
from concurrent.futures import Future
from threading import Lock
from sqlite3 import Error as SQLiteError

from logbook import Logger
import uuid
import time
import config
import base64
import secrets
import hashlib
import json
import os
import datetime
from service.const import EsiEndpoints
from service.settings import EsiSettings
from service.network import Network, check_access, request_http

from datetime import timedelta

from urllib.parse import urlencode

pyfalog = Logger(__name__)

scopes = [
    'esi-skills.read_skills.v1',
    'esi-fittings.read_fittings.v1',
    'esi-fittings.write_fittings.v1'
]

class GenericSsoError(Exception):
    """ Exception used for generic SSO errors that aren't directly related to an API call
    """
    pass

class APIException(Exception):
    """ Exception for API related errors """

    def __init__(self, url, code, json_response):
        self.url = url
        self.status_code = code
        self.response = json_response if isinstance(json_response, dict) else {}
        super(APIException, self).__init__(str(self))


    def __str__(self):
        if 'error_description' in self.response:
            return 'HTTP Error %s: %s' % (self.status_code,
                                          self.response['error_description'])
        elif 'message' in self.response:
            return 'HTTP Error %s: %s' % (self.status_code,
                                          self.response['message'])
        # 国服 / 欧服的 4xx-5xx 响应体都是 {"error": "..."}，没有上面两个键。
        # 不带上 error 的话，日志里只剩一句裸 "HTTP Error 500"，无从判断是
        # flag 类型、槽位越界还是服务端自身故障（实测 2026-12-16）。
        elif 'error' in self.response:
            return 'HTTP Error %s: %s' % (self.status_code, self.response['error'])
        return 'HTTP Error %s' % self.status_code


    @property
    def error(self):
        """ 响应体里的错误文本，取不到就返回 None（供调用方安全访问）。

        国服 500 的响应体是 {"error": "Internal error", "request_id": ..., "sentry_id": ...}；
        520 是 {"error": "InvalidFittingData..., details: {...}"}。都走 error 键，
        但键缺失时不能直接下标 —— 那会 KeyError 把真实错误盖掉。
        """
        if not isinstance(self.response, dict):
            return None
        for key in ('error_description', 'message', 'error'):
            value = self.response.get(key)
            if value:
                return value
        return None


class _SsoDocuments:
    """Share only public documents, never a session, login state or bearer token."""

    def __init__(self):
        self.lock = Lock()
        self.pending = {}
        self.cache = {}

    def get(self, server, url, field):
        check_access(Network.EVE)
        key = (server.name, url)
        with self.lock:
            expiry, document = self.cache.get(key, (0, None))
            if expiry > time.monotonic():
                return document
            future = self.pending.get(key)
            first = future is None
            if first:
                self.pending[key] = future = Future()
        if not first:
            return future.result()
        try:
            document = self._load(url)
            if not isinstance(document, dict) or not document.get(field):
                raise GenericSsoError('Invalid SSO metadata.')
            with self.lock:
                self.cache[key] = (time.monotonic() + 3600, document)
            future.set_result(document)
            return document
        except Exception as exc:
            future.set_exception(exc)
            raise
        finally:
            with self.lock:
                self.pending.pop(key, None)

    @staticmethod
    def _load(url):
        from requests_cache import CachedSession
        try:
            with CachedSession(os.path.join(config.savePath, config.ESI_CACHE), backend='sqlite',
                               cache_control=True, expire_after=timedelta(days=1), stale_if_error=True) as session:
                response = request_http('GET', url, Network.EVE, session=session)
        except (ValueError, SQLiteError, OverflowError):
            # Some Serenity responses contain dates that requests-cache cannot parse.
            response = request_http('GET', url, Network.EVE)
        return EsiAccess._after_request(response).json()


class EsiAccess:
    def __init__(self, server_base=None, documents=None):
        self.settings = EsiSettings.getInstance()
        self._documents = documents or _SsoDocuments()
        self.init(server_base or config.supported_servers[self.settings.get('server')])

    def init(self, server_base):
        # Selecting a server is a local operation; public ESI endpoints need no SSO.
        self.server_base: config.ApiServer = server_base

    @property
    def server_name(self):
        return self.server_base.name

    @property
    def server_meta(self):
        server = self.server_base
        url = 'https://%s/.well-known/oauth-authorization-server' % server.sso
        return self._documents.get(server, url, 'token_endpoint')

    @property
    def jwks(self):
        return self._documents.get(self.server_base, self.server_meta['jwks_uri'], 'keys')

    @property
    def sso_url(self):
        return 'https://%s/v2' % self.server_base.sso

    @property
    def esi_url(self):
        return 'https://%s' % self.server_base.esi

    @property
    def oauth_authorize(self):
        return self.server_meta["authorization_endpoint"]

    @property
    def oauth_token(self):
        return self.server_meta["token_endpoint"]

    @property
    def client_id(self):
        return self.settings.get('clientID') or self.server_base.client_id

    @staticmethod
    def update_token(char, tokenResponse):
        """ helper function to update token data from SSO response """
        expires = datetime.datetime.fromtimestamp(time.time() + tokenResponse['expires_in'])
        access = tokenResponse['access_token']
        if not isinstance(access, str) or not access:
            raise GenericSsoError('Missing access token.')
        if 'refresh_token' in tokenResponse:
            char.refreshToken = config.cipher.encrypt(tokenResponse['refresh_token'].encode())
        char.accessToken, char.accessTokenExpires = access, expires

    def get_login_uri(self, redirect=None):
        self.state = str(uuid.uuid4())

        # Generate the PKCE code challenge
        self.code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(32))
        m = hashlib.sha256()
        m.update(self.code_verifier)
        d = m.digest()
        code_challenge = base64.urlsafe_b64encode(d).decode().replace("=", "")

        state_arg = {
            'mode': self.settings.get('loginMode'),
            'redirect': redirect,
            'state': self.state
        }

        if(self.server_name=="Serenity"):
            args = {
                'response_type': 'code',
                'redirect_uri': self.server_base.callback,
                'client_id': self.client_id,
                'scope': ' '.join(scopes),
                'state': 'hilltech',
                'device_id': 'eims'
            }
        else:
            args = {
                'response_type': 'code',
                'redirect_uri': self.server_base.callback,
                'client_id': self.client_id,
                'scope': ' '.join(scopes),
                'code_challenge': code_challenge,
                'code_challenge_method': 'S256',
                'state': base64.b64encode(bytes(json.dumps(state_arg), 'utf-8'))
            }
        return '%s?%s' % (
            self.oauth_authorize,
            urlencode(args)
        )

    def get_oauth_header(self, token):
        """ Return the Bearer Authorization header required in oauth calls

        :return: a dict with the authorization header
        """
        return {'Authorization': 'Bearer %s' % token}

    def auth(self, code):
        values = {
            'grant_type': 'authorization_code',
            'code': code,
            'client_id': self.client_id,
            "code_verifier": self.code_verifier
        }

        res = self.token_call(values)
        json_res = res.json()

        decoded_jwt = self.validate_eve_jwt(json_res['access_token'])
        return json_res, decoded_jwt

    def refresh_token(self, encrypted_token):
        values = {
            "grant_type": "refresh_token",
            "refresh_token": config.cipher.decrypt(encrypted_token).decode(),
            "client_id": self.client_id,
        }
        return self.token_call(values).json()

    def token_call(self, values):
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Host": self.server_base.sso,
        }

        res = request_http('POST', self.oauth_token, Network.EVE, data=values, headers=headers,
                           allow_redirects=False)
        if res.status_code != 200:
            # Do not include gateway pages, echoed OAuth codes or tokens in errors.
            raise APIException(res.url, res.status_code, {'error': 'SSO token request failed.'})

        return res

    def validate_eve_jwt(self, jwt_token):
        """Validate a JWT token retrieved from the EVE SSO.

        Ignores the `aud` claim in token due to avoid unexpected breaking
        changes to ESI.

        Args:
            jwt_token: A JWT token originating from the EVE SSO
        Returns
            dict: The contents of the validated JWT token if there are no
                  validation errors
        """

        from jose import jwt
        from jose.exceptions import ExpiredSignatureError, JWTError, JWTClaimsError

        jwk_set = next((item for item in self.jwks['keys'] if item.get('alg') == 'RS256'), None)
        if jwk_set is None:
            raise GenericSsoError('Invalid SSO signing keys.')

        try:
            return jwt.decode(
                jwt_token,
                jwk_set,
                algorithms=jwk_set["alg"],
                issuer=[self.server_base.sso, "https://%s" % self.server_base.sso],
                # ignore "aud" claim: https://tweetfleet.slack.com/archives/C30KX8UUX/p1648495011905969
                options={"verify_aud": False, "verify_exp": self.settings.get("enforceJwtExpiration")}
            )
        except ExpiredSignatureError as e:
            raise GenericSsoError("The JWT token has expired: {}".format(str(e)))
        except JWTError as e:
            raise GenericSsoError("The JWT signature was invalid: {}".format(str(e)))
        except JWTClaimsError as e:
            raise GenericSsoError("The issuer claim was not from login.eveonline.com or "
                "https://login.eveonline.com: {}".format(str(e)))

    @staticmethod
    def _after_request(resp):
        if "warning" in resp.headers:
            pyfalog.warn('ESI returned a warning (HTTP {}).', resp.status_code)

        if resp.status_code >= 300:
            # 网关返回的 502/504 常常是 HTML 而不是 JSON，resp.json() 会直接抛
            # ValueError，把真正的状态码盖掉。降级成文本摘要。
            try:
                body = resp.json()
            except ValueError:
                body = {'error': (resp.text or '')[:500]}
            raise APIException(
                resp.url,
                resp.status_code,
                body
            )

        return resp

    def _request(self, method, char, endpoint, params, data=None):
        server = self.server_base if char is None else config.supported_servers[char.server]
        headers = {'Accept': 'application/json'}
        if char is not None:
            if not char.accessToken:
                raise GenericSsoError('Missing ESI access token.')
            headers.update(self.get_oauth_header(char.accessToken))
        if method == 'POST':
            headers['Content-Type'] = 'application/json'
        url = 'https://{}{}?datasource={}'.format(server.esi, endpoint.format(**params), server.name.lower())
        return self._after_request(request_http(method, url, Network.EVE, headers=headers, data=data,
                                                allow_redirects=method == 'GET'))

    def get(self, ssoChar, endpoint, **kwargs):
        return self._request('GET', ssoChar, endpoint, kwargs)

    def post(self, ssoChar, endpoint, json, **kwargs):
        return self._request('POST', ssoChar, endpoint, kwargs, data=json)

    def delete(self, ssoChar, endpoint, **kwargs):
        return self._request('DELETE', ssoChar, endpoint, kwargs)

    # todo: move these off to another class which extends this one. This class should only handle the low level
    # authentication and
    def getDynamicItem(self, typeID, itemID):
        return self.get(None, EsiEndpoints.DYNAMIC_ITEM.value, type_id=typeID, item_id=itemID)

    def getSkills(self, char):
        return self.get(char, EsiEndpoints.CHAR_SKILLS.value, character_id=char.characterID)

    def getSecStatus(self, char):
        return self.get(char, EsiEndpoints.CHAR.value, character_id=char.characterID)

    def getFittings(self, char):
        return self.get(char, EsiEndpoints.CHAR_FITTINGS.value, character_id=char.characterID)

    def postFitting(self, char, json_str):
        # @todo: new fitting ID can be recovered from resp.data,
        return self.post(char, EsiEndpoints.CHAR_FITTINGS.value, json_str, character_id=char.characterID)

    def delFitting(self, char, fittingID):
        return self.delete(char, EsiEndpoints.CHAR_DEL_FIT.value, character_id=char.characterID, fitting_id=fittingID)
