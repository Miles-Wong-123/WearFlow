import hmac
import secrets
from uuid import UUID

import psycopg
from PIL import Image, ImageOps
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, EmailStr, Field

from backend.core import db
from backend.core.accounts import Owner, COOKIE, current_account, issue_session, signing_key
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


class VerifiedCredentials(Credentials):
    code: str = Field(pattern=r'^[0-9]{6}$')
    password: str = Field(min_length=8, max_length=128)


class Registration(VerifiedCredentials):
    username: str | None = Field(default=None, max_length=32)


def rate_limit(key, maximum, minutes):
    with db.connect() as conn:
        conn.execute('DELETE FROM auth_limits WHERE resets_at<=now()')
        row = conn.execute('''INSERT INTO auth_limits(key,attempts,resets_at)
            VALUES (%s,1,now()+make_interval(mins => %s)) ON CONFLICT (key)
            DO UPDATE SET attempts=auth_limits.attempts+1 RETURNING attempts''', (key, minutes)).fetchone()
    if row['attempts'] > maximum:
        raise HTTPException(429, '操作过于频繁，请稍后再试')


def code_digest(email, code, purpose):
    return hmac.digest(signing_key().encode(), f'{purpose}:{email}:{code}'.encode(), 'sha256').hex()


def deliver_code(email, request, purpose):
    rate_limit('mail-ip:' + request.client.host, 20, 60)
    rate_limit('mail-address:' + email, 5, 60)
    code = f'{secrets.randbelow(1_000_000):06d}'
    with db.connect() as conn:
        conn.execute("DELETE FROM registration_codes WHERE issued_at < now()-interval '10 minutes'")
        # Serialize registration and resends for the same address, including the first request.
        conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,4))', (email,))
        existing = conn.execute('SELECT id FROM accounts WHERE email=%s', (email,)).fetchone()
        if purpose == 'registration' and existing:
            raise HTTPException(409, '该邮箱已注册，请登录')
        if purpose == 'reset' and not existing:
            return {'sent': True}
        row = conn.execute('''INSERT INTO registration_codes(email,digest,purpose) VALUES (%s,%s,%s)
            ON CONFLICT (email) DO UPDATE SET digest=excluded.digest,purpose=excluded.purpose,issued_at=now(),attempts=0
            WHERE registration_codes.issued_at <= now()-interval '60 seconds' RETURNING email''',
            (email, code_digest(email, code, purpose), purpose)).fetchone()
        if not row:
            raise HTTPException(429, '请在 60 秒后重新发送')
        mail.send_code(email, code, '注册' if purpose == 'registration' else '重置密码')
    return {'sent': True}


@router.post('/code')
def send_registration_code(body: Address, request: Request):
    return deliver_code(body.normalized, request, 'registration')


@router.post('/reset-code')
def send_reset_code(body: Address, request: Request):
    return deliver_code(body.normalized, request, 'reset')


def consume_code(conn, email, code, purpose):
    row = conn.execute('''UPDATE registration_codes SET attempts=attempts+1
        WHERE email=%s AND purpose=%s AND attempts<5 AND issued_at>now()-interval '10 minutes'
        RETURNING digest''', (email, purpose)).fetchone()
    if not row or not hmac.compare_digest(row['digest'], code_digest(email, code, purpose)):
        return False
    conn.execute('DELETE FROM registration_codes WHERE email=%s', (email,))
    return True


@router.post('/register', status_code=201)
def register(body: Registration):
    email = body.normalized
    with db.connect() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,4))', (email,))
        if conn.execute('SELECT id FROM accounts WHERE email=%s', (email,)).fetchone():
            raise HTTPException(409, '该邮箱已注册，请登录')
        valid = consume_code(conn, email, body.code, 'registration')
        if valid:
            password_hash = passwords.hash(body.password)
            username = (body.username or '').strip()
            if username:
                account = conn.execute('''INSERT INTO accounts(email,password_hash,username) VALUES (%s,%s,%s)
                    ON CONFLICT (username) DO NOTHING RETURNING username''', (email, password_hash, username)).fetchone()
                if not account:
                    raise HTTPException(409, '用户名已被使用，请换一个')
            else:
                # A user may have chosen an upcoming numbered name. Advance the sequence until one is free.
                while True:
                    account = conn.execute('''INSERT INTO accounts(email,password_hash) VALUES (%s,%s)
                        ON CONFLICT (username) DO NOTHING RETURNING username''', (email, password_hash)).fetchone()
                    if account:
                        break
    if not valid:
        raise HTTPException(400, '验证码无效或已过期')
    return {'email': email, 'username': account['username']}


