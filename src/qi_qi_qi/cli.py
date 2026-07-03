from __future__ import annotations

from pathlib import Path

import typer

from .analytics import build_chart_dataset
from .charts import build_figure
from .config import ChartSpec, load_spec
from .omop import get_engine

app = typer.Typer(help="Generate NHS QI and SPC charts from OMOP SQL Server data using TOML specs.")


def _load(spec_path: Path) -> ChartSpec:
    if not spec_path.exists():
        raise typer.BadParameter(f"Spec file not found: {spec_path}")
    return load_spec(spec_path)


@app.command()
def validate(
    spec: Path = typer.Argument(..., help="Path to the TOML chart specification."),
) -> None:
    """Validate a TOML chart specification without running a query."""
    parsed = _load(spec)
    typer.echo(f"Spec is valid for chart '{parsed.chart.title}'.")


@app.command()
def render(
    spec: Path = typer.Argument(..., help="Path to the TOML chart specification."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Override output HTML path."),
    csv_output: Path | None = typer.Option(
        None,
        "--csv-output",
        help="Optional CSV output for chart data (period, numerator, denominator, value, limits).",
    ),
) -> None:
    """Run the OMOP query and render the chart."""
    parsed = _load(spec)
    engine = get_engine(parsed)

    chart_df = build_chart_dataset(parsed, engine)
    fig = build_figure(parsed, chart_df)

    html_path = output or Path(parsed.chart.output_html)
    fig.write_html(str(html_path), include_plotlyjs="cdn", full_html=True)

    if csv_output:
        chart_df.to_csv(csv_output, index=False)
    elif parsed.chart.output_csv:
        chart_df.to_csv(parsed.chart.output_csv, index=False)

    typer.echo(f"Chart written to: {html_path}")


if __name__ == "__main__":
    app()
