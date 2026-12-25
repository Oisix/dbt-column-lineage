"""未ログインで開いたリンクへ、ログイン後に戻ることを保証する(以前は常に / へ戻していた)。"""
import asyncio
import importlib
import sys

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
    return asyncio.run(main.static_page(_request(url, session)))


def _login(main, session, state=None):
    _open(main, '/login', session)
    asyncio.run(main.oauth(_request('/oauth', session)))
    return asyncio.run(main.callback(_request('/callback', session), state=state or session['csrf'], code='code'))


@pytest.mark.parametrize('url', [LINK, '/cte?source=fct_orders', '/cl', '/'])
def test_returns_to_opened_page_after_login(main, url):
    session = {}
    assert _open(main, url, session).headers['location'] == '/login'
    assert _login(main, session).headers['location'] == url
    assert session['access_token'] == 'token'
    assert 'return_url' not in session


def test_direct_login_goes_to_top(main):
    assert _login(main, {}).headers['location'] == '/'


def test_state_mismatch_keeps_return_url_without_logging_in(main):
    session = {}
    _open(main, LINK, session)
    assert _login(main, session, state='wrong').headers['location'] == LINK
    assert 'access_token' not in session


def test_too_long_url_is_not_stored_and_clears_previous(main):
    """長い URL を入れるとセッションクッキーが約4KBを超え、ログイン自体が壊れる。"""
    session = {}
    _open(main, LINK, session)
    _open(main, '/cl?design=' + 'a' * main.MAX_RETURN_URL_LENGTH, session)
    assert 'return_url' not in session
    assert _login(main, session).headers['location'] == '/'
