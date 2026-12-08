import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field

from backend.core import db
from backend.core.accounts import COOKIE, current_account, issue_session, signing_key
from backend.services import mail

router = APIRouter(prefix='/auth')
passwords = PasswordHasher()


class Address(BaseModel):
    email: EmailStr

    @property
    def normalized(self):
        return str(self.email).lower()


class Credentials(Address):
    password: str = Field(min_length=1, max_length=128)


class Registration(Credentials):
    code: str = Field(pattern=r'^[0-9]{6}$')
    password: str = Field(min_length=8, max_length=128)


def rate_limit(key, maximum, minutes):
    with db.connect() as conn:
        conn.execute('DELETE FROM auth_limits WHERE resets_at<=now()')
        row = conn.execute('''INSERT INTO auth_limits(key,attempts,resets_at)
            VALUES (%s,1,now()+make_interval(mins => %s)) ON CONFLICT (key)
            DO UPDATE SET attempts=auth_limits.attempts+1 RETURNING attempts''', (key, minutes)).fetchone()
    if row['attempts'] > maximum:
        raise HTTPException(429, '操作过于频繁，请稍后再试')


def code_digest(email, code):
    return hmac.digest(signing_key().encode(), f'registration:{email}:{code}'.encode(), 'sha256').hex()


@router.post('/code')
def send_code(body: Address, request: Request):
    email = body.normalized
    rate_limit('mail-ip:' + request.client.host, 20, 60)
    rate_limit('mail-address:' + email, 5, 60)
    code = f'{secrets.randbelow(1_000_000):06d}'
    with db.connect() as conn:
        conn.execute("DELETE FROM registration_codes WHERE issued_at < now()-interval '10 minutes'")
        # Serialize registration and resends for the same address, including the first request.
        conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,4))', (email,))
        if conn.execute('SELECT id FROM accounts WHERE email=%s', (email,)).fetchone():
            raise HTTPException(409, '该邮箱已注册，请登录')
        row = conn.execute('''INSERT INTO registration_codes(email,digest) VALUES (%s,%s)
            ON CONFLICT (email) DO UPDATE SET digest=excluded.digest,issued_at=now(),attempts=0
            WHERE registration_codes.issued_at <= now()-interval '60 seconds' RETURNING email''',
            (email, code_digest(email, code))).fetchone()
        if not row:
            raise HTTPException(429, '请在 60 秒后重新发送')
        mail.send_registration_code(email, code)
    return {'sent': True}


@router.post('/register', status_code=201)
def register(body: Registration):
    email = body.normalized
    with db.connect() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,4))', (email,))
        if conn.execute('SELECT id FROM accounts WHERE email=%s', (email,)).fetchone():
            raise HTTPException(409, '该邮箱已注册，请登录')
        row = conn.execute('''UPDATE registration_codes SET attempts=attempts+1
            WHERE email=%s AND attempts<5 AND issued_at>now()-interval '10 minutes' RETURNING digest''',
            (email,)).fetchone()
        valid = row and hmac.compare_digest(row['digest'], code_digest(email, body.code))
        if valid:
            conn.execute('INSERT INTO accounts(email,password_hash) VALUES (%s,%s)', (email, passwords.hash(body.password)))
            conn.execute('DELETE FROM registration_codes WHERE email=%s', (email,))
    if not valid:
        raise HTTPException(400, '验证码无效或已过期')
    return {'email': email}


@router.post('/login')
def login(body: Credentials, request: Request, response: Response):
    email = body.normalized
    rate_limit('login-ip:' + request.client.host, 100, 15)
    rate_limit('login-address:' + email, 15, 15)
    with db.connect() as conn:
        account = conn.execute('SELECT id,password_hash FROM accounts WHERE email=%s', (email,)).fetchone()
        if not account:
            raise HTTPException(401, '用户不存在')
        try:
            passwords.verify(account['password_hash'], body.password)
        except VerifyMismatchError:
            raise HTTPException(401, '密码错误') from None
        conn.execute('DELETE FROM account_sessions WHERE expires_at<=now()')
        issue_session(conn, account['id'], response, request)
    return {'email': email}


@router.get('/session')
def session(account=Depends(current_account)):
    return {'email': account['email']}


@router.post('/logout')
def logout(response: Response, account=Depends(current_account)):
    with db.connect() as conn:
        conn.execute('DELETE FROM account_sessions WHERE id=%s', (account['session_id'],))
    response.delete_cookie(COOKIE, path='/', httponly=True, samesite='strict')
    return {'ok': True}
