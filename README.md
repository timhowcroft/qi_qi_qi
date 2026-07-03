# qi_qi_qi

TOML-driven NHS quality improvement chart generation for OMOP data in SQL Server.

This tool is designed to let you define chart logic in structured TOML and then produce attractive QI outputs such as run charts and SPC charts (C, P, U, XmR).

Full option reference and copy-paste templates are in [TOML_RECIPE_BOOK.md](TOML_RECIPE_BOOK.md).

## Features

- Reads chart definitions from TOML.
- Queries OMOP tables in SQL Server.
- Filters by concept IDs.
- Supports ward-level filtering via OMOP visit_detail + care_site.
- Supports flexible measurements including:
	- counts of events
	- distinct patient counts
	- summed/average values (for example, length of stay or test values)
	- repeat tests after first test in each admission
- Supports predefined y-axis units:
	- `absolute_number`
	- `number_per_patient_bed_day`
	- `percentage`
- Renders modern interactive HTML charts via Plotly.
- Outputs chart data to CSV for governance/audit workflows.
- Managed with `uv`.

## Quick Start (uv)

1. Install dependencies:

```bash
uv sync
```

2. Set SQL Server connection details in environment variables (separate parts):

```bash
set OMOP_SQLSERVER_HOST=YOUR_SQL_SERVER_HOST
set OMOP_SQLSERVER_PORT=1433
set OMOP_SQLSERVER_DATABASE=YOUR_OMOP_DATABASE
set OMOP_SQLSERVER_DRIVER=ODBC Driver 18 for SQL Server
set OMOP_CDM_SCHEMA=dbo
set OMOP_VOCAB_SCHEMA=dbo
set OMOP_SQLSERVER_TRUSTED_CONNECTION=true
set OMOP_SQLSERVER_TRUST_SERVER_CERTIFICATE=yes
set OMOP_SQLSERVER_ENCRYPT=yes
```

When query or denominator schema is omitted from TOML, the app uses OMOP_CDM_SCHEMA automatically.
OMOP_VOCAB_SCHEMA is available for vocabulary queries and extensions.

For SQL authentication instead of Windows trusted authentication:

```bash
set OMOP_SQLSERVER_TRUSTED_CONNECTION=false
set OMOP_SQLSERVER_USERNAME=YOUR_USERNAME
set OMOP_SQLSERVER_PASSWORD=YOUR_PASSWORD
```

You can still use a full override via `OMOP_SQLSERVER_CONNECTION_STRING`.

3. Validate a spec:

```bash
uv run qi-qi-qi validate examples/ward_alt_weekly.toml
```

4. Render a chart:

```bash
uv run qi-qi-qi render examples/ward_alt_weekly.toml
```

5. Render with explicit output paths:

```bash
uv run qi-qi-qi render examples/sepsis_screening_percentage.toml --output sepsis.html --csv-output sepsis.csv
```

## TOML Structure

Each TOML file has four top-level sections:

- `[database]`
- `[query]`
- `[denominator]`
- `[chart]`

### Example Skeleton

```toml
[database]
connection_string_env = "OMOP_SQLSERVER_CONNECTION_STRING"

[query]
schema = "dbo"
table = "measurement"
date_column = "measurement_date"
person_id_column = "person_id"
concept_id_column = "measurement_concept_id"
concept_id = 3004249
aggregation = "count"
date_granularity = "month"
start_date = "2024-01-01"
end_date = "2024-12-31"
filters = []

[denominator]
kind = "patient_bed_day"
schema = "dbo"
table = "visit_occurrence"
start_date_column = "visit_start_date"
end_date_column = "visit_end_date"

[chart]
title = "Lab Tests Per Patient Bed Day"
subtitle = "OMOP measurement concept 3004249"
chart_type = "u"
y_axis_unit = "number_per_patient_bed_day"
y_axis_label = "Lab tests per bed day"
output_html = "lab_tests_per_bed_day.html"
output_csv = "lab_tests_per_bed_day.csv"

[[chart.interventions]]
date = "2024-06-01"
label = "New guideline introduced"
color = "#1c7ed6"
line_dash = "dash"

[chart.spc_rules]
enable_outlier_rule = true
enable_shift_rule = true
enable_trend_rule = true
shift_run_length = 7
trend_run_length = 7
```

## Supported Values

### `query.aggregation`

- `count`
- `sum` (requires `query.value_column`)
- `avg` (requires `query.value_column`)
- `distinct_person_count` (requires `query.person_id_column`)
- `repeat_after_first_in_admission` (requires `query.person_id_column` and `query.visit_occurrence_id_column`)

You can filter by a single concept (`query.concept_id`) or a concept list (`query.concept_ids`).

### `ward`

- `ward.enabled` set to `true` to restrict metrics to ward spells.
- `ward.ward_name` can match either care_site_name or care_site_source_value.
- With ward mode enabled, numerator events are restricted to spells by person, visit_occurrence, and datetime overlap.
- Ward mode also drives bed-day denominator from ward spells, with fractional day handling.

### `query.date_granularity`

- `day`
- `week`
- `month`

### `denominator.kind`

- `none`
- `patient_bed_day`
- `table_count`
- `constant`

### `chart.chart_type`

- `run`
- `c`
- `p`
- `u`
- `xmr`

### `chart.y_axis_unit`

- `absolute_number`
- `number_per_patient_bed_day`
- `percentage`

### `chart.interventions`

Use one or more `[[chart.interventions]]` blocks to mark process changes on charts.

- `date` (required): date/time string
- `label` (optional): annotation label
- `color` (optional): line color (default `#5f3dc4`)
- `line_dash` (optional): Plotly dash style, e.g. `dash`, `dot`, `solid`

### `chart.spc_rules`

Configure which SPC rules are active and the run length used for shift/trend detection.

- `enable_outlier_rule` (default `true`)
- `enable_shift_rule` (default `true`)
- `enable_trend_rule` (default `true`)
- `shift_run_length` (default `7`, must be >= 2)
- `trend_run_length` (default `7`, must be >= 2)

## Example Use Cases

- **Lab tests per bed day**: `measurement` numerator and `visit_occurrence` bed-day denominator.
- **Screening completion percentage**: numerator events divided by eligible encounters.
- **Length of stay trends**: set `aggregation = "avg"` with LOS `value_column` and `chart_type = "xmr"`.
- **Procedure volume SPC**: count concept-filtered rows from `procedure_occurrence` with `chart_type = "c"`.

## Notes

- SQL identifiers are validated and bracket-quoted.
- `filters` values are injected directly into SQL `WHERE` clauses and should be controlled/validated in your operational environment.
- The tool expects SQL Server-compatible connection strings.

## Included Examples

- `examples/sepsis_screening_percentage.toml`
- `examples/ward_23_average_los_monthly_run.toml`
- `examples/ward_23_average_los_xmr.toml`
- `examples/ward_8_potassium_weekly_xmr.toml`
- `examples/ward_alt_weekly.toml`
- `examples/ward_alt_weekly_xmr.toml`
- `examples/ward_calcium_weekly.toml`
- `examples/ward_repeat_amylase_weekly.toml`