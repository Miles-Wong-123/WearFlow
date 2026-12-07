from fastapi import APIRouter

from backend.core import db
from .common import Category, asset_url

router = APIRouter()


CATEGORY_NAMES = {'top': '上装', 'bottom': '下装', 'shoes': '鞋子'}


def garment(row):
    name = ' '.join(part for part in (row['color'], row['pattern'], CATEGORY_NAMES[row['category']]) if part)
    return {**{k: row[k] for k in ('id', 'category', 'color', 'pattern', 'material')},
            'name': name, 'image_url': asset_url(row['asset_id']), 'upload_id': row['upload_id'],
            'original_url': asset_url(row['original_id'])}


@router.get('/garments')
def garments(category: Category | None = None):
    with db.connect() as conn:
        rows = conn.execute('''SELECT g.*,c.upload_id,u.original_id FROM garments g
                               JOIN candidates c ON c.id=g.candidate_id JOIN uploads u ON u.id=c.upload_id
                               WHERE (%s::text IS NULL OR g.category=%s) ORDER BY g.created_at DESC,g.id''', (category, category))
        return [garment(row) for row in rows]
