from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from backend.core import db, storage
from .common import require_row

router = APIRouter()


@router.get('/assets/{asset_id}')
def get_asset(asset_id: UUID, download: bool = False):
    with db.connect() as conn:
        row = require_row(conn.execute('SELECT * FROM assets WHERE id=%s', (asset_id,)).fetchone(),
                          '图片不存在')
    try:
        data = storage.get(row['object_key'])
    except Exception as exc:
        raise HTTPException(503, '图片存储暂不可用') from exc
    headers = {'Cache-Control': 'private, max-age=31536000, immutable', 'X-Content-Type-Options': 'nosniff'}
    if download:
        ext = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}[row['content_type']]
        headers['Content-Disposition'] = f'attachment; filename="wearflow-{asset_id}.{ext}"'
    return Response(data, media_type=row['content_type'], headers=headers)
