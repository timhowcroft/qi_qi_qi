from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .config import ChartSpec, ChartType, YAxisUnit


def _add_interventions(fig: go.Figure, spec: ChartSpec, row: int | str | None = None) -> None:
    for idx, event in enumerate(spec.chart.interventions):
        try:
            event_date = pd.to_datetime(event.date)
        except Exception:
            continue

        text = event.label or f"Intervention {idx + 1}"
        kwargs: dict = {
            "x": event_date,
            "line_width": 2,
            "line_dash": event.line_dash,
            "line_color": event.color,
            "annotation_text": text,
            "annotation_position": "top left",
            "annotation_font_color": event.color,
        }
        if row is not None:
            kwargs["row"] = row
            kwargs["col"] = 1
        fig.add_vline(**kwargs)


def _default_y_label(unit: YAxisUnit) -> str:
    if unit == YAxisUnit.absolute_number:
        return "Absolute Number"
    if unit == YAxisUnit.number_per_patient_bed_day:
        return "Number Per Patient Bed Day"
    if unit == YAxisUnit.percentage:
        return "Percentage (%)"
    return "Value"


def _add_rule_highlights(fig: go.Figure, chart_df: pd.DataFrame, row: int | None = None) -> None:
    specs = [
        ("rule_shift", "Shift (7+)", "#f08c00", "square"),
        ("rule_trend", "Trend (7+)", "#5f3dc4", "triangle-up"),
        # Draw outliers last so they remain visible above other rule markers.
        ("rule_outlier", "Outlier", "#e03131", "diamond"),
    ]

    for col, label, color, symbol in specs:
        if col not in chart_df.columns:
            continue
        flagged = chart_df[chart_df[col].fillna(False)]
        if flagged.empty:
            continue

        trace = go.Scatter(
            x=flagged["period"],
            y=flagged["value"],
            mode="markers",
            name=label,
            marker={
                "size": 11,
                "color": color,
                "symbol": symbol,
                "line": {"width": 1, "color": "#212529"},
            },
            hovertemplate=f"%{{x|%Y-%m-%d}}<br>{label}: %{{y:.3f}}<extra></extra>",
        )

        if row is None:
            fig.add_trace(trace)
        else:
            fig.add_trace(trace, row=row, col=1)


