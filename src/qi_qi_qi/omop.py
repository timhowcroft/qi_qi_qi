from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import quote_plus

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from .config import ChartSpec, DenominatorKind

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _quote_identifier(name: str) -> str:
    parts = name.split(".")
    for part in parts:
        if not _IDENTIFIER.match(part):
            raise ValueError(f"Unsafe SQL identifier: {name}")
    return ".".join(f"[{p}]" for p in parts)


def _table_ref(schema: str, table: str) -> str:
    return f"{_quote_identifier(schema)}.{_quote_identifier(table)}"


def _ward_spells_cte(
    spec: ChartSpec, params: dict[str, Any], alias: str = "ward_spells"
) -> list[str]:
    ward = spec.ward
    if not ward.enabled:
        return []

    assert ward.ward_name is not None
    assert ward.db_schema is not None

    if ward.ward_name_match == "exact":
        params["ward_name"] = ward.ward_name
        name_predicate = (
            f"cs.{_quote_identifier(ward.care_site_name_column)} = :ward_name"
            " OR "
            f"cs.{_quote_identifier(ward.care_site_source_value_column)} = :ward_name"
        )
    elif ward.ward_name_match == "contains":
        params["ward_name_like"] = f"%{ward.ward_name}%"
        name_predicate = (
            f"cs.{_quote_identifier(ward.care_site_name_column)} LIKE :ward_name_like"
            " OR "
            f"cs.{_quote_identifier(ward.care_site_source_value_column)} LIKE :ward_name_like"
        )
    elif ward.ward_name_match == "startswith":
        params["ward_name_like"] = f"{ward.ward_name}%"
        name_predicate = (
            f"cs.{_quote_identifier(ward.care_site_name_column)} LIKE :ward_name_like"
            " OR "
            f"cs.{_quote_identifier(ward.care_site_source_value_column)} LIKE :ward_name_like"
        )
    else:
        raise ValueError(f"Unsupported ward_name_match: {ward.ward_name_match}")

    cte = [
        f"{alias} AS (",
        "    SELECT",
        f"        vd.{_quote_identifier(ward.visit_detail_id_column)} AS visit_detail_id,",
        (
            "        "
            f"vd.{_quote_identifier(ward.visit_detail_visit_occurrence_id_column)} "
            "AS visit_occurrence_id,"
        ),
        f"        vd.{_quote_identifier(ward.visit_detail_person_id_column)} AS person_id,",
        f"        vd.{_quote_identifier(ward.visit_detail_start_column)} AS spell_start,",
        (
            "        COALESCE("
            f"vd.{_quote_identifier(ward.visit_detail_end_column)}, GETDATE()) AS spell_end"
        ),
        f"    FROM {_table_ref(ward.db_schema, ward.visit_detail_table)} AS vd",
        (
            f"    JOIN {_table_ref(ward.db_schema, ward.care_site_table)} AS cs "
            f"ON vd.{_quote_identifier(ward.visit_detail_care_site_id_column)} = "
            f"cs.{_quote_identifier(ward.care_site_id_column)}"
        ),
        "    WHERE (",
        f"        {name_predicate}",
        "    )",
    ]

    if spec.query.start_date:
        cte.append(
            f"    AND vd.{_quote_identifier(ward.visit_detail_start_column)} < :ward_end_date"
        )
        params["ward_end_date"] = spec.query.end_date or spec.query.start_date

    if spec.query.end_date:
        cte.append(
            "    AND COALESCE("
            f"vd.{_quote_identifier(ward.visit_detail_end_column)}, GETDATE()) >= :ward_start_date"
        )
        params["ward_start_date"] = spec.query.start_date or spec.query.end_date

    cte.append(")")
    return cte


