from typing import Literal

from fastapi import HTTPException

Category = Literal['top', 'bottom', 'shoes']


def asset_url(asset_id):
    return f'/api/v1/assets/{asset_id}' if asset_id else None


def require_row(row, detail):
    if not row:
        raise HTTPException(404, detail)
    return row

Audience = Literal['men', 'women', 'unisex']
MODEL_AUDIENCES = {'young-man': 'men', 'young-woman': 'women'}


def compatible(model_id, audience):
    return audience == 'unisex' or MODEL_AUDIENCES.get(model_id) == audience


def require_compatible(model_id, audience):
    if not compatible(model_id, audience):
        raise HTTPException(422, '这件衣物不适用于当前模特')
