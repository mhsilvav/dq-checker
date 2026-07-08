#!/usr/bin/env python3
"""
dq_checker.py
=============

Data Quality Dimensions Checker

Evaluates a dataset (CSV file or pandas DataFrame) against the 9
DMBOK2-R1 (2024) data quality dimensions and produces a traffic-light
report (green / yellow / red / n_a) per dimension, plus an overall
quality score.

This is a standalone, platform-independent, educational tool. It has
no dependency on any specific product, vendor, or business domain.

Author: Mariano Silva - Generated for general educational and practical use.
License: MIT (see README.md)

Usage (CLI):
    python dq_checker.py --input sample_data/sample.csv \
        --config config_example.yaml \
        --output-json reports/report.json \
        --html --output-html reports/report.html

Usage (as a library):
    from dq_checker import DataQualityChecker
    checker = DataQualityChecker(df, config)
    report = checker.run_all()
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

import pandas as pd

try:
    import yaml
except ImportError:
    yaml = None

try:
    from jinja2 import Template
    HAS_JINJA2 = True
except ImportError:
    HAS_JINJA2 = False


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DIMENSION_ORDER = [
    "accuracy",
    "completeness",
    "consistency",
    "validity",
    "uniqueness",
    "timeliness",
    "referential_integrity",
    "reasonableness",
    "currency",
]

GREEN_THRESHOLD = 80
YELLOW_THRESHOLD = 50

NOT_EVALUATED = "n_a"


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class DimensionResult:
    dimension: str
    score: Optional[float]
    traffic_light: str
    findings: str
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def traffic_light(score: Optional[float]) -> str:
    """Map a 0-100 score to a traffic light label."""
    if score is None:
        return NOT_EVALUATED
    if score >= GREEN_THRESHOLD:
        return "green"
    if score >= YELLOW_THRESHOLD:
        return "yellow"
    return "red"


def pct(numerator: float, denominator: float) -> float:
    """Safe percentage calculation, returns 100.0 if denominator is 0."""
    if denominator == 0:
        return 100.0
    return round(100.0 * numerator / denominator, 2)


def load_dataframe(input_path: str) -> pd.DataFrame:
    """Load a CSV file into a pandas DataFrame."""
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input file not found: {input_path}")
    return pd.read_csv(input_path)


def load_config(config_path: Optional[str]) -> Dict[str, Any]:
    """Load a YAML configuration file. Returns an empty dict if none given."""
    if not config_path:
        return {}
    if yaml is None:
        raise ImportError(
            "pyyaml is required to load configuration files. "
            "Install it with: pip install pyyaml"
        )
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Config file not found: {config_path}")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


# ---------------------------------------------------------------------------
# Core checker class
# ---------------------------------------------------------------------------

class DataQualityChecker:
    """
    Evaluates a pandas DataFrame against the 9 DMBOK2-R1 data quality
    dimensions.

    Dimensions that require external context (accuracy, timeliness,
    reasonableness, currency) will be marked as "n_a" (not
    evaluated) if the relevant configuration section is missing,
    rather than guessed at.
    """

    def __init__(self, df: pd.DataFrame, config: Optional[Dict[str, Any]] = None):
        self.df = df
        self.config = config or {}
        self.total_rows = len(df)
        self.total_cols = len(df.columns)

    # ------------------------------------------------------------------
    # 1. Accuracy
    # ------------------------------------------------------------------
    def check_accuracy(self) -> DimensionResult:
        cfg = self.config.get("accuracy")
        if not cfg or not cfg.get("checks"):
            return DimensionResult(
                dimension="accuracy",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings=(
                    "No se configuraron reglas de referencia (reference data / "
                    "business rules) para accuracy. Agrega la seccion "
                    "'accuracy.checks' en el YAML de configuracion."
                ),
            )

        total_checked = 0
        total_match = 0
        notes = []

        for check in cfg["checks"]:
            column = check.get("column")
            ref_file = check.get("reference_file")
            ref_column = check.get("reference_column", column)

            if column not in self.df.columns:
                notes.append(f"Columna '{column}' no existe en el dataset, se omite.")
                continue
            if not ref_file or not os.path.exists(ref_file):
                notes.append(f"Archivo de referencia no encontrado para '{column}'.")
                continue

            ref_df = pd.read_csv(ref_file)
            if ref_column not in ref_df.columns:
                notes.append(f"Columna de referencia '{ref_column}' no existe.")
                continue

            valid_values = set(ref_df[ref_column].dropna().astype(str))
            series = self.df[column].dropna().astype(str)

            matches = series.isin(valid_values).sum()
            total_checked += len(series)
            total_match += matches
            notes.append(
                f"{column}: {matches}/{len(series)} valores coinciden con la referencia."
            )

        score = pct(total_match, total_checked) if total_checked else None
        findings = " ".join(notes) if notes else "Sin datos evaluados."
        return DimensionResult(
            dimension="accuracy",
            score=score,
            traffic_light=traffic_light(score),
            findings=findings,
            details={"checked_values": total_checked, "matching_values": total_match},
        )

    # ------------------------------------------------------------------
    # 2. Completeness
    # ------------------------------------------------------------------
    def check_completeness(self) -> DimensionResult:
        cfg = self.config.get("completeness", {})
        required_columns = cfg.get("required_columns") or list(self.df.columns)
        required_columns = [c for c in required_columns if c in self.df.columns]

        if not required_columns:
            return DimensionResult(
                dimension="completeness",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings="Ninguna de las columnas requeridas existe en el dataset.",
            )

        total_cells = len(self.df) * len(required_columns)
        missing_cells = self.df[required_columns].isna().sum().sum()
        filled_cells = total_cells - missing_cells

        score = pct(filled_cells, total_cells)
        per_col = self.df[required_columns].isna().sum()
        worst_cols = per_col[per_col > 0].sort_values(ascending=False)

        findings = f"{missing_cells} de {total_cells} valores requeridos estan vacios."
        if not worst_cols.empty:
            top = ", ".join(f"{c} ({v} faltantes)" for c, v in worst_cols.head(5).items())
            findings += f" Columnas con mas vacios: {top}."

        return DimensionResult(
            dimension="completeness",
            score=score,
            traffic_light=traffic_light(score),
            findings=findings,
            details={"missing_cells": int(missing_cells), "total_cells": int(total_cells)},
        )

    # ------------------------------------------------------------------
    # 3. Consistency
    # ------------------------------------------------------------------
    def check_consistency(self) -> DimensionResult:
        cfg = self.config.get("consistency", {})
        pairs = cfg.get("column_pairs")

        if not pairs:
            return DimensionResult(
                dimension="consistency",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings=(
                    "No se configuraron pares de columnas a comparar. Agrega "
                    "'consistency.column_pairs' en el YAML."
                ),
            )

        total_compared = 0
        total_match = 0
        notes = []

        for pair in pairs:
            col_a, col_b = pair[0], pair[1]
            if col_a not in self.df.columns or col_b not in self.df.columns:
                notes.append(f"Par ({col_a}, {col_b}) omitido, columna faltante.")
                continue
            both_present = self.df[[col_a, col_b]].dropna()
            if both_present.empty:
                continue
            matches = (both_present[col_a].astype(str) == both_present[col_b].astype(str)).sum()
            total_compared += len(both_present)
            total_match += matches
            notes.append(f"{col_a} vs {col_b}: {matches}/{len(both_present)} coinciden.")

        score = pct(total_match, total_compared) if total_compared else None
        findings = " ".join(notes) if notes else "Sin pares validos para comparar."
        return DimensionResult(
            dimension="consistency",
            score=score,
            traffic_light=traffic_light(score),
            findings=findings,
            details={"compared": total_compared, "matching": total_match},
        )

    # ------------------------------------------------------------------
    # 4. Validity
    # ------------------------------------------------------------------
    def check_validity(self) -> DimensionResult:
        cfg = self.config.get("validity", {})
        rules = cfg.get("rules")

        if not rules:
            return DimensionResult(
                dimension="validity",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings=(
                    "No se configuraron reglas de formato/negocio. Agrega "
                    "'validity.rules' en el YAML."
                ),
            )

        total_checked = 0
        total_valid = 0
        notes = []

        for rule in rules:
            column = rule.get("column")
            if column not in self.df.columns:
                notes.append(f"Columna '{column}' no existe, se omite.")
                continue

            series = self.df[column].dropna()
            if series.empty:
                continue

            valid_mask = pd.Series(True, index=series.index)

            if "regex" in rule:
                pattern = re.compile(rule["regex"])
                valid_mask &= series.astype(str).apply(lambda v: bool(pattern.match(v)))

            if "allowed_values" in rule:
                valid_mask &= series.astype(str).isin([str(v) for v in rule["allowed_values"]])

            if "min" in rule or "max" in rule:
                numeric = pd.to_numeric(series, errors="coerce")
                if "min" in rule:
                    valid_mask &= numeric >= rule["min"]
                if "max" in rule:
                    valid_mask &= numeric <= rule["max"]

            valid_count = int(valid_mask.sum())
            total_checked += len(series)
            total_valid += valid_count
            notes.append(f"{column}: {valid_count}/{len(series)} valores validos.")

        score = pct(total_valid, total_checked) if total_checked else None
        findings = " ".join(notes) if notes else "Sin columnas evaluadas."
        return DimensionResult(
            dimension="validity",
            score=score,
            traffic_light=traffic_light(score),
            findings=findings,
            details={"checked": total_checked, "valid": total_valid},
        )

    # ------------------------------------------------------------------
    # 5. Uniqueness
    # ------------------------------------------------------------------
    def check_uniqueness(self) -> DimensionResult:
        cfg = self.config.get("uniqueness", {})
        key_columns = cfg.get("key_columns") or list(self.df.columns)
        key_columns = [c for c in key_columns if c in self.df.columns]

        if not key_columns:
            return DimensionResult(
                dimension="uniqueness",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings="No hay columnas validas para evaluar unicidad.",
            )

        total = len(self.df)
        duplicated = int(self.df.duplicated(subset=key_columns, keep="first").sum())
        unique_count = total - duplicated

        score = pct(unique_count, total)
        findings = (
            f"{duplicated} registros duplicados de {total}, "
            f"segun clave: {', '.join(key_columns)}."
        )

        return DimensionResult(
            dimension="uniqueness",
            score=score,
            traffic_light=traffic_light(score),
            findings=findings,
            details={"duplicates": duplicated, "total_rows": total},
        )

    # ------------------------------------------------------------------
    # 6. Timeliness
    # ------------------------------------------------------------------
    def check_timeliness(self) -> DimensionResult:
        cfg = self.config.get("timeliness")
        if not cfg or not cfg.get("date_column"):
            return DimensionResult(
                dimension="timeliness",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings=(
                    "No se configuro 'timeliness.date_column' ni la frecuencia "
                    "esperada de actualizacion."
                ),
            )

        date_column = cfg["date_column"]
        max_age_days = cfg.get("max_age_days", 30)

        if date_column not in self.df.columns:
            return DimensionResult(
                dimension="timeliness",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings=f"Columna de fecha '{date_column}' no existe en el dataset.",
            )

        dates = pd.to_datetime(self.df[date_column], errors="coerce")
        valid_dates = dates.dropna()

        if valid_dates.empty:
            return DimensionResult(
                dimension="timeliness",
                score=0.0,
                traffic_light=traffic_light(0.0),
                findings=f"No se pudieron interpretar fechas en '{date_column}'.",
            )

        now = pd.Timestamp(cfg.get("reference_date", datetime.now()))
        age_days = (now - valid_dates).dt.days
        within_freq = (age_days <= max_age_days).sum()

        score = pct(within_freq, len(valid_dates))
        findings = (
            f"{within_freq}/{len(valid_dates)} registros actualizados dentro de "
            f"{max_age_days} dias (frecuencia esperada)."
        )

        return DimensionResult(
            dimension="timeliness",
            score=score,
            traffic_light=traffic_light(score),
            findings=findings,
            details={"within_frequency": int(within_freq), "max_age_days": max_age_days},
        )

    # ------------------------------------------------------------------
    # 7. Referential Integrity
    # ------------------------------------------------------------------
    def check_referential_integrity(self) -> DimensionResult:
        cfg = self.config.get("referential_integrity", {})
        checks = cfg.get("checks")

        if not checks:
            return DimensionResult(
                dimension="referential_integrity",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings=(
                    "No se configuraron relaciones de llave foranea. Agrega "
                    "'referential_integrity.checks' en el YAML."
                ),
            )

        total_checked = 0
        total_valid = 0
        notes = []

        for check in checks:
            column = check.get("column")
            ref_file = check.get("reference_file")
            ref_column = check.get("reference_column", column)

            if column not in self.df.columns:
                notes.append(f"Columna '{column}' no existe, se omite.")
                continue
            if not ref_file or not os.path.exists(ref_file):
                notes.append(f"Archivo de referencia no encontrado para '{column}'.")
                continue

            ref_df = pd.read_csv(ref_file)
            if ref_column not in ref_df.columns:
                notes.append(f"Columna de referencia '{ref_column}' no existe.")
                continue

            valid_keys = set(ref_df[ref_column].dropna().astype(str))
            series = self.df[column].dropna().astype(str)
            valid_count = int(series.isin(valid_keys).sum())

            total_checked += len(series)
            total_valid += valid_count
            notes.append(
                f"{column}: {valid_count}/{len(series)} llaves foraneas validas."
            )

        score = pct(total_valid, total_checked) if total_checked else None
        findings = " ".join(notes) if notes else "Sin relaciones evaluadas."
        return DimensionResult(
            dimension="referential_integrity",
            score=score,
            traffic_light=traffic_light(score),
            findings=findings,
            details={"checked": total_checked, "valid": total_valid},
        )

    # ------------------------------------------------------------------
    # 8. Reasonableness
    # ------------------------------------------------------------------
    def check_reasonableness(self) -> DimensionResult:
        cfg = self.config.get("reasonableness", {})
        rules = cfg.get("rules")

        if not rules:
            return DimensionResult(
                dimension="reasonableness",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings=(
                    "No se configuraron rangos plausibles de negocio. Agrega "
                    "'reasonableness.rules' en el YAML."
                ),
            )

        total_checked = 0
        total_valid = 0
        notes = []

        for rule in rules:
            column = rule.get("column")
            if column not in self.df.columns:
                notes.append(f"Columna '{column}' no existe, se omite.")
                continue

            series = pd.to_numeric(self.df[column], errors="coerce").dropna()
            if series.empty:
                continue

            valid_mask = pd.Series(True, index=series.index)
            if "min" in rule:
                valid_mask &= series >= rule["min"]
            if "max" in rule:
                valid_mask &= series <= rule["max"]

            valid_count = int(valid_mask.sum())
            total_checked += len(series)
            total_valid += valid_count
            notes.append(
                f"{column}: {valid_count}/{len(series)} valores dentro de rango plausible."
            )

        score = pct(total_valid, total_checked) if total_checked else None
        findings = " ".join(notes) if notes else "Sin columnas evaluadas."
        return DimensionResult(
            dimension="reasonableness",
            score=score,
            traffic_light=traffic_light(score),
            findings=findings,
            details={"checked": total_checked, "valid": total_valid},
        )

    # ------------------------------------------------------------------
    # 9. Currency
    # ------------------------------------------------------------------
    def check_currency(self) -> DimensionResult:
        """
        Currency measures whether a data VALUE still reflects current
        reality, regardless of when it was loaded. This is different from
        Timeliness, which measures whether the dataset/pipeline is
        refreshed within the expected cadence.

        Different attributes decay at different rates (a price can go
        stale in a day, a mailing address in a year), so this dimension
        is configured per column, each with its own reference date
        column and its own maximum acceptable age.
        """
        cfg = self.config.get("currency")
        if not cfg or not cfg.get("checks"):
            return DimensionResult(
                dimension="currency",
                score=None,
                traffic_light=NOT_EVALUATED,
                findings=(
                    "No se configuraron reglas de vigencia (currency). Agrega "
                    "'currency.checks' en el YAML, indicando por columna cual "
                    "es la fecha de referencia y la antiguedad maxima aceptable."
                ),
            )

        now = pd.Timestamp(cfg.get("reference_date", datetime.now()))
        total_checked = 0
        total_current = 0
        notes = []

        for check in cfg["checks"]:
            column = check.get("column")
            date_column = check.get("date_column")
            max_age_days = check.get("max_age_days", 365)

            if column not in self.df.columns:
                notes.append(f"Columna '{column}' no existe, se omite.")
                continue
            if not date_column or date_column not in self.df.columns:
                notes.append(f"Columna de fecha '{date_column}' no existe, se omite.")
                continue

            subset = self.df[[column, date_column]].dropna()
            if subset.empty:
                continue

            dates = pd.to_datetime(subset[date_column], errors="coerce").dropna()
            if dates.empty:
                continue

            age_days = (now - dates).dt.days
            current_count = int((age_days <= max_age_days).sum())

            total_checked += len(dates)
            total_current += current_count
            notes.append(
                f"{column}: {current_count}/{len(dates)} valores vigentes "
                f"(antiguedad maxima aceptada: {max_age_days} dias)."
            )

        score = pct(total_current, total_checked) if total_checked else None
        findings = " ".join(notes) if notes else "Sin columnas evaluadas."
        return DimensionResult(
            dimension="currency",
            score=score,
            traffic_light=traffic_light(score),
            findings=findings,
            details={"checked": total_checked, "current": total_current},
        )

    # ------------------------------------------------------------------
    # Run everything
    # ------------------------------------------------------------------
    def run_all(self) -> Dict[str, Any]:
        checks = {
            "accuracy": self.check_accuracy,
            "completeness": self.check_completeness,
            "consistency": self.check_consistency,
            "validity": self.check_validity,
            "uniqueness": self.check_uniqueness,
            "timeliness": self.check_timeliness,
            "referential_integrity": self.check_referential_integrity,
            "reasonableness": self.check_reasonableness,
            "currency": self.check_currency,
        }

        results = {name: fn().to_dict() for name, fn in checks.items()}

        evaluated_scores = [
            r["score"] for r in results.values() if r["score"] is not None
        ]
        overall_score = round(sum(evaluated_scores) / len(evaluated_scores), 2) if evaluated_scores else None

        report = {
            "generated_at": datetime.now().isoformat(),
            "dataset_shape": {"rows": self.total_rows, "columns": self.total_cols},
            "dimensions": results,
            "overall_score": overall_score,
            "overall_traffic_light": traffic_light(overall_score),
            "dimensions_evaluated": len(evaluated_scores),
            "dimensions_not_evaluated": len(DIMENSION_ORDER) - len(evaluated_scores),
        }
        return report


# ---------------------------------------------------------------------------
# Reporting helpers
# ---------------------------------------------------------------------------

def print_cli_report(report: Dict[str, Any]) -> None:
    """Prints a readable traffic-light report to the console."""
    light_symbol = {"green": "[VERDE]", "yellow": "[AMARILLO]", "red": "[ROJO]", NOT_EVALUATED: "[N/A]"}

    print("=" * 70)
    print("REPORTE DE CALIDAD DE DATOS - 9 Dimensiones DMBOK2-R1")
    print("=" * 70)
    print(f"Generado: {report['generated_at']}")
    print(f"Dataset: {report['dataset_shape']['rows']} filas x {report['dataset_shape']['columns']} columnas")
    print("-" * 70)

    for dim in DIMENSION_ORDER:
        result = report["dimensions"][dim]
        light = light_symbol.get(result["traffic_light"], result["traffic_light"])
        score_str = f"{result['score']:.2f}" if result["score"] is not None else "N/A"
        print(f"{dim.upper():<24} {light:<12} score: {score_str}")
        print(f"    {result['findings']}")

    print("-" * 70)
    overall_light = light_symbol.get(report["overall_traffic_light"], report["overall_traffic_light"])
    overall_str = f"{report['overall_score']:.2f}" if report["overall_score"] is not None else "N/A"
    print(f"SCORE GENERAL: {overall_str}  {overall_light}")
    print(
        f"Dimensiones evaluadas: {report['dimensions_evaluated']}/9 "
        f"(no evaluadas por falta de configuracion: {report['dimensions_not_evaluated']})"
    )
    print("=" * 70)


HTML_TEMPLATE_STR = """
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>Reporte de Calidad de Datos</title>
<style>
  body { font-family: Arial, Helvetica, sans-serif; margin: 40px; background: #f7f7f9; color: #222; }
  h1 { font-size: 22px; }
  .summary { background: #fff; padding: 16px 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
  table { width: 100%; border-collapse: collapse; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
  th, td { text-align: left; padding: 10px 14px; border-bottom: 1px solid #e5e5e5; }
  th { background: #333; color: #fff; }
  .light { display: inline-block; width: 14px; height: 14px; border-radius: 50%; margin-right: 6px; vertical-align: middle; }
  .green { background: #2e7d32; }
  .yellow { background: #f9a825; }
  .red { background: #c62828; }
  .n_a { background: #9e9e9e; }
  .findings { font-size: 13px; color: #555; }
  .score { font-weight: bold; }
</style>
</head>
<body>
  <h1>Reporte de Calidad de Datos (9 Dimensiones DMBOK2-R1)</h1>
  <div class="summary">
    <p>Generado: {{ generated_at }}</p>
    <p>Dataset: {{ rows }} filas x {{ cols }} columnas</p>
    <p>Score general: <span class="score">{{ overall_score }}</span>
       <span class="light {{ overall_light }}"></span>{{ overall_light }}</p>
    <p>Dimensiones evaluadas: {{ dims_evaluated }}/9</p>
  </div>
  <table>
    <tr><th>Dimension</th><th>Semaforo</th><th>Score</th><th>Hallazgos</th></tr>
    {% for row in rows_data %}
    <tr>
      <td>{{ row.name }}</td>
      <td><span class="light {{ row.light }}"></span>{{ row.light }}</td>
      <td>{{ row.score }}</td>
      <td class="findings">{{ row.findings }}</td>
    </tr>
    {% endfor %}
  </table>
</body>
</html>
"""


def render_html_report(report: Dict[str, Any]) -> str:
    """Renders the report as a standalone HTML dashboard. Uses jinja2 if
    available, otherwise falls back to plain string formatting."""

    rows_data = []
    for dim in DIMENSION_ORDER:
        result = report["dimensions"][dim]
        score_str = f"{result['score']:.2f}" if result["score"] is not None else "N/A"
        rows_data.append({
            "name": dim.replace("_", " ").title(),
            "light": result["traffic_light"],
            "score": score_str,
            "findings": result["findings"],
        })

    overall_score = (
        f"{report['overall_score']:.2f}" if report["overall_score"] is not None else "N/A"
    )

    context = {
        "generated_at": report["generated_at"],
        "rows": report["dataset_shape"]["rows"],
        "cols": report["dataset_shape"]["columns"],
        "overall_score": overall_score,
        "overall_light": report["overall_traffic_light"],
        "dims_evaluated": report["dimensions_evaluated"],
        "rows_data": rows_data,
    }

    if HAS_JINJA2:
        template = Template(HTML_TEMPLATE_STR)
        return template.render(**context)

    # Fallback: manual string substitution without jinja2
    rows_html = ""
    for r in rows_data:
        rows_html += (
            f"<tr><td>{r['name']}</td>"
            f"<td><span class='light {r['light']}'></span>{r['light']}</td>"
            f"<td>{r['score']}</td>"
            f"<td class='findings'>{r['findings']}</td></tr>\n"
        )

    html = HTML_TEMPLATE_STR
    html = html.replace("{{ generated_at }}", str(context["generated_at"]))
    html = html.replace("{{ rows }}", str(context["rows"]))
    html = html.replace("{{ cols }}", str(context["cols"]))
    html = html.replace("{{ overall_score }}", str(context["overall_score"]))
    html = html.replace("{{ overall_light }}", str(context["overall_light"]))
    html = html.replace("{{ dims_evaluated }}", str(context["dims_evaluated"]))
    # Replace the loop block with the manually built rows
    loop_start = html.find("{% for row in rows_data %}")
    loop_end = html.find("{% endfor %}") + len("{% endfor %}")
    html = html[:loop_start] + rows_html + html[loop_end:]
    return html


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Data Quality Dimensions Checker - 9 dimensiones DMBOK2-R1"
    )
    parser.add_argument("--input", required=True, help="Ruta al archivo CSV a evaluar")
    parser.add_argument("--config", required=False, help="Ruta al archivo YAML de configuracion")
    parser.add_argument(
        "--output-json",
        default="reports/report.json",
        help="Ruta de salida para el reporte JSON",
    )
    parser.add_argument(
        "--html",
        action="store_true",
        help="Generar tambien un reporte HTML (dashboard)",
    )
    parser.add_argument(
        "--output-html",
        default="reports/report.html",
        help="Ruta de salida para el reporte HTML (solo si se usa --html)",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="No imprimir el reporte en consola",
    )

    args = parser.parse_args()

    df = load_dataframe(args.input)
    config = load_config(args.config)

    checker = DataQualityChecker(df, config)
    report = checker.run_all()

    if not args.quiet:
        print_cli_report(report)

    def _json_default(obj):
        if hasattr(obj, "item"):  # numpy scalar types (int64, float64, bool_)
            return obj.item()
        return str(obj)

    os.makedirs(os.path.dirname(args.output_json) or ".", exist_ok=True)
    with open(args.output_json, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False, default=_json_default)
    print(f"\nReporte JSON guardado en: {args.output_json}")

    if args.html:
        os.makedirs(os.path.dirname(args.output_html) or ".", exist_ok=True)
        html_content = render_html_report(report)
        with open(args.output_html, "w", encoding="utf-8") as f:
            f.write(html_content)
        print(f"Reporte HTML guardado en: {args.output_html}")


if __name__ == "__main__":
    main()
