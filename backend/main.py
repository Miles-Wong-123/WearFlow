from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.api.v1 import router
from backend.core import db


@asynccontextmanager
async def lifespan(app):
    db.migrate()
    yield


app = FastAPI(title='WearFlow', lifespan=lifespan)
app.include_router(router, prefix='/api/v1')
# Existing bookmarks and in-flight browser sessions still use the previous URLs.
app.include_router(router, prefix='/api', include_in_schema=False)

for static_root in (Path('/app/static'), Path(__file__).resolve().parents[1] / 'frontend/dist'):
    if (static_root / 'index.html').is_file():
        app.mount('/', StaticFiles(directory=static_root, html=True), name='workbench')
        break
