"""Install bundled studio photographs once, and give each wardrobe its own starter garment IDs."""
import json
from io import BytesIO
from pathlib import Path

from PIL import Image

from backend.core import db, storage
from backend.core.model_catalog import MODELS

VERSION = 'v1'
MEDIA = Path(__file__).resolve().parents[1] / 'starter_media'
COMMUNITY = 'community-v1'
STANDING = 'standing-v1'
STANDING_ASSETS = {'young-man': f'starter/{VERSION}/young-man.webp',
                   'young-woman': f'starter/{STANDING}/young-woman.webp'}
COMMUNITY_ITEMS = json.loads((MEDIA / COMMUNITY / 'catalog.json').read_text())
CATALOG = (
    ('breton', '海军条纹上衣', 'top', '米白', '藏蓝条纹'),
    ('sage', '鼠尾草绿上衣', 'top', '鼠尾草绿', '纯色'),
    ('indigo', '靛蓝长裤', 'bottom', '靛蓝', '纯色'),
    ('sand', '沙色长裤', 'bottom', '沙色', '纯色'),
    ('chalk', '米白拼底休闲鞋', 'shoes', '米白', '棕色鞋底'),
    ('graphite', '石墨灰休闲鞋', 'shoes', '石墨灰', '浅色鞋底'),
)


def store(conn, filename, data, mime, version=VERSION):
    key = f'starter/{version}/{filename}'
    storage.put(key, data, mime)
    return db.record_asset(conn, key, data, mime)


def install():
    with db.connect() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(730244018)')
        installed = {row['version'] for row in conn.execute('SELECT version FROM starter_releases')}
        if VERSION not in installed:
            install_models(conn, MEDIA / VERSION)
        # Use the original assets even if an operator has since changed a model photo.
        for version in (VERSION, COMMUNITY):
            if version in installed:
                continue
            items = CATALOG if version == VERSION else (
                (slug, name, slot, color, '') for slug, (name, slot, color) in COMMUNITY_ITEMS.items())
            install_items(conn, version, items)
            if version == COMMUNITY:
                refresh_starters(conn)
            conn.execute('INSERT INTO starter_releases(version) VALUES (%s)', (version,))

        if STANDING not in installed:
            install_standing_pose(conn)
            conn.execute('INSERT INTO starter_releases(version) VALUES (%s)', (STANDING,))


def install_standing_pose(conn):
    """Keep historical photos intact and never replace a custom studio portrait."""
    data = (MEDIA / STANDING / 'young-woman.webp').read_bytes()
    photo = store(conn, 'young-woman.webp', data, 'image/webp', STANDING)
    with Image.open(BytesIO(data)) as image:
        image.thumbnail((240, 360), Image.Resampling.LANCZOS)
        thumb = store(conn, 'young-woman-thumbnail.jpg', db.jpeg(image), 'image/jpeg', STANDING)
    old = conn.execute('SELECT id FROM assets WHERE object_key=%s', (f'starter/{VERSION}/young-woman.webp',)).fetchone()
    conn.execute("""UPDATE models SET asset_id=%s,thumbnail_id=%s WHERE id='young-woman' AND asset_id=%s""",
                 (photo, thumb, old['id']))
    # Both figures occupy the same 768 × 1152 canvas. Share the exact image URL, including boot variants.
    conn.execute("""UPDATE starter_layers w SET model_asset_id=%s, image_url=m.image_url
                    FROM starter_layers m JOIN assets a ON m.model_asset_id=a.id
                    WHERE w.model_asset_id=%s AND w.garment_asset_id=m.garment_asset_id AND a.object_key=%s""",
                 (photo, old['id'], STANDING_ASSETS['young-man']))