@router.post('/reset-password')
def reset_password(body: VerifiedCredentials):
    email = body.normalized
    with db.connect() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,4))', (email,))
        valid = consume_code(conn, email, body.code, 'reset')
        if valid:
            account = conn.execute('UPDATE accounts SET password_hash=%s WHERE email=%s RETURNING id',
                                   (passwords.hash(body.password), email)).fetchone()
            conn.execute('DELETE FROM account_sessions WHERE account_id=%s', (account['id'],))
            conn.execute('DELETE FROM auth_limits WHERE key=%s', ('login-address:' + email,))
    if not valid:
        raise HTTPException(400, '验证码无效或已过期')
    return {'email': email}


@router.post('/login')
def login(body: Credentials, request: Request, response: Response):
    email = body.normalized
    rate_limit('login-ip:' + request.client.host, 100, 15)
    rate_limit('login-address:' + email, 15, 15)
    with db.connect() as conn:
        account = conn.execute('SELECT id,password_hash,username,avatar_version,email FROM accounts WHERE email=%s FOR SHARE', (email,)).fetchone()
        if not account:
            raise HTTPException(401, '用户不存在')
        try:
            passwords.verify(account['password_hash'], body.password)
        except VerifyMismatchError:
            raise HTTPException(401, '密码错误') from None
        conn.execute('DELETE FROM account_sessions WHERE expires_at<=now()')
        issue_session(conn, account['id'], response, request)
    return profile(account)


def profile(account):
    data = {'email': account['email'], 'username': account['username']}
    if version := account['avatar_version']:
        data['avatar_url'] = f'/api/v1/auth/avatar/{version}'
    return data


@router.get('/session')
def session(account=Depends(current_account)):
    return profile(account)


class ProfileEdit(BaseModel):
    username: str = Field(min_length=1, max_length=32)


@router.patch('/profile')
def edit_profile(body: ProfileEdit, owner: Owner):
    name = body.username.strip()
    if not name or not name.isprintable():
        raise HTTPException(422, '请填写有效的用户名')
    try:
        with db.connect() as conn:
            account = conn.execute("""UPDATE accounts SET username=%s WHERE id=%s
                RETURNING email,username,avatar_version""", (name, owner)).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, '用户名已被使用，请换一个') from None
    return profile(account)


@router.post('/avatar')
def upload_avatar(file: UploadFile, owner: Owner):
    limit = 20 * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, '图片超过 20 MiB')
    try:
        _, image = db.decode_image(data)
    except (ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, '请选择有效的头像图片') from exc
    # Keep a single cropped JPEG per account. No original, location metadata or AI job.
    size = min(384, *image.size)
    avatar = db.jpeg(ImageOps.fit(image, (size, size), Image.Resampling.LANCZOS))
    with db.connect() as conn:
        account = conn.execute("""UPDATE accounts SET avatar_jpeg=%s,avatar_version=gen_random_uuid()
            WHERE id=%s RETURNING email,username,avatar_version""", (avatar, owner)).fetchone()
    return profile(account)


@router.get('/avatar/{version}')
def avatar(version: UUID, owner: Owner):
    with db.connect() as conn:
        row = conn.execute('SELECT avatar_jpeg FROM accounts WHERE id=%s AND avatar_version=%s',
                           (owner, version)).fetchone()
    if not row:
        raise HTTPException(404, '头像不存在')
    return Response(row['avatar_jpeg'], media_type='image/jpeg')


@router.post('/logout')
def logout(response: Response, account=Depends(current_account)):
    with db.connect() as conn:
        conn.execute('DELETE FROM account_sessions WHERE id=%s', (account['session_id'],))
    response.delete_cookie(COOKIE, path='/', httponly=True, samesite='strict')
    return {'ok': True}