def build_figure(spec: ChartSpec, chart_df: pd.DataFrame) -> go.Figure:
    y_label = spec.chart.y_axis_label or _default_y_label(spec.chart.y_axis_unit)

    if spec.chart.chart_type == ChartType.xmr:
        fig = make_subplots(
            rows=2,
            cols=1,
            shared_xaxes=True,
            vertical_spacing=0.08,
            row_heights=[0.72, 0.28],
            subplot_titles=("Observed Value (X)", "Moving Range (mR)"),
        )

        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["value"],
                mode="lines+markers",
                name="Observed",
                line={"color": "#0b7285", "width": 3},
                marker={"size": 8, "color": "#1098ad", "line": {"width": 1, "color": "#0b7285"}},
                hovertemplate="%{x|%Y-%m-%d}<br>Value: %{y:.3f}<extra></extra>",
            ),
            row=1,
            col=1,
        )

        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["center"],
                mode="lines",
                name="Mean",
                line={"color": "#f08c00", "width": 2, "dash": "dash"},
            ),
            row=1,
            col=1,
        )

        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["ucl"],
                mode="lines",
                name="UCL",
                line={"color": "#c92a2a", "width": 2, "dash": "dot"},
            ),
            row=1,
            col=1,
        )

        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["lcl"],
                mode="lines",
                name="LCL",
                line={"color": "#c92a2a", "width": 2, "dash": "dot"},
            ),
            row=1,
            col=1,
        )

        _add_rule_highlights(fig, chart_df, row=1)

        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["moving_range"],
                mode="lines+markers",
                name="Moving Range",
                line={"color": "#495057", "width": 2},
                marker={"size": 7, "color": "#6c757d"},
                hovertemplate="%{x|%Y-%m-%d}<br>mR: %{y:.3f}<extra></extra>",
            ),
            row=2,
            col=1,
        )

        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["mr_center"],
                mode="lines",
                name="mR Mean",
                line={"color": "#f08c00", "width": 2, "dash": "dash"},
            ),
            row=2,
            col=1,
        )

        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["mr_ucl"],
                mode="lines",
                name="mR UCL",
                line={"color": "#c92a2a", "width": 2, "dash": "dot"},
            ),
            row=2,
            col=1,
        )

        title = spec.chart.title
        if spec.chart.subtitle:
            title = f"{spec.chart.title}<br><sup>{spec.chart.subtitle}</sup>"

        fig.update_layout(
            title={"text": title, "x": 0.02, "xanchor": "left"},
            template="plotly_white",
            font={"family": "Segoe UI, Calibri, Arial", "size": 14, "color": "#1f2d3d"},
            legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0.01},
            margin={"l": 70, "r": 30, "t": 110, "b": 70},
            paper_bgcolor="#f8fbfd",
            plot_bgcolor="#ffffff",
            hovermode="x unified",
        )
        fig.update_xaxes(showgrid=True, gridcolor="#dbe4ea", tickformat="%b %Y", row=2, col=1)
        fig.update_xaxes(showline=True, linewidth=1, linecolor="#94a3b8")
        fig.update_yaxes(
            title_text=y_label,
            showgrid=True,
            gridcolor="#dbe4ea",
            zeroline=False,
            showline=True,
            linewidth=1,
            linecolor="#94a3b8",
            row=1,
            col=1,
        )
        fig.update_yaxes(
            title_text="Moving Range",
            showgrid=True,
            gridcolor="#dbe4ea",
            zeroline=False,
            showline=True,
            linewidth=1,
            linecolor="#94a3b8",
            row=2,
            col=1,
        )

        _add_interventions(fig, spec, row="all")

        return fig

    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=chart_df["period"],
            y=chart_df["value"],
            mode="lines+markers",
            name="Observed",
            line={"color": "#0b7285", "width": 3},
            marker={"size": 8, "color": "#1098ad", "line": {"width": 1, "color": "#0b7285"}},
            hovertemplate="%{x|%Y-%m-%d}<br>Value: %{y:.3f}<extra></extra>",
        )
    )

    if "center" in chart_df and chart_df["center"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["center"],
                mode="lines",
                name="Center Line",
                line={"color": "#f08c00", "width": 2, "dash": "dash"},
            )
        )

    if "ucl" in chart_df and chart_df["ucl"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["ucl"],
                mode="lines",
                name="UCL",
                line={"color": "#c92a2a", "width": 2, "dash": "dot"},
            )
        )

    if "lcl" in chart_df and chart_df["lcl"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=chart_df["period"],
                y=chart_df["lcl"],
                mode="lines",
                name="LCL",
                line={"color": "#c92a2a", "width": 2, "dash": "dot"},
            )
        )

    _add_rule_highlights(fig, chart_df)

    title = spec.chart.title
    if spec.chart.subtitle:
        title = f"{spec.chart.title}<br><sup>{spec.chart.subtitle}</sup>"

    fig.update_layout(
        title={"text": title, "x": 0.02, "xanchor": "left"},
        template="plotly_white",
        font={"family": "Segoe UI, Calibri, Arial", "size": 14, "color": "#1f2d3d"},
        xaxis={"title": "Time", "showgrid": True, "gridcolor": "#dbe4ea", "tickformat": "%b %Y"},
        yaxis={"title": y_label, "showgrid": True, "gridcolor": "#dbe4ea", "zeroline": False},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0.01},
        margin={"l": 60, "r": 30, "t": 100, "b": 60},
        paper_bgcolor="#f8fbfd",
        plot_bgcolor="#ffffff",
        hovermode="x unified",
    )

    fig.update_xaxes(showline=True, linewidth=1, linecolor="#94a3b8")
    fig.update_yaxes(showline=True, linewidth=1, linecolor="#94a3b8")

    _add_interventions(fig, spec)

    return fig
