"""Cell KPI rules supplied from the existing Grafana dashboard."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class KPI:
    key: str
    label: str
    unit: str
    target: str
    limit: float
    operator: str
    maximum: float | None = 100

    def status(self, value):
        if value is None:
            return "No data"
        if (
            not math.isfinite(value)
            or value < 0
            or (self.maximum is not None and value > self.maximum)
        ):
            return "Invalid"
        if self.operator == ">":
            poor = value > self.limit
        elif self.operator == ">=":
            poor = value >= self.limit
        else:
            poor = value < self.limit
        return "Poor" if poor else "Normal"


KPIS = (
    KPI("prb", "DL PRB Utilization Rate", "%", "≤ 80%", 80, ">"),
    KPI("dl", "LTE DL User Avg Throughput", "Mbps", "≥ 3 Mbps", 3, "<", None),
    KPI("ul", "LTE UL User Avg Throughput", "Mbps", "≥ 2 Mbps", 2, "<", None),
    KPI("cssr", "LTE Call Setup Success Rate", "%", "≥ 98%", 98, "<"),
    KPI("drop", "E-RAB Call Drop Rate", "%", "< 2%", 2, ">="),
    KPI("rrc", "LTE RRC Setup Success Rate", "%", "≥ 98%", 98, "<"),
    KPI("erab", "LTE E-RAB Setup Success Rate", "%", "≥ 98%", 98, "<"),
    KPI("availability", "Cell Availability", "%", "≥ 98%", 98, "<"),
)
KPI_BY_KEY = {k.key: k for k in KPIS}
VENDORS = ("Huawei", "Nokia", "ZTE")


TIME_RANGES = (
    ("5m", 5, "Last 5 minutes"),
    ("15m", 15, "Last 15 minutes"),
    ("30m", 30, "Last 30 minutes"),
    ("1h", 60, "Last 1 hour"),
    ("3h", 180, "Last 3 hours"),
    ("6h", 360, "Last 6 hours"),
    ("12h", 720, "Last 12 hours"),
    ("24h", 1440, "Last 24 hours"),
    ("2d", 2880, "Last 2 days"),
)
TIME_RANGE_MINUTES = {key: minutes for key, minutes, _ in TIME_RANGES}

# Transport/retention limits, shared by the API and filter controls.
FILTER_SELECTION_LIMIT = 200
FILTER_OPTION_PAGE_SIZE = 100
CELL_HISTORY_DAYS = 9
