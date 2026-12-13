from typing import Literal
from fastapi import APIRouter, Depends
from auth import get_current_restaurant_id
from database import db
from services.sales_analytics import dashboard_summary, sales_report

router = APIRouter(prefix="/analytics", tags=["analytics"])

@router.get("/summary")
async def summary(rid: str = Depends(get_current_restaurant_id)):
    return await dashboard_summary(db, rid)

@router.get("/sales")
async def sales(days: Literal["7", "30", "90"] = "30", scope: Literal["all", "completed"] = "all",
                rid: str = Depends(get_current_restaurant_id)):
    return await sales_report(db, rid, int(days), scope)
