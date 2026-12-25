import base64
import hashlib
import json
import os
import urllib
from contextlib import asynccontextmanager
from pathlib import Path
from urllib import parse
from urllib.parse import urlencode

import requests
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.params import Query
from fastapi.responses import JSONResponse, RedirectResponse, FileResponse
from fastapi.security import OAuth2PasswordBearer
from fastapi.staticfiles import StaticFiles
from requests.auth import HTTPBasicAuth
from starlette.middleware.sessions import SessionMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from dbt_column_lineage.branding import build_branding
from dbt_column_lineage.constants import USE_OAUTH, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, BASE_ROUTE, SESSION_SECRET, CORS_ALLOW_ORIGINS
from dbt_column_lineage.lineage import DbtSqlglot
from dbt_column_lineage.looker import Looker
from dbt_column_lineage.utils import get_logger, get_redirect_url, get_diff_to_params, startup_dialect_check

import typer

cli = typer.Typer()

@asynccontextmanager
async def lifespan(app: FastAPI):
    startup_dialect_check()
    yield

app = FastAPI(lifespan=lifespan)

# CORS設定。allow_credentials=True と '*' の併用は、任意のオリジンからの
# 認証付きリクエストを許可することになるため、許可先を明示的に列挙する。
app.add_middleware(CORSMiddleware, allow_origins=CORS_ALLOW_ORIGINS, allow_credentials=True, allow_methods=['*'], allow_headers=['*'])

# セッション管理のミドルウェア追加。
# SESSION_SECRET があれば全プロセスで共有(複数ワーカー/インスタンスでセッション維持)、
# 無ければ従来通りプロセス毎のランダム鍵。
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET or os.urandom(32).hex())

logger = get_logger(app, __name__)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl='token')

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={'detail': str(exc.detail)}
    )

# ログイン後に戻してよいページ(static_page が配信するもののうち /login 以外)。
RETURN_PAGES = {'/', '/cl', '/cte'}

# ログイン後の戻り先として扱う URL の上限(文字数)。
# 戻り先は Google から戻るまでセッションに置く。セッションは署名付きクッキー(ブラウザ上限は約4KB)
# なので、長い ?design= URL をそのまま入れるとクッキーごと破棄され、csrf も失われてログイン自体が
# できなくなる。
MAX_RETURN_URL_LENGTH = 2000


def login_url(return_url: str | None) -> str:
    """ログイン後の戻り先を next に持たせた /login の URL。

    セッションではなく URL に持たせるのは、複数タブで別々のリンクを開いたときに
    互いの戻り先を上書きしないため。
    """
    return_url = safe_return_url(return_url)
    return '/login' if return_url == '/' else f'/login?{urlencode({"next": return_url})}'


def safe_return_url(url: str | None) -> str:
    """next は誰でも細工できるので、このアプリ自身のページ以外は / にする(オープンリダイレクト対策)。"""
    if url and url.isascii() and len(url) <= MAX_RETURN_URL_LENGTH and url.partition('?')[0] in RETURN_PAGES:
        return url
    return '/'


# セッションからアクセストークンを取得する依存関数
async def get_current_user(request: Request):
    if USE_OAUTH:
        access_token = request.session.get('access_token')
        if not access_token:
            raise HTTPException(status_code=401, detail='Not authenticated')
        return access_token
    return None


@app.get('/healthcheck')
async def readiness_probe():
    return 'ok!'


# ログイン画面でも使うので認証なし(中身は公開前提の表示設定のみ)
@app.get(f'{BASE_ROUTE}/branding')
async def branding():
    return build_branding()


@app.exception_handler(404)
async def not_found(request: Request, exc: HTTPException):
    return FileResponse(f'frontend_out/404.html')


@app.get('/')
@app.get('/cl')
@app.get('/cte')
@app.get('/login')
async def static_page(request: Request):
    request_path = request.url.path
    if USE_OAUTH:
        if request_path == '/login':
            request.session['csrf'] = os.urandom(32).hex()
        elif 'access_token' not in request.session:
            query = f'?{request.url.query}' if request.url.query else ''
            return RedirectResponse(url=login_url(request_path + query))

    if request_path == '/':
        static_path = 'index'
    else:
        static_path = request_path[1:]

    APP_ROOT = os.path.dirname(os.path.abspath(__file__))
    return FileResponse(f'{APP_ROOT}/frontend_out/{static_path}.html')


@app.get('/oauth')
async def oauth(request: Request, next: str | None = None):
    if 'csrf' not in request.session:
        return RedirectResponse(url=login_url(next))

    authorization_endpoint = 'https://accounts.google.com/o/oauth2/v2/auth'
    scope = 'openid https://www.googleapis.com/auth/userinfo.email'

    code_verifier = os.urandom(43).hex()
    code_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode('utf-8')).digest()).decode('utf-8').replace('=','')
    request.session['code_verifier'] = code_verifier
    request.session['return_url'] = safe_return_url(next)

    params = {
        'response_type': 'code',
        'client_id': GOOGLE_CLIENT_ID,
        'state': request.session.get('csrf'),
        'scope': scope,
        'redirect_uri': get_redirect_url(request),
        'code_challenge': code_challenge,
        'code_challenge_method': 'S256'
    }

    return RedirectResponse(url=f'{authorization_endpoint}?{urlencode(params)}')


