from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.security import require_api_key
from app.db.session import get_db
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentList,
    AppointmentResponse,
)
from app.services import appointments as service

router = APIRouter(
    prefix="/appointments",
    tags=["Appointments"],
    dependencies=[Depends(require_api_key)],
)


@router.post(
    "",
    response_model=AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new appointment",
    response_description="Agendamento criado com ID e status.",
)
def create_appointment(
    payload: AppointmentCreate, db: Session = Depends(get_db)
) -> AppointmentResponse:
    return service.create_appointment(db, payload)


@router.get(
    "/{appointment_id}",
    response_model=AppointmentResponse,
    summary="Get appointment by ID",
)
def get_appointment(
    appointment_id: str, db: Session = Depends(get_db)
) -> AppointmentResponse:
    result = service.get_appointment(db, appointment_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Appointment '{appointment_id}' not found.",
        )
    return result


@router.get(
    "",
    response_model=AppointmentList,
    summary="List appointments (paginated)",
)
def list_appointments(
    page: int = Query(1, ge=1, description="1-based page number."),
    page_size: int = Query(20, ge=1, le=100, description="Items per page (1-100)."),
    db: Session = Depends(get_db),
) -> AppointmentList:
    items, total = service.list_appointments(db, page, page_size)
    return AppointmentList(
        items=list(items), total=total, page=page, page_size=page_size
    )
