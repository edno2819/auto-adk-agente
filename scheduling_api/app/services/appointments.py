import json
import logging
from datetime import datetime, timezone
from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.appointment import Appointment, AppointmentStatus
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentResponse,
    ScheduledExam,
)

logger = logging.getLogger("scheduling_api.appointments")


def _generate_appointment_code(session: Session) -> str:
    year = datetime.now(timezone.utc).year
    prefix = f"APT-{year}-"
    count = session.scalar(
        select(func.count(Appointment.id)).where(
            Appointment.appointment_code.like(f"{prefix}%")
        )
    ) or 0
    return f"{prefix}{count + 1:04d}"


def _to_response(appt: Appointment) -> AppointmentResponse:
    exams = json.loads(appt.exams_json)
    return AppointmentResponse(
        appointment_id=appt.appointment_code,
        status=appt.status,
        scheduled_exams=[ScheduledExam(**e) for e in exams],
        created_at=appt.created_at,
    )


def create_appointment(
    session: Session, payload: AppointmentCreate
) -> AppointmentResponse:
    exams = [
        {"name": name.strip(), "code": code.strip()}
        for name, code in zip(payload.exams, payload.exam_codes, strict=True)
    ]
    appt = Appointment(
        appointment_code=_generate_appointment_code(session),
        status=AppointmentStatus.CONFIRMED,
        exams_json=json.dumps(exams, ensure_ascii=False),
    )
    session.add(appt)
    session.commit()
    session.refresh(appt)
    logger.info(
        "appointment created code=%s exams=%d", appt.appointment_code, len(exams)
    )
    return _to_response(appt)


def get_appointment(
    session: Session, appointment_id: str
) -> AppointmentResponse | None:
    appt = session.scalar(
        select(Appointment).where(Appointment.appointment_code == appointment_id)
    )
    return _to_response(appt) if appt else None


def list_appointments(
    session: Session, page: int, page_size: int
) -> tuple[Sequence[AppointmentResponse], int]:
    total = session.scalar(select(func.count(Appointment.id))) or 0
    rows = session.scalars(
        select(Appointment)
        .order_by(Appointment.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [_to_response(a) for a in rows], total
