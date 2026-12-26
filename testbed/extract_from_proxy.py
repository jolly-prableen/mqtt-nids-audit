import sys, pandas as pd, numpy as np

in_csv = sys.argv[1] if len(sys.argv) > 1 else r"captures\attack_50ms_packets.csv"
label = int(sys.argv[2]) if len(sys.argv) > 2 else 1
out_csv = in_csv.replace("_packets.csv", "_features.csv")

df = pd.read_csv(in_csv).sort_values("timestamp").reset_index(drop=True)
df["iat_ms"] = df["timestamp"].diff().fillna(0.0) * 1000.0

c2s = df[df["direction"] == "c2s"]
s2c = df[df["direction"] == "s2c"]

def stats(series, prefix):
    return {
        f"{prefix}_min": float(series.min()) if len(series) else 0.0,
        f"{prefix}_max": float(series.max()) if len(series) else 0.0,
        f"{prefix}_mean": float(series.mean()) if len(series) else 0.0,
        f"{prefix}_std": float(series.std()) if len(series) > 1 else 0.0,
    }

row = {
    "source_file": in_csv,
    "label": label,
    "flow_duration_ms": float((df["timestamp"].max() - df["timestamp"].min()) * 1000.0),
    "in_bytes": int(c2s["length_bytes"].sum()),
    "out_bytes": int(s2c["length_bytes"].sum()),
    "in_pkts": int(len(c2s)),
    "out_pkts": int(len(s2c)),
    "applied_delay_mean_ms": float(c2s["delay_ms_applied"].mean()) if len(c2s) else 0.0,
}
row.update(stats(c2s["iat_ms"], "src_to_dst_iat_ms"))
row.update(stats(s2c["iat_ms"], "dst_to_src_iat_ms"))
row.update(stats(df["length_bytes"], "pkt_len"))

pd.DataFrame([row]).to_csv(out_csv, index=False)
print(f"Saved {out_csv}:")
print(pd.DataFrame([row]).T)
