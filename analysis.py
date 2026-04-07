from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


REQUIRED_COLUMNS = {
    "SCENARIO_NAME",
    "SCHEDULE_TYPE",
    "START_DATETIME",
    "SOC",
    "CHARGE_ENERGY",
    "DISCHARGE_ENERGY",
    "PRICE_ENERGY",
}

REVENUE_COLUMN_CANDIDATES = ["REVENUE_ENERGY", "REVENUE"]


@dataclass
class DatasetContext:
    frame: pd.DataFrame
    metadata: dict[str, Any]


def infer_interval_minutes(frame: pd.DataFrame) -> float | None:
    ordered = frame["START_DATETIME"].drop_duplicates().sort_values()
    deltas = ordered.diff().dropna()
    if deltas.empty:
        return None
    return round(float(deltas.mode().iloc[0].total_seconds() / 60.0), 2)


def load_dataset(csv_path: Path) -> DatasetContext:
    frame = pd.read_csv(csv_path)
    revenue_column = next(
        (column for column in REVENUE_COLUMN_CANDIDATES if column in frame.columns),
        None,
    )
    normalized_columns = set(frame.columns)
    if revenue_column is not None:
        normalized_columns.add("REVENUE_ENERGY")
    missing_columns = sorted(REQUIRED_COLUMNS - normalized_columns)
    if missing_columns:
        raise ValueError(f"Missing required columns: {', '.join(missing_columns)}")
    if revenue_column != "REVENUE_ENERGY":
        frame = frame.rename(columns={revenue_column: "REVENUE_ENERGY"})

    frame["START_DATETIME"] = pd.to_datetime(frame["START_DATETIME"], utc=False)
    for column in [
        "SOC",
        "CHARGE_ENERGY",
        "DISCHARGE_ENERGY",
        "PRICE_ENERGY",
        "REVENUE_ENERGY",
    ]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(0.0)

    frame = frame.sort_values(
        ["START_DATETIME", "SCENARIO_NAME", "SCHEDULE_TYPE"]
    ).reset_index(drop=True)
    metadata = {
        "rows": int(len(frame)),
        "scenarios": sorted(frame["SCENARIO_NAME"].dropna().unique().tolist()),
        "schedule_types": sorted(frame["SCHEDULE_TYPE"].dropna().unique().tolist()),
        "start": str(frame["START_DATETIME"].min()),
        "end": str(frame["START_DATETIME"].max()),
        "interval_minutes": infer_interval_minutes(frame),
    }
    return DatasetContext(frame=frame, metadata=metadata)


