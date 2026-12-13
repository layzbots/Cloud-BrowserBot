from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas import NavigateRequest, NewTabRequest, TabActionRequest, TabOut
from app.security import get_current_user
from app.services.browser_runtime import runtime_manager

router = APIRouter(prefix="/tabs", tags=["tabs"])


@router.get("", response_model=List[TabOut])
async def list_tabs(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    tabs = await runtime_manager.list_tabs(db, browser)
    return [TabOut(**t) for t in tabs]


@router.post("/new", response_model=TabOut)
async def create_tab(
    body: NewTabRequest, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    tab = await runtime_manager.new_tab(db, user, browser, url=body.url)
    return TabOut(**tab)


@router.post("/{tab_id}/close")
async def close_tab(tab_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    await runtime_manager.close_tab(db, user, browser, tab_id)
    return {"ok": True, "closed_tab_id": tab_id}


@router.post("/{tab_id}/switch", response_model=TabOut)
async def switch_tab(tab_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    tab = await runtime_manager.switch_tab(db, browser, tab_id)
    return TabOut(**tab)


@router.post("/navigate", response_model=TabOut)
async def navigate(
    body: NavigateRequest, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    tab = await runtime_manager.navigate_tab(
        db, user, browser, url=body.url, tab_id=body.tab_id, new_tab=body.new_tab
    )
    return TabOut(**tab)


@router.post("/{tab_id}/action", response_model=TabOut)
async def tab_action(
    tab_id: str,
    body: TabActionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    tab = await runtime_manager.tab_action(db, browser, tab_id, body.action)
    return TabOut(**tab)
