import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api.v1 import router
from backend.core import db, starter


@asynccontextmanager
async def lifespan(app):
    db.migrate()
    starter.install()
    yield


app = FastAPI(title='AI 搭，上爱搭', lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.startswith(('/api/auth/', '/api/v1/auth/')):
        if any(error['loc'] == ('body', 'username') for error in exc.errors()):
            return JSONResponse({'detail': '用户名须为 32 个字符以内的文本'}, status_code=422)
        return JSONResponse({'detail': '请检查邮箱、密码和验证码的格式'}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.middleware('http')
async def browser_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers['Content-Security-Policy'] = "frame-ancestors 'none'"
    response.headers['X-Content-Type-Options'] = 'nosniff'
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'private, no-store'
    if request.url.path.startswith('/starter/') and response.status_code == 200:
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    return response


app.include_router(router, prefix='/api/v1')
# Existing bookmarks and in-flight browser sessions still use the previous URLs.
app.include_router(router, prefix='/api', include_in_schema=False)

mimetypes.add_type('image/webp', '.webp')
app.mount('/starter', StaticFiles(directory=starter.MEDIA), name='starter-media')

for static_root in (Path('/app/static'), Path(__file__).resolve().parents[1] / 'frontend/dist'):
    if (static_root / 'index.html').is_file():
        app.mount('/', StaticFiles(directory=static_root, html=True), name='workbench')
        break
