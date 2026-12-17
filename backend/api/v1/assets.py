from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from backend.core.accounts import Owner
from backend.core.model_catalog import MODELS
from backend.core import db, storage
from .common import require_row

router = APIRouter()


@router.get('/assets/{asset_id}')
def get_asset(asset_id: UUID, owner: Owner, download: bool = False):
    with db.connect() as conn:
        row = require_row(conn.execute('''SELECT a.* FROM assets a WHERE a.id=%(asset)s AND (
            EXISTS (SELECT 1 FROM models WHERE id=ANY(%(models)s) AND a.id IN (asset_id,thumbnail_id))
            OR EXISTS (SELECT 1 FROM uploads WHERE original_id=a.id AND owner_id=%(owner)s)
            OR EXISTS (SELECT 1 FROM starter_items s JOIN uploads u ON u.starter_asset_id=s.asset_id
                       WHERE s.product_id=a.id AND u.owner_id=%(owner)s)
            OR EXISTS (SELECT 1 FROM candidates c JOIN uploads u ON u.id=c.upload_id
                       WHERE c.asset_id=a.id AND u.owner_id=%(owner)s)
            OR EXISTS (SELECT 1 FROM tryons WHERE a.id IN (result_id,model_asset_id) AND owner_id=%(owner)s)
            OR EXISTS (SELECT 1 FROM preview_layers l JOIN tryons t ON t.id=l.source_id
                       WHERE l.layer_asset_id=a.id AND t.owner_id=%(owner)s))''', {'asset': asset_id, 'owner': owner, 'models': list(MODELS)}).fetchone(),
                          '图片不存在')
    try:
        data = storage.get(row['object_key'])
    except Exception as exc:
        raise HTTPException(503, '图片存储暂不可用') from exc
    headers = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'}
    if download:
        ext = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}[row['content_type']]
        headers['Content-Disposition'] = f'attachment; filename="aida-{asset_id}.{ext}"'
    return Response(data, media_type=row['content_type'], headers=headers)
