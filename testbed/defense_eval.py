import numpy as np
import pandas as pd

df = pd.read_csv(r"captures\mqtt_dataset_v2.csv")

drop_cols = ["scenario", "flow_id", "label", "num_msgs", "applied_delay_mean_ms"]
feature_cols = [c for c in df.columns if c not in drop_cols]

# Add rate/ratio features that keep MQTT v5 UserProperty padding visible under jitter
work = df.copy()
dur_s = np.maximum(work["flow_duration_ms"].to_numpy(dtype=float) / 1000.0, 1e-3)
work["c2s_bytes_per_s"] = work["in_bytes"].to_numpy(dtype=float) / dur_s
work["pkt_rate_per_s"] = work["in_pkts"].to_numpy(dtype=float) / dur_s
aug_cols = feature_cols + ["c2s_bytes_per_s", "pkt_rate_per_s"]

def fit_benign_ood(train_df, cols, reg=1e-2):
    X = train_df[cols].to_numpy(dtype=float)
    mu = X.mean(axis=0)
    sd = X.std(axis=0)
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    cov = np.cov(Z, rowvar=False) + reg * np.eye(Z.shape[1])
    inv_cov = np.linalg.pinv(cov)
    d_train = np.sqrt(np.einsum("ij,jk,ik->i", Z, inv_cov, Z))
    thresh = max(float(np.percentile(d_train, 95)), 1.0)
    return mu, sd, inv_cov, thresh

def score_ood(sub_df, cols, mu, sd, inv_cov):
    X = sub_df[cols].to_numpy(dtype=float)
    Z = (X - mu) / sd
    return np.sqrt(np.einsum("ij,jk,ik->i", Z, inv_cov, Z))

benign_train = work[work["scenario"] == "benign"]
scenarios = ["benign", "attack_base", "attack_50ms", "attack_150ms"]

for label, cols in [
    ("Base 17 Features (Benign-Only Mahalanobis)", feature_cols),
    ("Augmented 19 Features (+ byte/pkt rates)", aug_cols),
]:
    mu, sd, inv_cov, thresh = fit_benign_ood(benign_train, cols)
    print(f"\n=== {label} | threshold={thresh:.2f} ===")
    for sc in scenarios:
        sub = work[work["scenario"] == sc]
        dists = score_ood(sub, cols, mu, sd, inv_cov)
        preds = (dists > thresh).astype(int)
        expected = np.zeros(len(sub), dtype=int) if sc == "benign" else np.ones(len(sub), dtype=int)
        rate = (preds == expected).mean() * 100.0
        metric_name = "Spec" if sc == "benign" else "Det "
        print(f"  {sc:13s} | {metric_name}: {rate:5.1f}% | mean_dist={dists.mean():6.2f} (n={len(sub)})")
