from fastapi import APIRouter, Depends, Form, Request, status, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from app.core.database import get_collection
from app.models.experience import ActivityExperience, ActivityDetails
from app.core.auth import require_admin
import logging

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
logger = logging.getLogger(__name__)

@router.get("/activity/modal", response_class=HTMLResponse)
async def get_activity_modal(request: Request, vendor_id: str, admin: dict = Depends(require_admin)):
    """Return the modal for adding a new activity experience."""
    return templates.TemplateResponse("admin/activity_modal.html", {
        "request": request, 
        "vendor_id": vendor_id
    })

@router.post("/activity/create", response_class=HTMLResponse)
async def create_activity_experience(
    request: Request,
    vendor_id: str = Form(...),
    name: str = Form(...),
    price_adult: int = Form(...),
    price_child: int = Form(...),
    min_pax: int = Form(2),
    sessions: str = Form(...),
    meeting_point_lat: float = Form(...),
    meeting_point_lng: float = Form(...),
    admin: dict = Depends(require_admin)
):
    """
    Handle activity experience creation.
    Strictly uses native Motor insert_one() as per requirements.
    """
    try:
        col = get_collection("experiences")
        
        # 1. Map form data to Pydantic models for validation
        details = ActivityDetails(
            price_adult=price_adult,
            price_child=price_child,
            min_pax=min_pax,
            sessions=sessions,
            meeting_point_lat=meeting_point_lat,
            meeting_point_lng=meeting_point_lng
        )
        
        experience = ActivityExperience(
            vendor_id=vendor_id,
            name=name,
            category="ACTIVITY",
            status="DRAFT",
            activity_details=details
        )
        
        # 2. Native Motor insertion (STRICT RULE: NO BEANIE)
        doc = experience.model_dump(by_alias=True, exclude={"id"})
        result = await col.insert_one(doc)
        
        # Add ID back for the snippet rendering
        experience_data = experience.model_dump()
        experience_data["_id"] = str(result.inserted_id)
        
        # 3. Return HTMX snippet to update the UI
        return templates.TemplateResponse("admin/partials/experience_card_snippet.html", {
            "request": request,
            "experience": experience_data
        })
        
    except Exception as e:
        logger.error(f"Failed to create activity experience: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error during creation")
