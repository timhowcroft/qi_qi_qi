from __future__ import annotations

import os
import tomllib
from datetime import date
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class DateGranularity(str, Enum):
    day = "day"
    week = "week"
    month = "month"


class AggregationType(str, Enum):
    count = "count"
    sum = "sum"
    avg = "avg"
    distinct_person_count = "distinct_person_count"
    repeat_after_first_in_admission = "repeat_after_first_in_admission"


class ChartType(str, Enum):
    run = "run"
    c = "c"
    p = "p"
    u = "u"
    xmr = "xmr"


class YAxisUnit(str, Enum):
    absolute_number = "absolute_number"
    number_per_patient_bed_day = "number_per_patient_bed_day"
    percentage = "percentage"


class DenominatorKind(str, Enum):
    none = "none"
    patient_bed_day = "patient_bed_day"
    table_count = "table_count"
    constant = "constant"


class WardMatchMode(str, Enum):
    exact = "exact"
    contains = "contains"
    startswith = "startswith"


class DatabaseConfig(BaseModel):
    connection_string: str | None = None
    connection_string_env: str = "OMOP_SQLSERVER_CONNECTION_STRING"
    cdm_schema_env: str = "OMOP_CDM_SCHEMA"
    vocab_schema_env: str = "OMOP_VOCAB_SCHEMA"
    cdm_schema: str | None = None
    vocab_schema: str | None = None


class WardConfig(BaseModel):
    enabled: bool = False
    ward_name: str | None = None
    ward_name_match: WardMatchMode = WardMatchMode.exact
    db_schema: str | None = None
    visit_detail_table: str = "visit_detail"
    care_site_table: str = "care_site"
    visit_detail_id_column: str = "visit_detail_id"
    visit_detail_visit_occurrence_id_column: str = "visit_occurrence_id"
    visit_detail_person_id_column: str = "person_id"
    visit_detail_start_column: str = "visit_detail_start_datetime"
    visit_detail_end_column: str = "visit_detail_end_datetime"
    visit_detail_care_site_id_column: str = "care_site_id"
    care_site_id_column: str = "care_site_id"
    care_site_name_column: str = "care_site_name"
    care_site_source_value_column: str = "care_site_source_value"


