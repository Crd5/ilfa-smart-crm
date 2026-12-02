from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(Text, unique=True)
    sex: Mapped[str | None] = mapped_column(Text)

    visits: Mapped[list[Visit]] = relationship(back_populates="patient")


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(Text, unique=True)


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)


class Visit(Base):
    __tablename__ = "visits"
    __table_args__ = (
        Index("ix_visits_patient_date", "patient_id", "visit_date"),
        CheckConstraint("source_file_hash ~ '^[0-9a-f]{64}$'", name="ck_visits_sha256"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    card_number: Mapped[int | None] = mapped_column(unique=True)
    visit_date: Mapped[date] = mapped_column(Date, index=True)
    source_file_hash: Mapped[str] = mapped_column(String(64), unique=True)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    comment: Mapped[str | None] = mapped_column(Text)

    patient: Mapped[Patient] = relationship(back_populates="visits")
    service_lines: Mapped[list[VisitService]] = relationship(back_populates="visit")


class VisitService(Base):
    __tablename__ = "visit_services"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_visit_services_quantity"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    visit_id: Mapped[int] = mapped_column(ForeignKey("visits.id"), index=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    # The card lists a doctor per service line, and one visit can have several.
    doctor_id: Mapped[int | None] = mapped_column(ForeignKey("doctors.id"))
    quantity: Mapped[int]
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    line_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))

    visit: Mapped[Visit] = relationship(back_populates="service_lines")
    service: Mapped[Service] = relationship()
    doctor: Mapped[Doctor | None] = relationship()


class ImportRun(Base):
    """Summary of one archive import, shown on the import report page."""

    __tablename__ = "import_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    files_total: Mapped[int]
    imported: Mapped[int]
    duplicates: Mapped[int]
    errors: Mapped[int]
    error_details: Mapped[str] = mapped_column(Text, default="[]")


class CallResult(Base):
    """Outcome of one outreach call, saved from the call list."""

    __tablename__ = "call_results"
    __table_args__ = (Index("ix_call_results_patient_called", "patient_id", "called_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    outcome: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    # The patient's answer or the administrator's note, shown as dialog history.
    message: Mapped[str | None] = mapped_column(Text)
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
