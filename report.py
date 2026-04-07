from __future__ import annotations

from analysis import AnalysisTools, DatasetContext


DEFAULT_QUESTION = (
    "Analyze this battery dataset and provide a trader-focused performance gap "
    "assessment with one primary driver, one secondary factor, and two recommendations."
)


def build_offline_report(context: DatasetContext, question: str = DEFAULT_QUESTION) -> str:
    _ = question
    toolbox = AnalysisTools(context)
    revenue = toolbox.compute_revenue_summary()
    dispatch = toolbox.compare_dispatch()
    soc = toolbox.analyze_state_of_charge()
    price_capture = toolbox.find_price_capture_gaps()
    adherence = toolbox.summarize_schedule_adherence()

    historical_adherence = adherence.get("average_abs_deviation_by_scenario", {}).get(
        "historical", {}
    )
    perfect_adherence = adherence.get("average_abs_deviation_by_scenario", {}).get(
        "perfect", {}
    )
    adherence_text = (
        "schedule adherence was not available"
        if not adherence.get("available")
        else (
            "historical expected-versus-cleared average absolute deviations were "
            f"{historical_adherence.get('charge_abs_diff', 0):.4f} charge and "
            f"{historical_adherence.get('discharge_abs_diff', 0):.4f} discharge, versus "
            f"{perfect_adherence.get('charge_abs_diff', 0):.4f} and "
            f"{perfect_adherence.get('discharge_abs_diff', 0):.4f} for perfect"
        )
    )

    primary_driver = (
        "The main gap came from missed discharge during the most valuable price windows. "
        f"Perfect foresight earned ${revenue['revenue_gap']:.2f} more overall, and it discharged more in "
        f"{dispatch['summary']['intervals_where_perfect_discharged_more']} intervals. "
        f"There were {price_capture['count_missed_high_price_discharge_intervals']} high-price intervals where "
        "perfect delivered more energy than historical."
    )

    secondary_factor = (
        "Execution and positioning frictions both appear to matter after the main price-capture issue. "
        f"There were {dispatch['summary']['intervals_with_material_soc_difference']} intervals with material "
        "SOC divergence, and expected-versus-cleared deviations indicate the historical schedule did not always "
        f"land where it was planned; specifically, {adherence_text}."
    )

    return f"""
## Executive Summary
Historical battery operation underperformed the perfect foresight benchmark by ${revenue['revenue_gap']:.2f}. The largest missed value appears to come from not preserving enough discharge capability for the highest-price intervals, with state-of-charge positioning acting as a secondary contributor.

## Performance Gap
- Total historical revenue: ${revenue['historical_revenue']:.2f}
- Total perfect scenario revenue: ${revenue['perfect_revenue']:.2f}
- Total gap: ${revenue['revenue_gap']:.2f}
- Basis: Revenue metrics use `{revenue['analysis_schedule_type']}` rows when available.

## Primary Driver
- Explanation: The battery did not discharge as aggressively as the perfect case during the strongest price intervals.
- Evidence: {primary_driver}
- Supporting factors: The perfect case delivered {dispatch['summary']['total_extra_discharge_in_perfect']:.4f} more discharge energy and captured more value in the highest-price periods.

## Secondary Factor
- Explanation: Historical SOC positioning reduced flexibility when prices spiked.
- Evidence: {secondary_factor}
- Supporting factors: Low/high SOC boundary hits were {soc['intervals_at_or_below_10pct_soc']} and {soc['intervals_at_or_above_90pct_soc']}.

## Recommendations
1. Action: Add a stronger price-spike reservation rule that keeps minimum discharge headroom for the top expected price windows.
Reasoning: The largest revenue losses happened when the perfect case discharged more during expensive intervals.
Expected benefit: Better price capture and lower missed-opportunity cost in the highest-value intervals.
Tradeoff: A tighter reserve can reduce participation in moderate-price opportunities earlier in the day.

2. Action: Add SOC guardrails that adapt to intraday price shape instead of holding a static energy target.
Reasoning: Material SOC differences suggest the historical strategy often entered key intervals undercharged or overcommitted.
Expected benefit: More flexibility to respond when late price spikes appear.
Tradeoff: More dynamic SOC targets can increase schedule complexity and forecast sensitivity.
""".strip()
