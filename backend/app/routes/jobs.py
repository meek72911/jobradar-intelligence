from fastapi import APIRouter, Depends

from ..adapters.ashby import run_ashby_discovery
from ..core.auth import current_user_id, require_user
from ..workers.discovery import (
    harvest_form_maps,
    run_greenhouse_discovery,
    run_lever_discovery,
)
from ..workers.matching import run_matching
from ..workers.sourcing import run_sourcing
from ..workers.workday_discovery import run_workday_discovery

router = APIRouter()


@router.post("/sourcing/run")
async def sourcing_run(uid: str = Depends(current_user_id)):
    return await run_sourcing()


@router.post("/discovery/run/greenhouse")
async def disco_gh(uid: str = Depends(current_user_id)):
    return await run_greenhouse_discovery()


@router.post("/discovery/run/lever")
async def disco_lever(uid: str = Depends(current_user_id)):
    return await run_lever_discovery()


@router.post("/discovery/run/ashby")
async def disco_ashby(uid: str = Depends(current_user_id)):
    return await run_ashby_discovery()


@router.post("/discovery/run/workday")
async def disco_workday(uid: str = Depends(current_user_id)):
    return await run_workday_discovery()


@router.post("/discovery/harvest-forms")
async def harvest(uid: str = Depends(current_user_id)):
    """H1+H2: form schemas into company_form_maps — no browser needed."""
    return await harvest_form_maps()


@router.post("/matching/run/{user_id}")
async def matching_run(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    await run_matching(user_id)
    return {"ok": True, "user_id": user_id}