def install_models(conn, root):
    for model_id, (name, _) in MODELS.items():
        photo = (root / f'{model_id}.webp').read_bytes()
        asset = store(conn, f'{model_id}.webp', photo, 'image/webp')
        with Image.open(BytesIO(photo)) as image:
            image.thumbnail((240, 360), Image.Resampling.LANCZOS)
            thumbnail = store(conn, f'{model_id}-thumbnail.jpg', db.jpeg(image), 'image/jpeg')
        conn.execute('''INSERT INTO models(id,name,asset_id,thumbnail_id) VALUES (%s,%s,%s,%s)
            ON CONFLICT (id) DO UPDATE SET asset_id=excluded.asset_id,thumbnail_id=excluded.thumbnail_id''',
            (model_id, name, asset, thumbnail))


def install_items(conn, version, items):
    root = MEDIA / version
    models = {m: conn.execute('SELECT id FROM assets WHERE object_key=%s',
                              (f'starter/{VERSION}/{m}.webp',)).fetchone()['id'] for m in MODELS}
    for slug, name, category, color, pattern in items:
        filename = f'{slug}.webp'
        asset = store(conn, filename, (root / filename).read_bytes(), 'image/webp', version)
        conn.execute('''INSERT INTO starter_items(asset_id,name,category,color,pattern,community_key)
                        VALUES (%s,%s,%s,%s,%s,%s)''',
                     (asset, name, category, color, pattern, slug if version == COMMUNITY else None))
        for model_id, model_asset in models.items():
            layer = f'{model_id}-{slug}.webp'
            if not (root / layer).is_file():
                raise FileNotFoundError(layer)
            conn.execute('INSERT INTO starter_layers(model_asset_id,garment_asset_id,image_url) VALUES (%s,%s,%s)',
                         (model_asset, asset, f'/starter/{version}/{layer}'))


def refresh_starters(conn):
    # Preserve original asset IDs and historical snapshots. New try-ons use the corrected catalog photos.
    for slug, *_ in CATALOG:
        filename = f'{slug}.webp'
        photo = store(conn, filename, (MEDIA / COMMUNITY / filename).read_bytes(), 'image/webp', COMMUNITY)
        item = conn.execute('''UPDATE starter_items SET product_id=%s
            WHERE asset_id=(SELECT id FROM assets WHERE object_key=%s) RETURNING asset_id''',
            (photo, f'starter/{VERSION}/{filename}')).fetchone()
        if slug in ('chalk', 'graphite'):
            for model in MODELS:
                conn.execute('''UPDATE starter_layers SET image_url=%s WHERE garment_asset_id=%s
                    AND model_asset_id=(SELECT id FROM assets WHERE object_key=%s)''',
                    (f'/starter/{COMMUNITY}/{model}-{slug}.webp', item['asset_id'], f'starter/{VERSION}/{model}.webp'))


def provision(conn, owner, community_keys=()):
    # Only newly inserted uploads create candidates and garments, all in one transaction.
    conn.execute('''WITH added AS (
        INSERT INTO uploads(owner_id,original_id,starter_asset_id,mode,status)
        SELECT %s,s.asset_id,s.asset_id,'manual','ready' FROM starter_items s
        WHERE (s.community_key IS NULL OR s.community_key = ANY(%s::text[]))
        AND NOT EXISTS (SELECT 1 FROM uploads u WHERE u.owner_id=%s AND u.starter_asset_id=s.asset_id)
        ORDER BY s.asset_id ON CONFLICT (owner_id,starter_asset_id) DO NOTHING RETURNING id,starter_asset_id
    ), candidates_added AS (
        INSERT INTO candidates(upload_id,asset_id,ordinal,category,color,pattern,audience)
        SELECT a.id,s.asset_id,0,s.category,s.color,s.pattern,'unisex' FROM added a
        JOIN starter_items s ON s.asset_id=a.starter_asset_id
        RETURNING id,asset_id,category,color,pattern,audience
    )
    INSERT INTO garments(candidate_id,asset_id,category,color,pattern,audience)
    SELECT id,asset_id,category,color,pattern,audience FROM candidates_added''', (owner, list(community_keys), owner))
