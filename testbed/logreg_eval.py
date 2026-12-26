import numpy as np
import pandas as pd

df = pd.read_csv(r"captures\mqtt_dataset_v2.csv")

drop_cols = ["scenario", "flow_id", "label", "num_msgs", "applied_delay_mean_ms"]
all_features = [c for c in df.columns if c not in drop_cols]
timing_features = [c for c in all_features if "iat" in c or "duration" in c]

def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -500, 500)))

def eval_logreg(feature_cols, name, lr=0.1, steps=2000):
    train_df = df[df["scenario"].isin(["benign", "attack_base"])]
    X_train = train_df[feature_cols].to_numpy(dtype=float)
    y_train = train_df["label"].to_numpy(dtype=float)

    mean, std = X_train.mean(axis=0), X_train.std(axis=0)
    std[std == 0] = 1.0
    X_tr = (X_train - mean) / std

    w = np.zeros(X_tr.shape[1])
    b = 0.0
    for _ in range(steps):
        p = sigmoid(X_tr @ w + b)
        err = p - y_train
        w -= lr * (X_tr.T @ err) / len(y_train)
        b -= lr * err.mean()

    print(f"\n=== Logistic Regression: {name} ({len(feature_cols)} features) ===")
    for sc in ["benign", "attack_base", "attack_50ms", "attack_150ms"]:
        sub = df[df["scenario"] == sc]
        X_s = (sub[feature_cols].to_numpy(dtype=float) - mean) / std
        preds = (sigmoid(X_s @ w + b) >= 0.5).astype(int)
        acc = (preds == sub["label"].to_numpy()).mean()
        print(f"  {sc:13s} | Accuracy: {acc*100:5.1f}%  (n={len(sub)})")

eval_logreg(timing_features, "Timing-Only (IAT + Duration)")
eval_logreg(all_features, "Full-Feature (Timing + Bytes/Len)")
