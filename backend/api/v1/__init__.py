from fastapi import APIRouter, Depends

from backend.core.accounts import check_browser_request, current_account
from . import assets, auth, garments, health, models, tryons, uploads, preview_layers

router = APIRouter(dependencies=[Depends(check_browser_request)])
router.include_router(health.router)
router.include_router(auth.router)
for module in (models, assets, garments, uploads, tryons, preview_layers):
    router.include_router(module.router, dependencies=[Depends(current_account)])
