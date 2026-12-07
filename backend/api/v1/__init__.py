from fastapi import APIRouter

from . import assets, garments, health, models, tryons, uploads

router = APIRouter()
for module in (health, models, assets, garments, uploads, tryons):
    router.include_router(module.router)
