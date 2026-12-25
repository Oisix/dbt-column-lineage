"""未ログインで開いたリンクへ、ログイン後に戻ることを保証する(以前は常に / へ戻していた)。"""
import asyncio
import importlib
import sys
from urllib.parse import parse_qs, urlsplit

import pytest
from starlette.applications import Starlette
from starlette.requests import Request

LINK = '/cl?schema=marts&sources=fct_orders&selectedColumns=%7B%22fct_orders%22%3A%5B%22ID%22%5D%7D&showColumn=true'


@pytest.fixture
def main(monkeypatch):
    """OAuth 有効の main。CI ではフロント未ビルドで frontend_out が無いため、静的配信はスタブにする。"""
    monkeypatch.setattr('fastapi.staticfiles.StaticFiles', lambda **kwargs: Starlette())
    monkeypatch.delitem(sys.modules, 'dbt_column_lineage.main', raising=False)
    module = importlib.import_module('dbt_column_lineage.main')
    monkeypatch.setattr(module, 'USE_OAUTH', True)

    class TokenResponse:
        status_code = 200

        @staticmethod
        def json():
            return {'access_token': 'token'}

    monkeypatch.setattr(module.requests, 'post', lambda *args, **kwargs: TokenResponse())
    yield module
    sys.modules.pop('dbt_column_lineage.main', None)


def _request(url, session):
    path, _, query = url.partition('?')
    return Request({
        'type': 'http', 'method': 'GET', 'scheme': 'http', 'server': ('localhost', 5000),
        'path': path, 'query_string': query.encode(), 'headers': [], 'session': session,
    })


def _open(main, url, session):
    """ページを開き、リダイレクトされた /login の URL を返す。"""
    login_url = asyncio.run(main.static_page(_request(url, session))).headers['location']
    asyncio.run(main.static_page(_request(login_url, session)))
    return login_url


def _login(main, login_url, session, state=None):
    """/login の画面と同じく、クエリをそのまま /oauth へ引き継いでログインする。"""
    query = parse_qs(urlsplit(login_url).query)
    asyncio.run(main.oauth(_request('/oauth', session), next=query.get('next', [None])[0]))
    response = asyncio.run(main.callback(_request('/callback', session), state=state or session['csrf'], code='code'))
    return response.headers['location']


@pytest.mark.parametrize('url', [LINK, '/cte?source=fct_orders', '/cl', '/'])
def test_returns_to_opened_page_after_login(main, url):
    session = {}
    assert _login(main, _open(main, url, session), session) == url
    assert session['access_token'] == 'token'
    assert 'return_url' not in session


def test_each_tab_returns_to_its_own_link(main):
    session = {}
    tab_a = _open(main, '/cl?sources=a', session)
    tab_b = _open(main, '/cl?sources=b', session)
    assert _login(main, tab_a, session) == '/cl?sources=a'
    assert _login(main, tab_b, session) == '/cl?sources=b'


def test_direct_login_ignores_abandoned_return_url(main):
    session = {}
    _login(main, _open(main, LINK, session), session, state='wrong')
    assert _login(main, '/login', session) == '/'


def test_state_mismatch_keeps_return_url_without_logging_in(main):
    session = {}
    assert _login(main, _open(main, LINK, session), session, state='wrong') == LINK
    assert 'access_token' not in session


def test_oauth_without_session_keeps_return_url(main):
    """ログイン画面を開いたままクッキーが失効しても、/login に戻ったときに戻り先を失わない。"""
    response = asyncio.run(main.oauth(_request('/oauth', {}), next=LINK))
    assert parse_qs(urlsplit(response.headers['location']).query)['next'] == [LINK]


def test_too_long_url_is_not_carried(main):
    """長い URL を入れるとセッションクッキーが約4KBを超え、ログイン自体が壊れる。"""
    session = {}
    url = '/cl?design=' + 'a' * main.MAX_RETURN_URL_LENGTH
    assert _open(main, url, session) == '/login'
    assert main.safe_return_url(url) == '/'


@pytest.mark.parametrize('url', [
    None, '', 'https://evil.example/cl', '//evil.example/cl', '/\\evil.example', '/cl/../../evil', '/cl#x',
    'javascript:alert(1)', '/login', '/callback?code=x', ' /cl', '/cl?x=\u3042',
])
def test_crafted_next_falls_back_to_top(main, url):
    assert main.safe_return_url(url) == '/'
