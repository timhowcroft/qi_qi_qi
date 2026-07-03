from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .config import (
    AggregationType,
    ChartSpec,
    ChartType,
    DenominatorKind,
    YAxisUnit,
)
from .omop import (
    fetch_bed_day_intervals,
    fetch_numerator_events,
    fetch_table_denominator_events,
)

_FREQ = {
    "day": "D",
    "week": "W-MON",
    "month": "MS",
}


def _detect_shift_mask(values: pd.Series, center: pd.Series, min_run: int = 7) -> pd.Series:
    side = np.where(values > center, 1, np.where(values < center, -1, 0))
    mask = np.zeros(len(values), dtype=bool)

    run_side = 0
    run_start = 0

    for i, s in enumerate(side):
        if s == 0:
            if run_side != 0 and (i - run_start) >= min_run:
                mask[run_start:i] = True
            run_side = 0
            run_start = i + 1
            continue

        if s != run_side:
            if run_side != 0 and (i - run_start) >= min_run:
                mask[run_start:i] = True
            run_side = s
            run_start = i

    if run_side != 0 and (len(values) - run_start) >= min_run:
        mask[run_start : len(values)] = True

    return pd.Series(mask, index=values.index)


def _detect_trend_mask(values: pd.Series, min_points: int = 7) -> pd.Series:
    arr = values.to_numpy(dtype=float)
    n = len(arr)
    mask = np.zeros(n, dtype=bool)

    run_dir = 0
    run_start = 0

    for i in range(1, n):
        prev = arr[i - 1]
        curr = arr[i]

        if np.isnan(prev) or np.isnan(curr):
            run_dir = 0
            run_start = i
            continue

        diff = curr - prev
        step_dir = 1 if diff > 0 else (-1 if diff < 0 else 0)

        if step_dir == 0:
            run_dir = 0
            run_start = i
            continue

        if step_dir != run_dir:
            run_dir = step_dir
            run_start = i - 1

        run_len = i - run_start + 1
        if run_len >= min_points:
            mask[run_start : i + 1] = True

    return pd.Series(mask, index=values.index)


def _apply_spc_rules(df: pd.DataFrame, spec: ChartSpec) -> pd.DataFrame:
    out = df.copy()
    rules = spec.chart.spc_rules

    if rules.enable_outlier_rule:
        out["rule_outlier"] = (
            out["value"].notna()
            & out["ucl"].notna()
            & out["lcl"].notna()
            & ((out["value"] > out["ucl"]) | (out["value"] < out["lcl"]))
        )
    else:
        out["rule_outlier"] = False

    if rules.enable_shift_rule:
        out["rule_shift"] = _detect_shift_mask(
            out["value"], out["center"], min_run=rules.shift_run_length
        )
    else:
        out["rule_shift"] = False

    if rules.enable_trend_rule:
        out["rule_trend"] = _detect_trend_mask(out["value"], min_points=rules.trend_run_length)
    else:
        out["rule_trend"] = False

    out["special_cause"] = out[["rule_outlier", "rule_shift", "rule_trend"]].any(axis=1)

    return out


def _ensure_datetime_index(series: pd.Series) -> pd.Series:
    if not isinstance(series.index, pd.DatetimeIndex):
        series.index = pd.to_datetime(series.index, errors="coerce")
    return series.sort_index()


def _aggregate_numerator(spec: ChartSpec, numerator_events: pd.DataFrame) -> pd.Series:
    if numerator_events.empty:
        return pd.Series(dtype="float64", name="numerator")

    freq = _FREQ[spec.query.date_granularity.value]

    base = numerator_events.dropna(subset=["event_date"]).copy()
    base["event_date"] = pd.to_datetime(base["event_date"])
    base = base.set_index("event_date")

    agg = spec.query.aggregation

    if agg in {AggregationType.count, AggregationType.repeat_after_first_in_admission}:
        out = base.resample(freq).size().astype(float)
    elif agg == AggregationType.sum:
        out = base["metric_value"].astype(float).resample(freq).sum()
    elif agg == AggregationType.avg:
        out = base["metric_value"].astype(float).resample(freq).mean()
    elif agg == AggregationType.distinct_person_count:
        out = base["person_id"].resample(freq).nunique().astype(float)
    else:
        raise ValueError(f"Unsupported aggregation: {agg}")

    out.name = "numerator"
    return out