class QueryConfig(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    db_schema: str = Field(default="dbo", alias="schema")
    table: str
    date_column: str
    person_id_column: str | None = None
    concept_id_column: str | None = None
    concept_id: int | None = None
    concept_ids: list[int] = Field(default_factory=list)
    value_column: str | None = None
    value_expression: str | None = None
    datetime_column: str | None = None
    visit_occurrence_id_column: str | None = None
    keep_only_repeats_after_first: bool = False
    aggregation: AggregationType = AggregationType.count
    date_granularity: DateGranularity = DateGranularity.month
    start_date: str | None = None
    end_date: str | None = None
    filters: list[str] = Field(default_factory=list)


class DenominatorConfig(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    kind: DenominatorKind = DenominatorKind.none
    db_schema: str = Field(default="dbo", alias="schema")
    table: str | None = None
    date_column: str | None = None
    start_date_column: str | None = None
    end_date_column: str | None = None
    concept_id_column: str | None = None
    concept_id: int | None = None
    constant_value: float | None = None
    filters: list[str] = Field(default_factory=list)


class ChartConfig(BaseModel):
    class SpcRulesConfig(BaseModel):
        enable_outlier_rule: bool = True
        enable_shift_rule: bool = True
        enable_trend_rule: bool = True
        shift_run_length: int = 7
        trend_run_length: int = 7

    class InterventionEvent(BaseModel):
        date: str
        label: str | None = None
        color: str = "#5f3dc4"
        line_dash: str = "dash"

    title: str = "NHS QI Chart"
    subtitle: str | None = None
    chart_type: ChartType = ChartType.run
    y_axis_unit: YAxisUnit = YAxisUnit.absolute_number
    y_axis_label: str | None = None
    output_html: str = "chart.html"
    output_csv: str | None = None
    interventions: list[InterventionEvent] = Field(default_factory=list)
    spc_rules: SpcRulesConfig = Field(default_factory=SpcRulesConfig)


class ChartSpec(BaseModel):
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    query: QueryConfig
    denominator: DenominatorConfig = Field(default_factory=DenominatorConfig)
    chart: ChartConfig = Field(default_factory=ChartConfig)
    ward: WardConfig = Field(default_factory=WardConfig)

    @model_validator(mode="after")
    def validate_cross_fields(self) -> "ChartSpec":
        if self.query.end_date is None:
            self.query.end_date = date.today().isoformat()

        env_cdm_schema = self.database.cdm_schema or os.getenv(self.database.cdm_schema_env)
        env_vocab_schema = self.database.vocab_schema or os.getenv(self.database.vocab_schema_env)

        self.database.cdm_schema = env_cdm_schema
        self.database.vocab_schema = env_vocab_schema

        if "db_schema" not in self.query.model_fields_set and env_cdm_schema:
            self.query.db_schema = env_cdm_schema

        if "db_schema" not in self.denominator.model_fields_set and env_cdm_schema:
            self.denominator.db_schema = env_cdm_schema

        if not self.ward.db_schema and env_cdm_schema:
            self.ward.db_schema = env_cdm_schema

        if self.ward.enabled and not self.ward.ward_name:
            raise ValueError("ward.ward_name is required when ward.enabled is true")

        if self.query.concept_id and self.query.concept_ids:
            raise ValueError("Use either query.concept_id or query.concept_ids, not both")

        if self.query.concept_ids and not self.query.concept_id_column:
            raise ValueError(
                "query.concept_id_column is required when query.concept_ids is provided"
            )

        if self.query.keep_only_repeats_after_first:
            if not self.query.person_id_column or not self.query.visit_occurrence_id_column:
                raise ValueError(
                    "query.person_id_column and query.visit_occurrence_id_column are required "
                    "when query.keep_only_repeats_after_first is true"
                )

        if self.query.aggregation == AggregationType.repeat_after_first_in_admission:
            if not self.query.person_id_column or not self.query.visit_occurrence_id_column:
                raise ValueError(
                    "repeat_after_first_in_admission requires person_id_column and "
                    "visit_occurrence_id_column"
                )

        if self.query.concept_id is not None and not self.query.concept_id_column:
            raise ValueError(
                "query.concept_id_column is required when query.concept_id is provided"
            )

        if self.query.aggregation in {AggregationType.sum, AggregationType.avg} and not (
            self.query.value_column or self.query.value_expression
        ):
            raise ValueError("query.value_column or query.value_expression is required for sum/avg")

        if (
            self.query.aggregation == AggregationType.distinct_person_count
            and not self.query.person_id_column
        ):
            raise ValueError(
                "query.person_id_column is required for distinct_person_count aggregation"
            )

        if self.ward.enabled:
            if not self.query.person_id_column or not self.query.visit_occurrence_id_column:
                raise ValueError(
                    "Ward-filtered queries require query.person_id_column and "
                    "query.visit_occurrence_id_column"
                )

            if not self.query.datetime_column:
                self.query.datetime_column = self.query.date_column

        if self.chart.y_axis_unit == YAxisUnit.number_per_patient_bed_day:
            if self.denominator.kind != DenominatorKind.patient_bed_day:
                raise ValueError(
                    "denominator.kind must be patient_bed_day when y_axis_unit "
                    "is number_per_patient_bed_day"
                )

        if self.chart.spc_rules.shift_run_length < 2:
            raise ValueError("chart.spc_rules.shift_run_length must be >= 2")

        if self.chart.spc_rules.trend_run_length < 2:
            raise ValueError("chart.spc_rules.trend_run_length must be >= 2")

        if (
            self.chart.y_axis_unit == YAxisUnit.percentage
            and self.denominator.kind == DenominatorKind.none
        ):
            raise ValueError(
                "percentage charts require a denominator (not denominator.kind = none)"
            )

        if self.denominator.kind == DenominatorKind.patient_bed_day:
            if not self.denominator.table:
                self.denominator.table = "visit_occurrence"
            if not self.denominator.start_date_column:
                self.denominator.start_date_column = "visit_start_date"
            if not self.denominator.end_date_column:
                self.denominator.end_date_column = "visit_end_date"

        if self.denominator.kind == DenominatorKind.table_count and (
            not self.denominator.table or not self.denominator.date_column
        ):
            raise ValueError(
                "table_count denominator requires denominator.table and denominator.date_column"
            )

        if (
            self.denominator.kind == DenominatorKind.constant
            and self.denominator.constant_value is None
        ):
            raise ValueError("constant denominator requires denominator.constant_value")

        return self


def load_spec(path: Path) -> ChartSpec:
    _load_env_file_if_present()

    with path.open("rb") as f:
        raw = tomllib.load(f)
    return ChartSpec.model_validate(raw)
