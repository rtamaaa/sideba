"""Create SIDEBA database tables.

This migration is the first version and creates the required tables for SIDEBA.
"""

from datetime import datetime
from sqlalchemy import (
    MetaData, Table, Column,
    Integer, Float, String, Boolean, DateTime, Text
)

metadata = MetaData()

awlr_logs_table = Table(
    "sideba_awlr_logs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("station_id", Integer, nullable=False),
    Column("station_name", String(50), nullable=False),
    Column("tma", Float, nullable=True),
    Column("debit", Float, nullable=True),
    Column("sirini_datetime", String(20), nullable=True),
    Column("is_stale", Boolean, default=False),
    Column("created_at", DateTime, default=datetime.utcnow),
)

prediction_logs_table = Table(
    "sideba_prediction_logs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tma_jasinga", Float, nullable=True),
    Column("debit_jasinga", Float, nullable=True),
    Column("tma_cikande", Float, nullable=True),
    Column("debit_cikande", Float, nullable=True),
    Column("rain_jasinga_mm", Float, default=0.0),
    Column("rain_cikande_mm", Float, default=0.0),
    Column("rain_pasirampo_mm", Float, default=0.0),
    Column("tma_prediksi", Float, nullable=True),
    Column("status", String(20), nullable=True),
    Column("confidence", Float, nullable=True),
    Column("arrival_hours", Float, nullable=True),
    Column("arrival_text", String(200), nullable=True),
    Column("sirini_datetime", String(20), nullable=True),
    Column("created_at", DateTime, default=datetime.utcnow),
)

bmkg_logs_table = Table(
    "sideba_bmkg_logs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("adm4", String(20), nullable=False),
    Column("location_name", String(50), nullable=False),
    Column("temperature", Float, nullable=True),
    Column("humidity", Float, nullable=True),
    Column("rainfall_mm", Float, default=0.0),
    Column("wind_speed", Float, nullable=True),
    Column("weather_desc", String(100), nullable=True),
    Column("weather_en", String(100), nullable=True),
    Column("icon", String(200), nullable=True),
    Column("local_time", String(30), nullable=True),
    Column("created_at", DateTime, default=datetime.utcnow),
)

retrain_logs_table = Table(
    "sideba_retrain_logs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("rows_used", Integer, nullable=True),
    Column("r2_score", Float, nullable=True),
    Column("mae", Float, nullable=True),
    Column("accuracy", Float, nullable=True),
    Column("f1_score", Float, nullable=True),
    Column("status", String(20), default="success"),
    Column("notes", Text, nullable=True),
    Column("created_at", DateTime, default=datetime.utcnow),
)
