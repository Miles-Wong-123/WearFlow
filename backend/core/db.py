"""PostgreSQL transactions and immutable image assets."""

import argparse
import hashlib
import os
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from PIL import Image, ImageOps, UnidentifiedImageError

from backend.core import storage


def connect():
    return psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row)


def migrate():
    with connect() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(730244017)')
        conn.execute(Path(__file__).with_name('schema.sql').read_text())


def decode_image(data):
    """Validate the raster and normalize EXIF orientation and transparency."""
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in ('JPEG', 'PNG', 'WEBP'):
                raise ValueError('请选择 JPEG、PNG 或 WebP 图片')
            if image.width * image.height > 32_000_000:
                raise ValueError('图片分辨率超过 3200 万像素')
            mime = Image.MIME[image.format]
            upright = ImageOps.exif_transpose(image)
            if 'A' in upright.getbands() or 'transparency' in upright.info:
                rgba = upright.convert('RGBA')
                rgb = Image.new('RGB', rgba.size, 'white')
                rgb.paste(rgba, mask=rgba.getchannel('A'))
            else:
                rgb = upright.convert('RGB')
            return mime, rgb
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError('图片损坏或无法读取') from exc


def jpeg(image):
    buffer = BytesIO()
    image.save(buffer, format='JPEG', quality=92)
    return buffer.getvalue()


def record_asset(conn, key, data, mime):
    digest = hashlib.sha256(data).hexdigest()
    row = conn.execute('''INSERT INTO assets(object_key, content_type, size_bytes, sha256)
                          VALUES (%s,%s,%s,%s) ON CONFLICT (object_key) DO NOTHING RETURNING id''',
                       (key, mime, len(data), digest)).fetchone()
    if row:
        return row['id']
    existing = conn.execute('SELECT id, sha256 FROM assets WHERE object_key=%s', (key,)).fetchone()
    if existing['sha256'] != digest:
        raise ValueError('图片对象版本不一致')
    return existing['id']


def save_asset(conn, data, mime, prefix):
    key = f'{prefix}/{uuid4()}'
    storage.put(key, data, mime)
    return record_asset(conn, key, data, mime)


def import_model(model_id: str, name: str, image_bytes: bytes):
    mime, image = decode_image(image_bytes)
    digest = hashlib.sha256(image_bytes).hexdigest()
    with connect() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,1))', (model_id,))
        current = conn.execute('''SELECT a.sha256 FROM models m JOIN assets a ON a.id=m.asset_id
                                  WHERE m.id=%s''', (model_id,)).fetchone()
        if current and current['sha256'] == digest:
            conn.execute('UPDATE models SET name=%s WHERE id=%s', (name, model_id))
            return
        asset = save_asset(conn, image_bytes, mime, 'models')
        image.thumbnail((240, 360), Image.Resampling.LANCZOS)
        thumb = save_asset(conn, jpeg(image), 'image/jpeg', 'thumbnails')
        conn.execute('''INSERT INTO models(id,name,asset_id,thumbnail_id) VALUES (%s,%s,%s,%s)
                        ON CONFLICT (id) DO UPDATE SET name=excluded.name, asset_id=excluded.asset_id,
                        thumbnail_id=excluded.thumbnail_id''', (model_id, name, asset, thumb))


def generation_model():
    return os.getenv('DASHSCOPE_IMAGE_MODEL') or 'qwen-image-3.0'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('migrate')
    importer = commands.add_parser('import-model')
    importer.add_argument('model_id')
    importer.add_argument('name')
    importer.add_argument('path', type=Path)
    assign = commands.add_parser('assign-legacy-wardrobe', help='assign pre-account records to their verified owner')
    assign.add_argument('email')
    args = parser.parse_args()
    migrate()
    if args.command == 'import-model':
        import_model(args.model_id, args.name, args.path.read_bytes())
    elif args.command == 'assign-legacy-wardrobe':
        with connect() as conn:
            owner = conn.execute('SELECT id FROM accounts WHERE email=%s', (args.email.strip().lower(),)).fetchone()
            if not owner:
                raise SystemExit('请先注册并验证原主人的邮箱')
            uploads = conn.execute('UPDATE uploads SET owner_id=%s WHERE owner_id IS NULL', (owner['id'],))
            tryons = conn.execute('UPDATE tryons SET owner_id=%s WHERE owner_id IS NULL', (owner['id'],))
            print(f'已归属 {uploads.rowcount} 次上传和 {tryons.rowcount} 次试穿')
