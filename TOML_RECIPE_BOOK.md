# TOML Recipe Book

This document is a full reference for every supported option in qi_qi_qi TOML specs, plus practical recipes you can copy and adapt.

## 1. Quick Map

Top-level sections:

- `[database]`
- `[query]`
- `[ward]`
- `[denominator]`
- `[chart]`
- `[[chart.interventions]]` (repeatable)
- `[chart.spc_rules]`

## 2. Full Option Reference

### 2.1 `[database]`

- `connection_string` (optional, string)
- `connection_string_env` (optional, default: `OMOP_SQLSERVER_CONNECTION_STRING`)
- `cdm_schema_env` (optional, default: `OMOP_CDM_SCHEMA`)
- `vocab_schema_env` (optional, default: `OMOP_VOCAB_SCHEMA`)
- `cdm_schema` (optional, string)
- `vocab_schema` (optional, string)

Notes:

- If `query.schema` or `denominator.schema` is omitted, `database.cdm_schema` or `OMOP_CDM_SCHEMA` is used.

### 2.2 `[query]`

Required:

- `table` (string)
- `date_column` (string)

Common optional:

- `schema` (string, alias for internal `db_schema`)
- `person_id_column` (string)
- `visit_occurrence_id_column` (string)
- `datetime_column` (string)
- `concept_id_column` (string)
- `concept_id` (int)
- `concept_ids` (array[int])
- `value_column` (string)
- `value_expression` (string SQL expression)
- `aggregation` (enum)
- `date_granularity` (enum)
- `start_date` (YYYY-MM-DD string)
- `end_date` (YYYY-MM-DD string)
- `filters` (array[string], SQL predicates)
- `keep_only_repeats_after_first` (bool)

Enums:

- `aggregation`: `count`, `sum`, `avg`, `distinct_person_count`, `repeat_after_first_in_admission`
- `date_granularity`: `day`, `week`, `month`

Validation rules:

- Use either `concept_id` or `concept_ids`, not both.
- `concept_id` or `concept_ids` require `concept_id_column`.
- `sum` and `avg` require `value_column` or `value_expression`.
- `distinct_person_count` requires `person_id_column`.
- `repeat_after_first_in_admission` requires `person_id_column` and `visit_occurrence_id_column`.

### 2.3 `[ward]`

- `enabled` (bool, default `false`)
- `ward_name` (required when enabled)
- `ward_name_match` (enum: `exact`, `contains`, `startswith`; default `exact`)
- `db_schema` (string, optional)

Advanced table/column overrides:

- `visit_detail_table`
- `care_site_table`
- `visit_detail_id_column`
- `visit_detail_visit_occurrence_id_column`
- `visit_detail_person_id_column`
- `visit_detail_start_column`
- `visit_detail_end_column`
- `visit_detail_care_site_id_column`
- `care_site_id_column`
- `care_site_name_column`
- `care_site_source_value_column`

Notes:

- With `ward.enabled = true`, query rows are constrained to ward spells by person, visit, and datetime overlap.

### 2.4 `[denominator]`

- `kind` (enum: `none`, `patient_bed_day`, `table_count`, `constant`)
- `schema` (string, alias for internal `db_schema`)
- `table` (string)
- `date_column` (string)
- `start_date_column` (string)
- `end_date_column` (string)
- `concept_id_column` (string)
- `concept_id` (int)
- `constant_value` (number)
- `filters` (array[string])

Validation rules:

- `table_count` requires `table` and `date_column`.
- `constant` requires `constant_value`.
- For `number_per_patient_bed_day`, denominator `kind` must be `patient_bed_day`.
- For `percentage`, denominator `kind` cannot be `none`.

Defaults for `patient_bed_day` if missing:

- `table = "visit_occurrence"`
- `start_date_column = "visit_start_date"`
- `end_date_column = "visit_end_date"`

### 2.5 `[chart]`

- `title` (string)
- `subtitle` (string)
- `chart_type` (enum: `run`, `c`, `p`, `u`, `xmr`)
- `y_axis_unit` (enum: `absolute_number`, `number_per_patient_bed_day`, `percentage`)
- `y_axis_label` (string)
- `output_html` (string path)
- `output_csv` (string path)

### 2.6 `[[chart.interventions]]` (repeatable)

