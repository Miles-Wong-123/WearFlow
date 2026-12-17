from fastapi import APIRouter

from backend.core import db, starter
from backend.core.model_catalog import MODELS
from .common import asset_url

router = APIRouter()


@router.get('/models')
def models():
    with db.connect() as conn:
        rows = conn.execute('''SELECT m.id,m.name,m.asset_id,m.thumbnail_id,a.object_key
                               FROM models m JOIN assets a ON a.id=m.asset_id
                               WHERE m.id = ANY(%s) ORDER BY m.created_at,m.id''',
                            (list(MODELS),))
        return [dict(id=r['id'], name=r['name'], image_url=asset_url(r['asset_id']),
                     thumbnail_url=asset_url(r['thumbnail_id']),
                     pose=starter.STANDING if r['object_key'] == starter.STANDING_ASSETS[r['id']] else None) for r in rows]