def _is_truthy(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _build_connection_string_from_parts() -> str | None:
    host = os.getenv("OMOP_SQLSERVER_HOST")
    database = os.getenv("OMOP_SQLSERVER_DATABASE")
    if not host or not database:
        return None

    port = os.getenv("OMOP_SQLSERVER_PORT")
    driver = os.getenv("OMOP_SQLSERVER_DRIVER", "ODBC Driver 18 for SQL Server")
    trusted = _is_truthy(os.getenv("OMOP_SQLSERVER_TRUSTED_CONNECTION", "true"))
    trust_server_certificate = os.getenv("OMOP_SQLSERVER_TRUST_SERVER_CERTIFICATE", "yes")
    encrypt = os.getenv("OMOP_SQLSERVER_ENCRYPT", "yes")

    server = host if not port else f"{host}:{port}"
    driver_q = quote_plus(driver)
    trust_cert_q = quote_plus(trust_server_certificate)
    encrypt_q = quote_plus(encrypt)

    if trusted:
        return (
            f"mssql+pyodbc://@{server}/{database}?"
            f"driver={driver_q}&trusted_connection=yes"
            f"&TrustServerCertificate={trust_cert_q}&Encrypt={encrypt_q}"
        )

    username = os.getenv("OMOP_SQLSERVER_USERNAME")
    password = os.getenv("OMOP_SQLSERVER_PASSWORD")
    if not username or not password:
        raise ValueError(
            "SQL authentication selected but OMOP_SQLSERVER_USERNAME/OMOP_SQLSERVER_PASSWORD "
            "were not both provided."
        )

    user_q = quote_plus(username)
    pass_q = quote_plus(password)
    return (
        f"mssql+pyodbc://{user_q}:{pass_q}@{server}/{database}?"
        f"driver={driver_q}&TrustServerCertificate={trust_cert_q}&Encrypt={encrypt_q}"
    )


def _load_env_file_if_present(path: str = ".env") -> None:
    if not os.path.exists(path):
        return

    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")

            # Prefer values from .env for reproducible local runs.
            if key:
                os.environ[key] = value


def get_engine(spec: ChartSpec) -> Engine:
    _load_env_file_if_present()

    connection_string = spec.database.connection_string
    if not connection_string:
        connection_string = os.getenv(spec.database.connection_string_env)

    if not connection_string:
        connection_string = _build_connection_string_from_parts()

    if not connection_string:
        raise ValueError(
            "No SQL Server connection string found. Set database.connection_string in TOML "
            "or set the env var in database.connection_string_env. You can also set "
            "OMOP_SQLSERVER_HOST and OMOP_SQLSERVER_DATABASE (plus auth env vars) to build it."
        )

    return create_engine(connection_string)


def fetch_numerator_events(engine: Engine, spec: ChartSpec) -> pd.DataFrame:
    q = spec.query
    params: dict[str, Any] = {}

    select_cols = [f"CAST(m.{_quote_identifier(q.date_column)} AS date) AS event_date"]
    if q.person_id_column:
        select_cols.append(f"m.{_quote_identifier(q.person_id_column)} AS person_id")
    if q.visit_occurrence_id_column and q.keep_only_repeats_after_first:
        select_cols.append(
            f"m.{_quote_identifier(q.visit_occurrence_id_column)} AS visit_occurrence_id"
        )
    if q.value_expression:
        select_cols.append(f"({q.value_expression}) AS metric_value")
    elif q.value_column:
        select_cols.append(f"m.{_quote_identifier(q.value_column)} AS metric_value")

    ward_cte = _ward_spells_cte(spec, params)
    sql: list[str] = []
    if ward_cte:
        sql.append("WITH")
        sql.extend(ward_cte)

    sql.extend(
        [
            f"SELECT {', '.join(select_cols)}",
            f"FROM {_table_ref(q.db_schema, q.table)} AS m",
        ]
    )

    if spec.ward.enabled:
        assert q.person_id_column is not None
        assert q.visit_occurrence_id_column is not None
        assert q.datetime_column is not None

        sql.append("JOIN ward_spells ws")
        sql.append(f"    ON m.{_quote_identifier(q.person_id_column)} = ws.person_id")
        sql.append(
            f"    AND m.{_quote_identifier(q.visit_occurrence_id_column)} = ws.visit_occurrence_id"
        )
        sql.append(f"    AND m.{_quote_identifier(q.datetime_column)} >= ws.spell_start")
        sql.append(f"    AND m.{_quote_identifier(q.datetime_column)} < ws.spell_end")

    sql.append("WHERE 1 = 1")

    if q.concept_id_column and q.concept_id is not None:
        sql.append(f"AND m.{_quote_identifier(q.concept_id_column)} = :concept_id")
        params["concept_id"] = q.concept_id

    if q.concept_id_column and q.concept_ids:
        concept_param_names: list[str] = []
        for i, concept_id in enumerate(q.concept_ids):
            name = f"concept_id_{i}"
            params[name] = concept_id
            concept_param_names.append(f":{name}")
        sql.append(
            f"AND m.{_quote_identifier(q.concept_id_column)} IN ({', '.join(concept_param_names)})"
        )

    if q.start_date:
        sql.append(f"AND CAST(m.{_quote_identifier(q.date_column)} AS date) >= :start_date")
        params["start_date"] = q.start_date

    if q.end_date:
        sql.append(f"AND CAST(m.{_quote_identifier(q.date_column)} AS date) <= :end_date")
        params["end_date"] = q.end_date

    for i, filter_expr in enumerate(q.filters):
        sql.append(f"AND ({filter_expr})")
        params[f"_f_{i}"] = i

    statement = "\n".join(sql)
    df = pd.read_sql(text(statement), engine, params=params)

    if df.empty:
        return pd.DataFrame(columns=["event_date", "person_id", "metric_value"])

    if q.keep_only_repeats_after_first:
        assert q.person_id_column is not None
        assert q.visit_occurrence_id_column is not None
        if "person_id" not in df.columns:
            raise ValueError("person_id_column must be selected for repeat logic")
        if "visit_occurrence_id" not in df.columns:
            raise ValueError("visit_occurrence_id_column must be selected for repeat logic")

        df["event_date"] = pd.to_datetime(df["event_date"], errors="coerce")
        df = df.sort_values(["person_id", "visit_occurrence_id", "event_date"]).copy()
        df["_n_in_admission"] = df.groupby(["person_id", "visit_occurrence_id"]).cumcount() + 1
        df = df[df["_n_in_admission"] > 1].drop(columns=["_n_in_admission"])
        return df

    df["event_date"] = pd.to_datetime(df["event_date"], errors="coerce")
    return df


def fetch_table_denominator_events(engine: Engine, spec: ChartSpec) -> pd.DataFrame:
    d = spec.denominator
    if d.kind != DenominatorKind.table_count:
        return pd.DataFrame(columns=["event_date"])

    assert d.table is not None
    assert d.date_column is not None

    params: dict[str, Any] = {}
    sql = [
        f"SELECT CAST({_quote_identifier(d.date_column)} AS date) AS event_date",
        f"FROM {_table_ref(d.db_schema, d.table)}",
        "WHERE 1 = 1",
    ]

    if d.concept_id_column and d.concept_id is not None:
        sql.append(f"AND {_quote_identifier(d.concept_id_column)} = :concept_id")
        params["concept_id"] = d.concept_id

    if spec.query.start_date:
        sql.append(f"AND CAST({_quote_identifier(d.date_column)} AS date) >= :start_date")
        params["start_date"] = spec.query.start_date

    if spec.query.end_date:
        sql.append(f"AND CAST({_quote_identifier(d.date_column)} AS date) <= :end_date")
        params["end_date"] = spec.query.end_date

    for i, filter_expr in enumerate(d.filters):
        sql.append(f"AND ({filter_expr})")
        params[f"_d_{i}"] = i

    statement = "\n".join(sql)
    df = pd.read_sql(text(statement), engine, params=params)
    if df.empty:
        return pd.DataFrame(columns=["event_date"])

    df["event_date"] = pd.to_datetime(df["event_date"], errors="coerce")
    return df


def fetch_bed_day_intervals(engine: Engine, spec: ChartSpec) -> pd.DataFrame:
    d = spec.denominator
    if d.kind != DenominatorKind.patient_bed_day:
        return pd.DataFrame(columns=["start_date", "end_date"])

    assert d.table is not None
    assert d.start_date_column is not None
    assert d.end_date_column is not None

    params: dict[str, Any] = {}
    ward_cte = _ward_spells_cte(spec, params)
    sql: list[str] = []

    if spec.ward.enabled:
        if ward_cte:
            sql.append("WITH")
            sql.extend(ward_cte)
        sql.extend(
            [
                "SELECT",
                "    ws.spell_start AS start_date,",
                "    ws.spell_end AS end_date",
                "FROM ward_spells ws",
                "WHERE ws.spell_start IS NOT NULL",
                "AND ws.spell_end IS NOT NULL",
            ]
        )
    else:
        sql.extend(
            [
                (
                    "SELECT "
                    f"CAST({_quote_identifier(d.start_date_column)} AS datetime2) AS start_date, "
                    f"CAST({_quote_identifier(d.end_date_column)} AS datetime2) AS end_date"
                ),
                f"FROM {_table_ref(d.db_schema, d.table)}",
                "WHERE 1 = 1",
                f"AND {_quote_identifier(d.start_date_column)} IS NOT NULL",
                f"AND {_quote_identifier(d.end_date_column)} IS NOT NULL",
            ]
        )

    if spec.query.start_date and not spec.ward.enabled:
        sql.append(f"AND CAST({_quote_identifier(d.end_date_column)} AS date) >= :start_date")
        params["start_date"] = spec.query.start_date

    if spec.query.end_date and not spec.ward.enabled:
        sql.append(f"AND CAST({_quote_identifier(d.start_date_column)} AS date) <= :end_date")
        params["end_date"] = spec.query.end_date

    if d.concept_id_column and d.concept_id is not None and not spec.ward.enabled:
        sql.append(f"AND {_quote_identifier(d.concept_id_column)} = :concept_id")
        params["concept_id"] = d.concept_id

    for i, filter_expr in enumerate(d.filters):
        sql.append(f"AND ({filter_expr})")
        params[f"_b_{i}"] = i

    statement = "\n".join(sql)
    df = pd.read_sql(text(statement), engine, params=params)
    if df.empty:
        return pd.DataFrame(columns=["start_date", "end_date"])

    df["start_date"] = pd.to_datetime(df["start_date"], errors="coerce")
    df["end_date"] = pd.to_datetime(df["end_date"], errors="coerce")
    return df
