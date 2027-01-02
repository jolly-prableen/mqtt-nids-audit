import logging

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

AUDIT_METADATA_COLS = [
    "scenario",
    "flow_id",
    "num_msgs",
    "pad_bytes",
    "applied_delay_mean_ms",
]
AUDIT_DROP_COLS = ["scenario", "flow_id", "label", "num_msgs", "pad_bytes", "applied_delay_mean_ms"]

NF_TO_N_IOT_V3_FEATURE_COUNT = 53
NF_TO_N_IOT_V3_SCHEMA_TODO = (
    "TODO(Person B: confirm exact NF-ToN-IoT-v3 target names and units for the full 53-feature schema.)"
)

# Confirmed shared-core targets; src2dst is the NFStream initiator-to-responder direction.
NFSTREAM_TO_NF_TON_IOT_V3 = {
    "flow_duration_ms": {
        "source_column": "bidirectional_duration_ms",
        "source_unit": "ms",
        "target_unit": "ms",
    },
    "in_bytes": {"source_column": "src2dst_bytes", "source_unit": "bytes", "target_unit": "bytes"},
    "out_bytes": {"source_column": "dst2src_bytes", "source_unit": "bytes", "target_unit": "bytes"},
    "in_pkts": {"source_column": "src2dst_packets", "source_unit": "packets", "target_unit": "packets"},
    "out_pkts": {"source_column": "dst2src_packets", "source_unit": "packets", "target_unit": "packets"},
}

TIME_UNIT_SECONDS = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9}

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


def convert_time_units(values, source_unit: str, target_unit: str = "ms"):
    """Convert numeric time values among seconds, milliseconds, microseconds, and nanoseconds."""
    if source_unit not in TIME_UNIT_SECONDS or target_unit not in TIME_UNIT_SECONDS:
        supported = ", ".join(TIME_UNIT_SECONDS)
        raise ValueError(f"Unsupported time unit; expected one of: {supported}")
    return values * (TIME_UNIT_SECONDS[source_unit] / TIME_UNIT_SECONDS[target_unit])


def project_shared_core(df: pd.DataFrame) -> pd.DataFrame:
    """Project NFStream or canonical rows to shared directional flow features.

    Missing inputs are reported and omitted; this function never substitutes zero values.
    """
    working = df.copy()
    consumed_sources = set()
    for target_column, mapping in NFSTREAM_TO_NF_TON_IOT_V3.items():
        source_column = mapping["source_column"]
        if target_column not in working.columns and source_column in working.columns:
            values = working[source_column]
            if mapping["source_unit"] in TIME_UNIT_SECONDS:
                values = convert_time_units(values, mapping["source_unit"], mapping["target_unit"])
            working[target_column] = values
            consumed_sources.add(source_column)

    if "flow_duration_ms" not in working.columns and "flow_duration_s" in working.columns:
        working["flow_duration_ms"] = convert_time_units(working["flow_duration_s"], "s", "ms")
        consumed_sources.add("flow_duration_s")

    required = ("flow_duration_ms", "in_bytes", "out_bytes", "in_pkts", "out_pkts")
    missing = [column for column in required if column not in working.columns]
    if missing:
        logger.warning("Shared-core projection is missing required columns: %s", ", ".join(missing))

    core_columns = [column for column in required if column in working.columns]
    projected = working[core_columns].copy()
    if "flow_duration_ms" in projected.columns:
        duration_s = convert_time_units(projected["flow_duration_ms"].astype(float), "ms", "s").clip(lower=1e-3)
        rate_sources = {
            "in_bytes_per_s": "in_bytes",
            "out_bytes_per_s": "out_bytes",
            "in_pkts_per_s": "in_pkts",
            "out_pkts_per_s": "out_pkts",
        }
        for rate_column, source_column in rate_sources.items():
            if source_column in projected.columns:
                projected[rate_column] = projected[source_column].astype(float) / duration_s
        if "in_bytes" in projected.columns:
            projected["c2s_bytes_per_s"] = projected["in_bytes_per_s"]
        if "in_pkts" in projected.columns and "out_pkts" in projected.columns:
            projected["pkt_rate_per_s"] = projected["in_pkts_per_s"] + projected["out_pkts_per_s"]

    audit_columns = [column for column in df.columns if column in AUDIT_METADATA_COLS]
    if audit_columns:
        logger.warning(
            "Non-training audit metadata excluded from shared-core projection: %s",
            ", ".join(audit_columns),
        )

    dropped = [
        column
        for column in df.columns
        if column not in projected.columns
        and column not in AUDIT_METADATA_COLS
        and column != "label"
        and column not in consumed_sources
    ]
    if dropped:
        logger.warning("Columns dropped from shared-core projection: %s", ", ".join(dropped))
    return projected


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
