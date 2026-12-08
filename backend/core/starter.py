"""Install bundled studio photographs once, and give each wardrobe its own starter garment IDs."""
from io import BytesIO
from pathlib import Path

from PIL import Image

from backend.core import db, storage
from backend.core.model_catalog import MODELS

VERSION = 'v1'
MEDIA = Path(__file__).resolve().parents[1] / 'starter_media'
CATALOG = (
    ('breton', '海军条纹上衣', 'top', '米白', '藏蓝条纹'),
    ('sage', '鼠尾草绿上衣', 'top', '鼠尾草绿', '纯色'),
    ('indigo', '靛蓝长裤', 'bottom', '靛蓝', '纯色'),
    ('sand', '沙色长裤', 'bottom', '沙色', '纯色'),
    ('chalk', '米白拼底休闲鞋', 'shoes', '米白', '棕色鞋底'),
    ('graphite', '石墨灰休闲鞋', 'shoes', '石墨灰', '浅色鞋底'),
)


def store(conn, filename, data, mime):
    key = f'starter/{VERSION}/{filename}'
    storage.put(key, data, mime)
    return db.record_asset(conn, key, data, mime)


def install():
    root = MEDIA / VERSION
    with db.connect() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(730244018)')
        if conn.execute('SELECT 1 FROM starter_releases WHERE version=%s', (VERSION,)).fetchone():
            return
        model_assets = {}
        for model_id, (name, _) in MODELS.items():
            photo = (root / f'{model_id}.webp').read_bytes()
            asset = store(conn, f'{model_id}.webp', photo, 'image/webp')
            with Image.open(BytesIO(photo)) as image:
                image.thumbnail((240, 360), Image.Resampling.LANCZOS)
                thumbnail = store(conn, f'{model_id}-thumbnail.jpg', db.jpeg(image), 'image/jpeg')
            conn.execute('''INSERT INTO models(id,name,asset_id,thumbnail_id) VALUES (%s,%s,%s,%s)
                ON CONFLICT (id) DO UPDATE SET asset_id=excluded.asset_id,thumbnail_id=excluded.thumbnail_id''',
                (model_id, name, asset, thumbnail))
            model_assets[model_id] = asset

        for slug, name, category, color, pattern in CATALOG:
            filename = f'{slug}.webp'
            asset = store(conn, filename, (root / filename).read_bytes(), 'image/webp')
            conn.execute('INSERT INTO starter_items VALUES (%s,%s,%s,%s,%s)', (asset, name, category, color, pattern))
            for model_id, model_asset in model_assets.items():
                layer = f'{model_id}-{slug}.webp'
                if not (root / layer).is_file():
                    raise FileNotFoundError(root / layer)
                conn.execute('INSERT INTO starter_layers(model_asset_id,garment_asset_id,image_url) VALUES (%s,%s,%s)',
                             (model_asset, asset, f'/starter/{VERSION}/{layer}'))
        conn.execute('INSERT INTO starter_releases(version) VALUES (%s)', (VERSION,))


def provision(conn, owner):
    # Only newly inserted uploads create candidates and garments, all in one transaction.
    conn.execute('''WITH added AS (
        INSERT INTO uploads(owner_id,original_id,starter_asset_id,mode,status)
        SELECT %s,s.asset_id,s.asset_id,'manual','ready' FROM starter_items s
        WHERE NOT EXISTS (SELECT 1 FROM uploads u WHERE u.owner_id=%s AND u.starter_asset_id=s.asset_id)
        ORDER BY s.asset_id ON CONFLICT (owner_id,starter_asset_id) DO NOTHING RETURNING id,starter_asset_id
    ), candidates_added AS (
        INSERT INTO candidates(upload_id,asset_id,ordinal,category,color,pattern,audience)
        SELECT a.id,s.asset_id,0,s.category,s.color,s.pattern,'unisex' FROM added a
        JOIN starter_items s ON s.asset_id=a.starter_asset_id
        RETURNING id,asset_id,category,color,pattern,audience
    )
    INSERT INTO garments(candidate_id,asset_id,category,color,pattern,audience)
    SELECT id,asset_id,category,color,pattern,audience FROM candidates_added''', (owner, owner))