- `date` (required, string)
- `label` (optional, string)
- `color` (optional, default `#5f3dc4`)
- `line_dash` (optional, default `dash`)

### 2.7 `[chart.spc_rules]`

- `enable_outlier_rule` (bool, default `true`)
- `enable_shift_rule` (bool, default `true`)
- `enable_trend_rule` (bool, default `true`)
- `shift_run_length` (int, default `7`, min `2`)
- `trend_run_length` (int, default `7`, min `2`)

## 3. Copy-Paste Recipes

### Recipe A: Single Concept Count per Bed Day (Weekly XmR)

```toml
[database]
connection_string_env = "OMOP_SQLSERVER_CONNECTION_STRING"

[query]
table = "measurement"
date_column = "measurement_datetime"
datetime_column = "measurement_datetime"
person_id_column = "person_id"
visit_occurrence_id_column = "visit_occurrence_id"
concept_id_column = "measurement_concept_id"
concept_id = 3006923
aggregation = "count"
date_granularity = "week"
start_date = "2025-01-01"
end_date = "2025-12-31"

[ward]
enabled = true
ward_name = "Ward 10"
ward_name_match = "contains"

[denominator]
kind = "patient_bed_day"

[chart]
title = "ALT Tests Per Bed Day"
chart_type = "xmr"
y_axis_unit = "number_per_patient_bed_day"
output_html = "output/alt_xmr.html"
output_csv = "output/alt_xmr.csv"
```

### Recipe B: Multi-Concept Combined Rate

```toml
[query]
table = "measurement"
date_column = "measurement_datetime"
datetime_column = "measurement_datetime"
person_id_column = "person_id"
visit_occurrence_id_column = "visit_occurrence_id"
concept_id_column = "measurement_concept_id"
concept_ids = [3006923, 3015377]
aggregation = "count"
date_granularity = "week"
start_date = "2025-01-01"
end_date = "2025-12-31"
```

### Recipe C: Repeat-After-First in Admission

```toml
[query]
table = "measurement"
date_column = "measurement_datetime"
datetime_column = "measurement_datetime"
person_id_column = "person_id"
visit_occurrence_id_column = "visit_occurrence_id"
concept_id_column = "measurement_concept_id"
concept_id = 3016771
aggregation = "repeat_after_first_in_admission"
date_granularity = "week"
start_date = "2025-01-01"
end_date = "2025-12-31"
```

### Recipe D: Average LOS Using SQL Expression

```toml
[query]
table = "visit_detail"
date_column = "visit_detail_start_datetime"
datetime_column = "visit_detail_start_datetime"
person_id_column = "person_id"
visit_occurrence_id_column = "visit_occurrence_id"
aggregation = "avg"
value_expression = "DATEDIFF(minute, m.[visit_detail_start_datetime], COALESCE(m.[visit_detail_end_datetime], GETDATE())) / 1440.0"
date_granularity = "week"
start_date = "2023-01-01"
end_date = "2024-01-01"

[ward]
enabled = true
ward_name = "Ward 23"
ward_name_match = "contains"

[denominator]
kind = "none"

[chart]
chart_type = "xmr"
y_axis_unit = "absolute_number"
y_axis_label = "Average LOS (days)"
output_html = "output/ward23_los_xmr.html"
output_csv = "output/ward23_los_xmr.csv"
```

### Recipe E: Add Intervention Lines + Custom SPC Rule Thresholds

```toml
[[chart.interventions]]
date = "2025-04-01"
label = "Pathway change"
color = "#e8590c"
line_dash = "dash"

[[chart.interventions]]
date = "2025-09-01"
label = "Staffing model update"
color = "#1c7ed6"
line_dash = "dot"

[chart.spc_rules]
enable_outlier_rule = true
enable_shift_rule = true
enable_trend_rule = true
shift_run_length = 8
trend_run_length = 6
```

## 4. Troubleshooting Checklist

- If results are all zeros, check `ward_name` and set `ward_name_match = "contains"`.
- If table not found, verify schema (`OMOP_CDM_SCHEMA`, `query.schema`, `denominator.schema`).
- If average/sum fails, ensure `value_column` or `value_expression` is set.
- If repeat logic fails, ensure `person_id_column` and `visit_occurrence_id_column` are present.
- If percentage/per-bed-day values are blank, denominator may be zero for that period.