class AnalysisTools:
    def __init__(self, context: DatasetContext) -> None:
        self.frame = context.frame.copy()
        schedule_types = set(self.frame["SCHEDULE_TYPE"].dropna().astype(str))
        if "cleared" in schedule_types:
            self.analysis_frame = self.frame.loc[
                self.frame["SCHEDULE_TYPE"] == "cleared"
            ].copy()
        else:
            self.analysis_frame = self.frame.copy()

    def compute_revenue_summary(self) -> dict[str, Any]:
        revenue_by_scenario = (
            self.analysis_frame.groupby("SCENARIO_NAME", dropna=False)["REVENUE_ENERGY"]
            .sum()
            .sort_index()
        )
        energy_by_scenario = (
            self.analysis_frame.groupby("SCENARIO_NAME", dropna=False)[
                ["CHARGE_ENERGY", "DISCHARGE_ENERGY"]
            ]
            .sum()
            .sort_index()
        )
        historical = float(revenue_by_scenario.get("historical", math.nan))
        perfect = float(revenue_by_scenario.get("perfect", math.nan))
        gap = perfect - historical
        gap_pct = None
        if not math.isnan(historical) and historical != 0:
            gap_pct = round((gap / historical) * 100, 2)
        return {
            "analysis_schedule_type": "cleared"
            if self.analysis_frame is not self.frame
            else "all_rows",
            "historical_revenue": round(historical, 2),
            "perfect_revenue": round(perfect, 2),
            "revenue_gap": round(gap, 2),
            "revenue_gap_pct_of_historical": gap_pct,
            "energy_by_scenario": json.loads(
                energy_by_scenario.round(4).to_json(orient="index")
            ),
        }

    def identify_high_price_intervals(self, top_n: int = 12) -> dict[str, Any]:
        scored = self.analysis_frame.copy()
        scored["net_dispatch"] = (
            scored["DISCHARGE_ENERGY"] - scored["CHARGE_ENERGY"]
        ).round(4)
        top_prices = (
            scored.sort_values("PRICE_ENERGY", ascending=False)
            .loc[
                :,
                [
                    "START_DATETIME",
                    "SCENARIO_NAME",
                    "SCHEDULE_TYPE",
                    "PRICE_ENERGY",
                    "DISCHARGE_ENERGY",
                    "CHARGE_ENERGY",
                    "REVENUE_ENERGY",
                    "net_dispatch",
                    "SOC",
                ],
            ]
            .head(top_n)
        )
        return {
            "top_n": top_n,
            "scenario_counts_in_top_price_intervals": top_prices.groupby(
                "SCENARIO_NAME"
            )["START_DATETIME"].count().to_dict(),
            "intervals": json.loads(top_prices.round(4).to_json(orient="records")),
        }

    def compare_dispatch(self, top_n: int = 10) -> dict[str, Any]:
        pivot = (
            self.analysis_frame.pivot_table(
                index="START_DATETIME",
                columns="SCENARIO_NAME",
                values=["CHARGE_ENERGY", "DISCHARGE_ENERGY", "REVENUE_ENERGY", "SOC"],
                aggfunc="sum",
            )
            .sort_index()
            .fillna(0.0)
        )
        flat = pivot.copy()
        flat.columns = [f"{metric}_{scenario}" for metric, scenario in flat.columns]
        for column in [
            "CHARGE_ENERGY_historical",
            "DISCHARGE_ENERGY_historical",
            "REVENUE_ENERGY_historical",
            "SOC_historical",
            "CHARGE_ENERGY_perfect",
            "DISCHARGE_ENERGY_perfect",
            "REVENUE_ENERGY_perfect",
            "SOC_perfect",
        ]:
            if column not in flat.columns:
                flat[column] = 0.0

        flat["discharge_diff"] = (
            flat["DISCHARGE_ENERGY_perfect"] - flat["DISCHARGE_ENERGY_historical"]
        )
        flat["charge_diff"] = (
            flat["CHARGE_ENERGY_perfect"] - flat["CHARGE_ENERGY_historical"]
        )
        flat["revenue_diff"] = (
            flat["REVENUE_ENERGY_perfect"] - flat["REVENUE_ENERGY_historical"]
        )
        flat["soc_diff"] = flat["SOC_perfect"] - flat["SOC_historical"]

        ranking = (
            flat.reset_index()
            .assign(abs_revenue_diff=lambda df: df["revenue_diff"].abs())
            .sort_values("abs_revenue_diff", ascending=False)
            .head(top_n)
        )
        return {
            "top_n": top_n,
            "summary": {
                "total_extra_discharge_in_perfect": round(
                    float(flat["discharge_diff"].clip(lower=0).sum()), 4
                ),
                "total_extra_charge_in_perfect": round(
                    float(flat["charge_diff"].clip(lower=0).sum()), 4
                ),
                "intervals_where_perfect_discharged_more": int(
                    (flat["discharge_diff"] > 0).sum()
                ),
                "intervals_where_perfect_charged_more": int(
                    (flat["charge_diff"] > 0).sum()
                ),
                "intervals_with_material_soc_difference": int(
                    (flat["soc_diff"].abs() > 0.05).sum()
                ),
            },
            "largest_revenue_diff_intervals": json.loads(
                ranking.round(4).to_json(orient="records")
            ),
        }

    def analyze_state_of_charge(self) -> dict[str, Any]:
        soc = (
            self.analysis_frame.groupby("SCENARIO_NAME", dropna=False)["SOC"]
            .agg(["min", "max", "mean", "std"])
            .round(4)
        )
        lower_bound_hits = (
            self.analysis_frame.assign(low_soc=lambda df: df["SOC"] <= 0.1)
            .groupby("SCENARIO_NAME")["low_soc"]
            .sum()
            .to_dict()
        )
        upper_bound_hits = (
            self.analysis_frame.assign(high_soc=lambda df: df["SOC"] >= 0.9)
            .groupby("SCENARIO_NAME")["high_soc"]
            .sum()
            .to_dict()
        )
        return {
            "soc_stats": json.loads(soc.to_json(orient="index")),
            "intervals_at_or_below_10pct_soc": {
                key: int(value) for key, value in lower_bound_hits.items()
            },
            "intervals_at_or_above_90pct_soc": {
                key: int(value) for key, value in upper_bound_hits.items()
            },
        }

    def find_price_capture_gaps(self, top_n: int = 8) -> dict[str, Any]:
        merged = (
            self.analysis_frame.pivot_table(
                index="START_DATETIME",
                columns="SCENARIO_NAME",
                values=["PRICE_ENERGY", "REVENUE_ENERGY", "DISCHARGE_ENERGY", "SOC"],
                aggfunc="sum",
            )
            .sort_index()
            .fillna(0.0)
        )
        merged.columns = [f"{metric}_{scenario}" for metric, scenario in merged.columns]
        for column in [
            "PRICE_ENERGY_historical",
            "PRICE_ENERGY_perfect",
            "REVENUE_ENERGY_historical",
            "REVENUE_ENERGY_perfect",
            "DISCHARGE_ENERGY_historical",
            "DISCHARGE_ENERGY_perfect",
            "SOC_historical",
            "SOC_perfect",
        ]:
            if column not in merged.columns:
                merged[column] = 0.0

        merged["price"] = merged["PRICE_ENERGY_perfect"].where(
            merged["PRICE_ENERGY_perfect"] != 0, merged["PRICE_ENERGY_historical"]
        )
        merged["missed_high_price_discharge"] = (
            (merged["DISCHARGE_ENERGY_perfect"] > merged["DISCHARGE_ENERGY_historical"])
            & (merged["price"] >= merged["price"].quantile(0.9))
        )
        merged["revenue_diff"] = (
            merged["REVENUE_ENERGY_perfect"] - merged["REVENUE_ENERGY_historical"]
        )

        top = (
            merged.loc[merged["missed_high_price_discharge"]]
            .reset_index()
            .sort_values("revenue_diff", ascending=False)
            .head(top_n)
        )
        return {
            "high_price_threshold": round(float(merged["price"].quantile(0.9)), 4),
            "count_missed_high_price_discharge_intervals": int(
                merged["missed_high_price_discharge"].sum()
            ),
            "top_intervals": json.loads(top.round(4).to_json(orient="records")),
        }

    def summarize_schedule_adherence(self) -> dict[str, Any]:
        schedule_types = set(self.frame["SCHEDULE_TYPE"])
        if "expected" not in schedule_types or "cleared" not in schedule_types:
            return {
                "available": False,
                "message": "Expected and cleared rows are both required for schedule adherence analysis.",
            }

        pivot = (
            self.frame.pivot_table(
                index=["START_DATETIME", "SCENARIO_NAME"],
                columns="SCHEDULE_TYPE",
                values=["CHARGE_ENERGY", "DISCHARGE_ENERGY", "REVENUE_ENERGY", "SOC"],
                aggfunc="sum",
            )
            .sort_index()
            .fillna(0.0)
        )
        pivot.columns = [f"{metric}_{schedule}" for metric, schedule in pivot.columns]
        for column in [
            "CHARGE_ENERGY_expected",
            "CHARGE_ENERGY_cleared",
            "DISCHARGE_ENERGY_expected",
            "DISCHARGE_ENERGY_cleared",
            "REVENUE_ENERGY_expected",
            "REVENUE_ENERGY_cleared",
            "SOC_expected",
            "SOC_cleared",
        ]:
            if column not in pivot.columns:
                pivot[column] = 0.0

        pivot["charge_abs_diff"] = (
            pivot["CHARGE_ENERGY_cleared"] - pivot["CHARGE_ENERGY_expected"]
        ).abs()
        pivot["discharge_abs_diff"] = (
            pivot["DISCHARGE_ENERGY_cleared"] - pivot["DISCHARGE_ENERGY_expected"]
        ).abs()
        pivot["revenue_diff"] = (
            pivot["REVENUE_ENERGY_cleared"] - pivot["REVENUE_ENERGY_expected"]
        )
        pivot["soc_abs_diff"] = (pivot["SOC_cleared"] - pivot["SOC_expected"]).abs()

        by_scenario = (
            pivot.groupby(level="SCENARIO_NAME")[
                ["charge_abs_diff", "discharge_abs_diff", "revenue_diff", "soc_abs_diff"]
            ]
            .mean()
            .round(4)
        )
        top = (
            pivot.reset_index()
            .assign(
                total_dispatch_diff=lambda df: df["charge_abs_diff"]
                + df["discharge_abs_diff"]
            )
            .sort_values("total_dispatch_diff", ascending=False)
            .head(10)
        )
        return {
            "available": True,
            "average_abs_deviation_by_scenario": json.loads(
                by_scenario.to_json(orient="index")
            ),
            "largest_expected_vs_cleared_gaps": json.loads(
                top.round(4).to_json(orient="records")
            ),
        }
