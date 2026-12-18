import os
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request

from backend.core import db

COOKIE = 'aida_session'
ISSUER = 'aida'
SESSION_SECONDS = 7 * 24 * 3600


def signing_key():
    key = os.getenv('JWT_SECRET', '')
    if len(key.encode()) < 32:
        raise HTTPException(503, '账号服务尚未配置')
    return key


def check_write_request(request: Request):
    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        return
    origin = request.headers.get('origin')
    expected = os.getenv('APP_ORIGIN') or str(request.base_url).rstrip('/')
    if (request.headers.get('x-aida-request') != '1'
            or request.headers.get('sec-fetch-site') == 'cross-site'
            or (origin is not None and origin != expected.rstrip('/'))):
        raise HTTPException(403, '请求来源或请求头无效')


def issue_session(conn, account_id, response, request):
    now = int(datetime.now(timezone.utc).timestamp())
    expiry = now + SESSION_SECONDS
    session = conn.execute('INSERT INTO account_sessions(account_id,expires_at) VALUES (%s,to_timestamp(%s)) RETURNING id',
                           (account_id, expiry)).fetchone()
    token = jwt.encode({'iss': ISSUER, 'sub': str(account_id), 'jti': str(session['id']),
                        'iat': now, 'exp': expiry}, signing_key(), algorithm='HS256')
    local_http = (request.url.scheme == 'http' and request.url.hostname in ('localhost', '127.0.0.1', '::1')
                  and not os.getenv('APP_ORIGIN', '').startswith('https://'))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=not local_http,
                        samesite='strict', path='/')


def current_account(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        try:
            claims = jwt.decode(token, signing_key(), algorithms=['HS256'], issuer=ISSUER,
                                options={'require': ['sub', 'jti', 'iat', 'exp', 'iss']})
            account_id, session_id = UUID(claims['sub']), UUID(claims['jti'])
        except (jwt.InvalidTokenError, ValueError, TypeError):
            raise HTTPException(401, '请重新登录') from None
        with db.connect() as conn:
            row = conn.execute('''SELECT a.id,a.email,a.username,a.avatar_version,s.id AS session_id FROM accounts a
                JOIN account_sessions s ON s.account_id=a.id
                WHERE a.id=%s AND s.id=%s AND s.expires_at>now()''', (account_id, session_id)).fetchone()
        if row:
            return row
    raise HTTPException(401, '请登录')


def owner_id(account=Depends(current_account)) -> UUID:
    return account['id']


Owner = Annotated[UUID, Depends(owner_id)]
