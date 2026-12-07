from fastapi import APIRouter

from . import assets, garments, health, models, tryons, uploads, preview_layers

router = APIRouter()
for module in (health, models, assets, garments, uploads, tryons, preview_layers):
    router.include_router(module.router)
