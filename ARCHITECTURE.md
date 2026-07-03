# Architecture

This document describes how `qi_qi_qi` is structured, how data moves through the system, and where to extend it.

## 1. High-Level Design

`qi_qi_qi` is a TOML-driven pipeline:

1. Load and validate a chart spec.
2. Connect to SQL Server (OMOP).
3. Fetch numerator and denominator event data.
4. Aggregate into time periods and compute SPC metrics.
5. Render Plotly HTML and export CSV.

The architecture is intentionally modular so each concern is isolated:

- CLI orchestration
- Config/schema validation
- OMOP/SQL access
- Analytics/SPC computations
- Chart rendering

## 2. Module Responsibilities

### `src/qi_qi_qi/cli.py`

Entry point and command surface (`validate`, `render`).

- Loads a spec with `load_spec(...)`
- Creates DB engine via `get_engine(...)`
- Builds dataset via `build_chart_dataset(...)`
- Creates figure via `build_figure(...)`
- Writes HTML/CSV outputs

### `src/qi_qi_qi/config.py`

Schema, enums, and cross-field validation using Pydantic.

Core model groups:

- `DatabaseConfig`
- `QueryConfig`
- `WardConfig`
- `DenominatorConfig`
- `ChartConfig`
- `ChartSpec`

`ChartSpec.validate_cross_fields(...)` enforces compatibility between settings, including:

- aggregation prerequisites
- y-axis/denominator compatibility
- ward mode requirements
- SPC rule minimum lengths

### `src/qi_qi_qi/omop.py`

Data access and SQL composition.

Key concerns:

- Connection string resolution (`database.connection_string`, env var, or host/DB parts)
- SQL identifier safety (`_quote_identifier`, `_table_ref`)
- Ward spell CTE generation (`_ward_spells_cte`)
- Fetching raw event data:
  - numerator events
  - table-count denominator events
  - bed-day intervals

### `src/qi_qi_qi/analytics.py`

Transforms raw events into chart-ready, period-level data.

Key stages:

- Numerator aggregation by period (`day`, `week`, `month`)
- Denominator aggregation strategy by `DenominatorKind`
- Bed-day expansion from interval rows to daily fractional days
- Metric value computation by y-axis unit
- Control limits for chart types (`run`, `c`, `p`, `u`, `xmr`)
- SPC rule flags (outlier/shift/trend) and combined `special_cause`

### `src/qi_qi_qi/charts.py`

Plotly figure assembly.

- Draws observed series and control/center lines
- Supports two-panel XmR layout (X + moving range)
- Applies intervention markers
- Highlights SPC rule detections
- Applies consistent layout, labels, and styling

## 3. Runtime Flow

## Validate command

1. CLI parses TOML path.
2. Spec is loaded and validated.
3. No DB query is run.
4. CLI exits with validity status.

## Render command

1. CLI loads validated spec.
2. SQL engine is created.
3. Raw OMOP events are fetched.
4. Analytics builds period dataset and SPC columns.
5. Chart module builds Plotly figure.
6. HTML and optional CSV are written.

## 4. Data Flow Diagram

```mermaid
flowchart LR
  A[TOML Spec] --> B[config.load_spec]
  B --> C[ChartSpec]
  C --> D[omop.get_engine]
  C --> E[omop.fetch_*]
  D --> E
  E --> F[analytics.build_chart_dataset]
  F --> G[charts.build_figure]
  G --> H[HTML Output]
  F --> I[CSV Output]
```

## 5. Core Domain Concepts

- Numerator: event stream from a query table (usually OMOP measurement/procedure/etc).
- Denominator: optional normalization source (`none`, `patient_bed_day`, `table_count`, `constant`).
- Period: the resampling bucket (`day`, `week`, `month`).
- Value: final plotted metric after numerator/denominator transformation.
- SPC rules: derived flags for special-cause detection.

## 6. Safety and Validation Boundaries

- SQL identifier names are validated and bracket-quoted before interpolation.
- Query `filters` are intentionally direct SQL fragments and should be operationally controlled.
- Cross-field validation rejects incompatible combinations before query execution.
- `.env` loading supports reproducible local runs.

## 7. Extension Points

Common areas to extend:

- New aggregations: add enum + analytics aggregation + validation rules.
- New denominator kinds: add enum + fetch path + aggregation path.
- New chart types: add enum + control limit logic + chart rendering branch.
- New SPC rules: add detectors in analytics + visual marker support in charts.

When adding features, keep validation in `config.py` synchronized with runtime behavior in `analytics.py` and `charts.py`.

## 8. Non-Goals and Current Limits

- Not a generic SQL query builder for arbitrary dialects (SQL Server focused).
- Not a real-time streaming pipeline (batch render per spec).
- No plugin system yet; extension is code-first within existing modules.
