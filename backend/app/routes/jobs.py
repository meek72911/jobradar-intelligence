from fastapi import APIRouter, Depends, HTTPException

from ..core.auth import current_user_id, require_user
from ..workers.matching import run_matching

router = APIRouter()


@router.post("/sourcing/run")
@router.post("/discovery/run/greenhouse")
@router.post("/discovery/run/lever")
@router.post("/discovery/run/ashby")
@router.post("/discovery/run/workday")
@router.post("/discovery/harvest-forms")
async def retired_board_source(uid: str = Depends(current_user_id)):
    raise HTTPException(
        410, "Only direct employer careers pages are used for new jobs."
    )


@router.post("/matching/run/{user_id}")
async def matching_run(user_id: str, uid: str = Depends(current_user_id)):
    require_user(user_id, uid)
    await run_matching(user_id)
    return {"ok": True, "user_id": user_id}