def _expand_bed_days(intervals: pd.DataFrame) -> pd.Series:
    if intervals.empty:
        return pd.Series(dtype="float64", name="denominator")

    day_totals: dict[pd.Timestamp, float] = {}
    for row in intervals.itertuples(index=False):
        if pd.isna(row.start_date) or pd.isna(row.end_date):
            continue

        start_dt = pd.to_datetime(row.start_date)
        end_dt = pd.to_datetime(row.end_date)
        if end_dt <= start_dt:
            continue

        # If end is a date-like midnight timestamp, treat it as inclusive date and
        # extend to the next midnight for day-based visit tables.
        if end_dt.time() == pd.Timestamp(0).time() and start_dt.time() == pd.Timestamp(0).time():
            end_dt = end_dt + pd.Timedelta(days=1)

        current_day = start_dt.floor("D")
        last_day = (end_dt - pd.Timedelta(microseconds=1)).floor("D")

        while current_day <= last_day:
            day_start = current_day
            day_end = current_day + pd.Timedelta(days=1)
            overlap_start = max(start_dt, day_start)
            overlap_end = min(end_dt, day_end)
            if overlap_end > overlap_start:
                minutes = (overlap_end - overlap_start).total_seconds() / 60.0
                day_totals[day_start] = day_totals.get(day_start, 0.0) + (minutes / 1440.0)
            current_day += pd.Timedelta(days=1)

    if not day_totals:
        return pd.Series(dtype="float64", name="denominator")

    out = pd.Series(day_totals, dtype="float64").sort_index()
    out.name = "denominator"
    return out


def _aggregate_denominator(
    spec: ChartSpec,
    numerator: pd.Series,
    denominator_events: pd.DataFrame,
) -> pd.Series:
    kind = spec.denominator.kind
    freq = _FREQ[spec.query.date_granularity.value]

    if numerator.empty:
        if spec.query.start_date and spec.query.end_date:
            idx = pd.date_range(spec.query.start_date, spec.query.end_date, freq=freq)
        else:
            return pd.Series(dtype="float64", name="denominator")
    else:
        idx = numerator.index

    if kind == DenominatorKind.none:
        return pd.Series(np.nan, index=idx, name="denominator")

    if kind == DenominatorKind.constant:
        assert spec.denominator.constant_value is not None
        return pd.Series(float(spec.denominator.constant_value), index=idx, name="denominator")

    if kind == DenominatorKind.table_count:
        if denominator_events.empty:
            return pd.Series(0.0, index=idx, name="denominator")
        d = denominator_events.dropna(subset=["event_date"]).copy().set_index("event_date")
        out = d.resample(freq).size().astype(float)
        out = out.reindex(idx, fill_value=0.0)
        out.name = "denominator"
        return out

    if kind == DenominatorKind.patient_bed_day:
        daily = _expand_bed_days(denominator_events)
        if daily.empty:
            return pd.Series(0.0, index=idx, name="denominator")
        out = _ensure_datetime_index(daily).resample(freq).sum()
        out = out.reindex(idx, fill_value=0.0)
        out.name = "denominator"
        return out

    raise ValueError(f"Unsupported denominator kind: {kind}")


