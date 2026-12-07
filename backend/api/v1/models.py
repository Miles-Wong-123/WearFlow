from fastapi import APIRouter

from backend.core import db
from backend.core.model_catalog import MODELS
from .common import asset_url

router = APIRouter()


@router.get('/models')
def models():
    with db.connect() as conn:
        rows = conn.execute('SELECT id,name,asset_id,thumbnail_id FROM models WHERE id = ANY(%s) ORDER BY created_at,id',
                            (list(MODELS),))
        return [dict(id=r['id'], name=r['name'], image_url=asset_url(r['asset_id']),
                     thumbnail_url=asset_url(r['thumbnail_id'])) for r in rows]
