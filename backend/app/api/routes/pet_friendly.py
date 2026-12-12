from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from app.api.deps import get_current_user


router = APIRouter(prefix="/pet-friendly", tags=["pet-friendly"])
CATALOG_PATH = Path("/data/pet-friendly-preview.json")


@router.get("/catalog", response_class=FileResponse, dependencies=[Depends(get_current_user)])
def get_pet_friendly_catalog():
    if not CATALOG_PATH.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Map catalog is not configured")
    return FileResponse(
        CATALOG_PATH,
        media_type="application/json",
        headers={"Cache-Control": "private, no-store"},
    )
