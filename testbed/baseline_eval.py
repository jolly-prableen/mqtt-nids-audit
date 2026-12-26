import numpy as np
import pandas as pd

df = pd.read_csv(r"captures\mqtt_dataset_v2.csv")

drop_cols = ["scenario", "flow_id", "label", "num_msgs", "applied_delay_mean_ms"]
all_features = [c for c in df.columns if c not in drop_cols]
timing_features = [c for c in all_features if "iat" in c or "duration" in c]

def evaluate(feature_cols, name):
    # Train on benign + attack_base only
    train_df = df[df["scenario"].isin(["benign", "attack_base"])]
    X_train = train_df[feature_cols].to_numpy(dtype=float)
    y_train = train_df["label"].to_numpy()

    # Standardize using training stats only
    mean = X_train.mean(axis=0)
    std = X_train.std(axis=0)
    std[std == 0] = 1.0
    X_train_s = (X_train - mean) / std

    # Class centroids (0 = benign, 1 = attack_base)
    c0 = X_train_s[y_train == 0].mean(axis=0)
    c1 = X_train_s[y_train == 1].mean(axis=0)

    print(f"\n=== {name} ({len(feature_cols)} features) ===")
    for sc in ["benign", "attack_base", "attack_50ms", "attack_150ms"]:
        sub = df[df["scenario"] == sc]
        X_s = (sub[feature_cols].to_numpy(dtype=float) - mean) / std
        d0 = np.linalg.norm(X_s - c0, axis=1)
        d1 = np.linalg.norm(X_s - c1, axis=1)
        preds = (d1 < d0).astype(int)
        acc = (preds == sub["label"].to_numpy()).mean()
        print(f"  {sc:13s} | Accuracy: {acc*100:5.1f}%  (n={len(sub)})")

evaluate(timing_features, "Timing-Only Model (IAT + Duration)")
evaluate(all_features, "Full-Feature Model (Timing + Bytes/Len)")
