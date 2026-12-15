"""Live report computations, split by surface.

- filters:  shared SQL fragment builders (dedup CTE, ctx filters)
- rankings: the seven report-tab compute_* functions
- overview: the 概況 magazine payload + its helpers
- route_table: the Routes screen's one sortable table

Public API is re-exported here so ``from pipeline.reports import compute_X``
(used by api/routers and pipeline/query) keeps working unchanged.
"""

from pipeline.reports.council import (
    DEFAULT_DELAY_CERTIFICATE_THRESHOLD_SEC,
    compute_council_summary,
    compute_delay_certificate,
    delay_certificate_observed,
)
from pipeline.reports.definition import (
    DefinitionMeta,
    format_definition_csv_line,
    format_definition_footnotes,
    resolve_definition_meta,
    stamp_build,
)
from pipeline.reports.dwell_run import compute_dwell_run_decomposition
from pipeline.reports.headway_quality import compute_headway_quality, compute_headway_quality_report
from pipeline.reports.overview import compute_overview_summary
from pipeline.reports.performance_standard import compute_performance_standards, read_standards, simulation_disclaimer
from pipeline.reports.rankings import (
    MIN_GROUP_SAMPLES,
    ON_TIME_PRESETS,
    RANKING_MIN_SAMPLES,
    compare_rows,
    compare_sides,
    compute_compare_ranking,
    compute_hourly_heatmap,
    compute_on_time,
    compute_ranking,
    compute_trend_series,
    compute_worst_5min,
    summarize_compare,
)
from pipeline.reports.route_table import (
    DEFAULT_ROUTE_TABLE_SORT,
    ROUTE_TABLE_SORTS,
    compute_route_table,
    sort_route_table,
)
from pipeline.reports.weather import compute_rain_delay, observation_disclaimer

__all__ = [
    "DEFAULT_DELAY_CERTIFICATE_THRESHOLD_SEC",
    "DEFAULT_ROUTE_TABLE_SORT",
    "MIN_GROUP_SAMPLES",
    "ON_TIME_PRESETS",
    "RANKING_MIN_SAMPLES",
    "ROUTE_TABLE_SORTS",
    "DefinitionMeta",
    "compare_rows",
    "compare_sides",
    "compute_compare_ranking",
    "compute_council_summary",
    "compute_delay_certificate",
    "compute_dwell_run_decomposition",
    "compute_headway_quality",
    "compute_headway_quality_report",
    "compute_hourly_heatmap",
    "compute_on_time",
    "compute_overview_summary",
    "compute_performance_standards",
    "compute_rain_delay",
    "compute_ranking",
    "compute_route_table",
    "compute_trend_series",
    "compute_worst_5min",
    "delay_certificate_observed",
    "format_definition_csv_line",
    "format_definition_footnotes",
    "observation_disclaimer",
    "read_standards",
    "resolve_definition_meta",
    "simulation_disclaimer",
    "sort_route_table",
    "stamp_build",
    "summarize_compare",
]