def _control_limits(df: pd.DataFrame, chart_type: ChartType, spec: ChartSpec) -> pd.DataFrame:
    out = df.copy()
    out["center"] = np.nan
    out["ucl"] = np.nan
    out["lcl"] = np.nan
    out["moving_range"] = np.nan
    out["mr_center"] = np.nan
    out["mr_ucl"] = np.nan
    out["special_cause"] = False
    out["rule_outlier"] = False
    out["rule_shift"] = False
    out["rule_trend"] = False

    if out.empty:
        return out

    if chart_type == ChartType.run:
        center = out["value"].median()
        out["center"] = center
        return _apply_spc_rules(out, spec)

    if chart_type == ChartType.c:
        c_bar = out["value"].mean()
        sigma = math.sqrt(max(c_bar, 0.0))
        out["center"] = c_bar
        out["ucl"] = c_bar + (3 * sigma)
        out["lcl"] = np.maximum(0.0, c_bar - (3 * sigma))
        return _apply_spc_rules(out, spec)

    if chart_type == ChartType.p:
        valid = out["denominator"] > 0
        p_bar = (
            out.loc[valid, "numerator"].sum() / out.loc[valid, "denominator"].sum()
            if valid.any()
            else 0.0
        )
        out["center"] = p_bar * 100.0
        sigma = np.sqrt((p_bar * (1 - p_bar)) / out["denominator"].replace(0, np.nan)) * 100.0
        out["ucl"] = out["center"] + (3 * sigma)
        out["lcl"] = np.maximum(0.0, out["center"] - (3 * sigma))
        return _apply_spc_rules(out, spec)

    if chart_type == ChartType.u:
        valid = out["denominator"] > 0
        u_bar = (
            out.loc[valid, "numerator"].sum() / out.loc[valid, "denominator"].sum()
            if valid.any()
            else 0.0
        )
        out["center"] = u_bar
        sigma = np.sqrt(u_bar / out["denominator"].replace(0, np.nan))
        out["ucl"] = out["center"] + (3 * sigma)
        out["lcl"] = np.maximum(0.0, out["center"] - (3 * sigma))
        return _apply_spc_rules(out, spec)

    if chart_type == ChartType.xmr:
        x_bar = out["value"].mean()
        mr = out["value"].diff().abs().dropna()
        mr_bar = mr.mean() if not mr.empty else 0.0
        sigma = mr_bar / 1.128 if mr_bar else 0.0
        out["center"] = x_bar
        out["ucl"] = x_bar + (3 * sigma)
        out["lcl"] = np.maximum(0.0, x_bar - (3 * sigma))
        out["moving_range"] = out["value"].diff().abs()
        out["mr_center"] = mr_bar
        out["mr_ucl"] = mr_bar * 3.267 if mr_bar else np.nan
        return _apply_spc_rules(out, spec)

    raise ValueError(f"Unsupported chart type: {chart_type}")


def build_chart_dataset(spec: ChartSpec, engine) -> pd.DataFrame:
    if spec.query.aggregation == AggregationType.repeat_after_first_in_admission:
        spec.query.keep_only_repeats_after_first = True

    numerator_events = fetch_numerator_events(engine, spec)
    numerator = _aggregate_numerator(spec, numerator_events)

    if spec.denominator.kind == DenominatorKind.table_count:
        denominator_events = fetch_table_denominator_events(engine, spec)
    elif spec.denominator.kind == DenominatorKind.patient_bed_day:
        denominator_events = fetch_bed_day_intervals(engine, spec)
    else:
        denominator_events = pd.DataFrame()

    denominator = _aggregate_denominator(spec, numerator, denominator_events)

    if numerator.empty and not denominator.empty:
        numerator = pd.Series(0.0, index=denominator.index, name="numerator")

    df = pd.DataFrame({"numerator": numerator}).join(denominator, how="outer")
    df = df.fillna(0.0).sort_index()

    if spec.chart.y_axis_unit == YAxisUnit.absolute_number:
        df["value"] = df["numerator"]
    elif spec.chart.y_axis_unit == YAxisUnit.percentage:
        df["value"] = np.where(
            df["denominator"] > 0,
            (df["numerator"] / df["denominator"]) * 100.0,
            np.nan,
        )
    elif spec.chart.y_axis_unit == YAxisUnit.number_per_patient_bed_day:
        df["value"] = np.where(df["denominator"] > 0, df["numerator"] / df["denominator"], np.nan)
    else:
        raise ValueError(f"Unsupported y-axis unit: {spec.chart.y_axis_unit}")

    df = _control_limits(df, spec.chart.chart_type, spec)
    df.index.name = "period"
    return df.reset_index()
