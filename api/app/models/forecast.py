"""
Modelos ORM de SQLAlchemy
==========================
Define las tablas de la base de datos usando SQLAlchemy ORM.

Las columnas reflejan los inputs raw del modelo MLflow (KG/HA, %INDUS,
DPC, P/BAYA, HA, DIA_COSECHA, FORMATO, FUNDO, FECHA) mas:
  - HORAS_EFECTIVAS y EXTERNAL_ID como metadatos del request,
  - kghora_pred / kgjn_pred como salidas persistidas.
"""

from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Float, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.catalogs import FORMATO_DEFAULT
from app.models.database import Base


class Forecast(Base):
    """Pronostico de productividad (kg cosechados por jornal-hora)."""

    __tablename__ = "forecasts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    variety: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    fecha: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    external_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)

    kg_ha: Mapped[float] = mapped_column(Float, nullable=False)
    indus_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    dpc: Mapped[float] = mapped_column(Float, nullable=False)
    p_baya: Mapped[float | None] = mapped_column(Float, nullable=True)
    ha: Mapped[float] = mapped_column(Float, nullable=False)
    dia_cosecha: Mapped[int] = mapped_column(Integer, nullable=False)
    formato: Mapped[str] = mapped_column(String(40), nullable=False, default=FORMATO_DEFAULT.value)
    fundo: Mapped[str] = mapped_column(String(80), nullable=False)

    horas_efectivas: Mapped[float | None] = mapped_column(Float, nullable=True)

    kghora_pred: Mapped[float] = mapped_column(Float, nullable=False)
    kgjn_pred: Mapped[float | None] = mapped_column(Float, nullable=True)

    model_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(500), nullable=True)
    model_run_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    confidence: Mapped[str | None] = mapped_column(String(500), nullable=True)
    uncertainty_method: Mapped[str | None] = mapped_column(String(500), nullable=True)
    uncertainty_scope: Mapped[str | None] = mapped_column(String(500), nullable=True)
    kghora_std: Mapped[float | None] = mapped_column(Float, nullable=True)
    kghora_lo: Mapped[float | None] = mapped_column(Float, nullable=True)
    kghora_hi: Mapped[float | None] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (Index("ix_forecasts_variety_fecha", "variety", "fecha"),)

    def __repr__(self) -> str:
        return (
            f"<Forecast(id={self.id}, variety={self.variety}, "
            f"fecha={self.fecha}, kghora_pred={self.kghora_pred})>"
        )


class ForecastRevision(Base):
    """Estado anterior a cada edición, incluido el linaje original."""

    __tablename__ = "forecast_revisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    forecast_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    revised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
