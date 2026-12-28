import numpy as np
import pandas as pd

AUDIT_DROP_COLS = ["scenario", "flow_id", "label", "num_msgs", "applied_delay_mean_ms"]

CANONICAL_RATE_COLS = [
    "flow_duration_ms",
    "in_bytes",
    "in_pkts",
    "c2s_bytes_per_s",
    "pkt_rate_per_s",
]


def add_rate_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    dur_s = np.maximum(out["flow_duration_ms"].to_numpy(dtype=float) / 1000.0, 1e-3)
    out["c2s_bytes_per_s"] = out["in_bytes"].to_numpy(dtype=float) / dur_s
    out["pkt_rate_per_s"] = out["in_pkts"].to_numpy(dtype=float) / dur_s
    return out


def map_external_nf(df: pd.DataFrame, column_map: dict[str, str]) -> pd.DataFrame:
    """Rename external NetFlow columns to v2 equivalents before computing rates.

    Example column_map:
        {"FlowDurationMs": "flow_duration_ms", "FwdBytes": "in_bytes", "FwdPackets": "in_pkts"}
    """
    renamed = df.rename(columns=column_map)
    missing = [c for c in ("flow_duration_ms", "in_bytes", "in_pkts") if c not in renamed.columns]
    if missing:
        raise ValueError(f"Missing required mapped columns: {missing}")
    return add_rate_features(renamed)
