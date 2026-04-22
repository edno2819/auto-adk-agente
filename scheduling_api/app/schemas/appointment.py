from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

AppointmentStatusLiteral = Literal["confirmed", "cancelled", "failed"]


class ScheduledExam(BaseModel):
    name: str = Field(..., min_length=1, max_length=200, description="Nome do exame.")
    code: str = Field(..., min_length=1, max_length=50, description="Código oficial do exame.")


class AppointmentCreate(BaseModel):
    exams: list[str] = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Nomes dos exames solicitados.",
    )
    exam_codes: list[str] = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Códigos dos exames correspondentes na mesma ordem de `exams`.",
    )

    @model_validator(mode="after")
    def _validate_sizes(self) -> "AppointmentCreate":
        if len(self.exams) != len(self.exam_codes):
            raise ValueError("`exams` and `exam_codes` must have the same length.")
        for e, c in zip(self.exams, self.exam_codes, strict=True):
            if not e.strip() or not c.strip():
                raise ValueError("Exam names and codes must not be empty or whitespace.")
        return self

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "exams": ["Hemograma Completo", "Glicemia em Jejum"],
                "exam_codes": ["HEM001", "GLI002"],
            }
        }
    )


class AppointmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    appointment_id: str = Field(..., description="Identificador público do agendamento.")
    status: AppointmentStatusLiteral
    scheduled_exams: list[ScheduledExam]
    created_at: datetime


class AppointmentList(BaseModel):
    items: list[AppointmentResponse]
    total: int
    page: int
    page_size: int
