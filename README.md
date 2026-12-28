# MQTT NIDS Audit Testbed

Reproducible MQTT v5 evasion and defense audit on flow-level features (`captures/mqtt_dataset_v2.csv`).

## Dataset & Integrity
- **Flows:** 80 (20 each: `benign`, `attack_base`, `attack_50ms`, `attack_150ms`), 22 columns
- **Checks:** 0 nulls, 0 duplicates, 0 negative numeric values
- **Key fix:** Client-side pacing with proxy delay `0` to prevent TCP coalescing

## Results
| Scenario | Centroid (Full) | LogReg (Timing) | LogReg (Full) | OOD Mahalanobis (`alpha=0.8`) |
|---|---:|---:|---:|---:|
| `benign` (Spec) | 100.0% | 100.0% | 100.0% | 90.0% (LOO) / 95.0% (in-sample) |
| `attack_base` (Det) | 100.0% | 100.0% | 100.0% | 100.0% |
| `attack_50ms` (Det) | 100.0% | 30.0% | 95.0% | 100.0% |
| `attack_150ms` (Det) | 0.0% | 0.0% | 0.0% | 100.0% |

## Commands
python testbed\baseline_eval.py
python testbed\logreg_eval.py
python testbed\defense_eval.py