@app.get('/callback')
async def callback(request: Request, state: str, code: str):
    return_url = request.session.get('return_url', '/')
    if ('csrf' not in request.session) or (request.session['csrf'] != state):
        return RedirectResponse(url=return_url)
    if 'code_verifier' not in request.session:
        return RedirectResponse(url=return_url)

    params = {
        'client_id': GOOGLE_CLIENT_ID,
        'client_secret': GOOGLE_CLIENT_SECRET,
        'redirect_uri': get_redirect_url(request),
        'grant_type': 'authorization_code',
        'code': code,
        'code_verifier': request.session['code_verifier']
    }

    headers = {'content-type': 'application/x-www-form-urlencoded'}
    response = requests.post(
        'https://oauth2.googleapis.com/token',
        params=params,
        headers=headers,
        auth=HTTPBasicAuth(GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET)
    )

    data = response.json()
    # レスポンス本体には access_token / refresh_token / id_token が含まれるため、
    # 疎通確認に足る情報(ステータスとキー名)だけを残す。
    logger.debug(f'token endpoint responded {response.status_code}, keys: {sorted(data)}')
    access_token = data['access_token']
    request.session['access_token'] = access_token
    request.session.pop('return_url', None)

    return RedirectResponse(url=return_url)


@app.get(f'{BASE_ROUTE}/schemas')
async def list_schemas(current_user: str = Depends(get_current_user)):
    dbt_sqlglot = DbtSqlglot(logger)
    schemas = dbt_sqlglot.list_schemas()
    return JSONResponse(content=schemas)


@app.get(f'{BASE_ROUTE}/sources')
async def list_sources(schema: str, current_user: str = Depends(get_current_user)):
    dbt_sqlglot = DbtSqlglot(logger)
    models = dbt_sqlglot.list_sources(schema)
    return JSONResponse(content=models)


@app.get(f'{BASE_ROUTE}/columns')
async def list_columns(source: str, current_user: str = Depends(get_current_user)):
    dbt_sqlglot = DbtSqlglot(logger)
    columns = dbt_sqlglot.list_columns(source)
    return JSONResponse(content=columns)


@app.get(f'{BASE_ROUTE}/lineage')
async def find_lineage(
    sources: str = Query(..., description='source table names'),
    columns: str = Query(..., description='columns name'),
    show_column: bool = Query(False, description='show column lineage'),
    reverse: bool = Query(False, description='reverse lineage'),
    depth: int = Query(-1, description='depth of lineage', ge=-1),
    current_user: str = Depends(get_current_user)
):
    dbt_sqlglot = DbtSqlglot(logger, request_depth=depth)
    if show_column:
        parsed_columns = json.loads(columns)
        for source in sources.split(','):
            for column in parsed_columns.get(source, ['']):
                dbt_sqlglot.column_lineage(source, column.upper(), reverse)
    else:
        for source in sources.split(','):
            dbt_sqlglot.table_lineage(source, reverse)
    res = dbt_sqlglot.ret_edges_nodes()
    return JSONResponse(content=res)

@app.get(f'{BASE_ROUTE}/dashboard_lineage')
async def find_dashboard_lineage(
    dashboard_id: str = Query(None, description='dashboard id'),
    depth: int = Query(-1, description='depth of lineage', ge=-1),
    current_user: str = Depends(get_current_user)
):
    dbt_sqlglot = DbtSqlglot(logger, request_depth=depth)
    dbt_sqlglot.dashboard_lineage(dashboard_id)
    res = dbt_sqlglot.ret_edges_nodes()
    return JSONResponse(content=res)

@app.get(f'{BASE_ROUTE}/cte')
async def find_cte(source: str, column: str = None, current_user: str = Depends(get_current_user)):
    columns = column.split(',') if column and column != 'null' else []
    logger.info(columns)
    dbt_sqlglot = DbtSqlglot(logger)
    res = dbt_sqlglot.cte_dependency(source, columns)
    if res is None:
        return JSONResponse(status_code=404, content={'detail': 'Not found query'})
    return JSONResponse(content=res)


@app.get(f'{BASE_ROUTE}/dashboards')
async def list_dashboards(current_user: str = Depends(get_current_user)):
    looker = Looker(logger)
    result = looker.get_dashboards()

    if result['status'] == 'error':
        raise HTTPException(
            status_code=500,
            detail=result.get('message', 'Internal server error')
        )

    return JSONResponse(content=result)


# 静的ファイルの設定
static_files_path = Path(__file__).parent / 'frontend_out'
app.mount('/', StaticFiles(directory=str(static_files_path), html=True), name='static')

@cli.command()
def run_params():
    dbt_sql_glot = DbtSqlglot(logger)
    sources, selected_columns = get_diff_to_params(dbt_sql_glot)

    if len(sources) != 0:
        first_schema = dbt_sql_glot.schema_by_source(sources[0])
        converted_sources = f'schema={first_schema}&sources={parse.quote(",".join(sources))}'
        show_column = 'false'

        if len(selected_columns) != 0:
            converted_columns = urllib.parse.quote(json.dumps(selected_columns))
            additional_info = f'&activeSource={sources[0]}&selectedColumns={converted_columns}'
            converted_sources += additional_info

        print(f'http://127.0.0.1:5000/cl?{converted_sources}&showColumn={show_column}&depth=0')
    else:
        print('model files diff not found')
    run()

@cli.command()
def run(host: str = '127.0.0.1', port: int = 5000):
    import uvicorn
    uvicorn.run('dbt_column_lineage.main:app', host=host, port=port)

@cli.command()
def version():
    from dbt_column_lineage._version import __version__
    typer.echo(f'dbt-column-lineage version {__version__}')


def main():
    cli()


if __name__ == '__main__':
    main()
