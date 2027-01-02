import argparse
import json
import os
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

PYTHON = sys.executable
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROXY_SCRIPT = PROJECT_ROOT / "testbed" / "proxy_cli.py"
DEFAULT_OUTPUT_DIR = Path("captures/ablation_v3")
OUTPUT_FILENAME = "mqtt_ablation_v3.csv"

SCENARIOS = [
    {"name": "benign", "kind": "benign", "delay_min": 0, "delay_max": 0, "pad_min": 0, "pad_max": 0, "label": 0},
    {"name": "attack_base", "kind": "attack", "delay_min": 0, "delay_max": 0, "pad_min": 0, "pad_max": 0, "label": 1},
    {"name": "attack_pad_only", "kind": "attack", "delay_min": 0, "delay_max": 0, "pad_min": 96, "pad_max": 160, "label": 1},
    {"name": "attack_time_only_50ms", "kind": "attack", "delay_min": 0, "delay_max": 50, "pad_min": 0, "pad_max": 0, "label": 1},
    {"name": "attack_time_only_150ms", "kind": "attack", "delay_min": 0, "delay_max": 150, "pad_min": 0, "pad_max": 0, "label": 1, "ood_holdout": True},
    {"name": "attack_combined_50ms", "kind": "attack", "delay_min": 0, "delay_max": 50, "pad_min": 96, "pad_max": 160, "label": 1},
    {"name": "attack_combined_150ms", "kind": "attack", "delay_min": 0, "delay_max": 150, "pad_min": 96, "pad_max": 160, "label": 1, "ood_holdout": True},
]


def positive_int(value):
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def parse_args():
    parser = argparse.ArgumentParser(description="Collect MQTT padding-versus-timing ablation flows.")
    parser.add_argument("--flows-per-class", type=positive_int, default=20, help="Flows to collect per scenario (default: 20).")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Output folder (default: captures/ablation_v3).")
    parser.add_argument("--seed", type=int, default=42, help="Seed for reproducible flow parameters (default: 42).")
    return parser.parse_args()


def wait_for_port(host, port, timeout=5.0):
    start = time.time()
    while time.time() - start < timeout:
        try:
            with socket.create_connection((host, port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.1)
    return False

def send_benign(num_msgs, client_id, d_min, d_max, rng):
    import paho.mqtt.client as mqtt

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv5,
    )
    client.connect("127.0.0.1", 1884, 60)
    client.loop_start()
    for _ in range(num_msgs):
        t = round(rng.uniform(22.0, 29.5), 2)
        h = round(rng.uniform(45.0, 65.0), 1)
        client.publish("smarthome/livingroom/telemetry", payload=f'{{"t":{t},"h":{h}}}', qos=1)
        time.sleep(rng.uniform(d_min / 1000.0, d_max / 1000.0))
    time.sleep(0.5)
    client.loop_stop()
    client.disconnect()

def send_attack(num_msgs, client_id, pad_bytes, d_min, d_max, rng):
    import paho.mqtt.client as mqtt
    from paho.mqtt.packettypes import PacketTypes
    from paho.mqtt.properties import Properties

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv5,
    )
    client.connect("127.0.0.1", 1884, 60)
    client.loop_start()
    for i in range(num_msgs):
        properties = None
        if pad_bytes:
            properties = Properties(PacketTypes.PUBLISH)
            properties.UserProperty = [("pad", "X" * pad_bytes)]
        client.publish("smarthome/door/cmd", payload=f"UNLOCK_{i}", qos=1, properties=properties)
        if d_max > 0:
            time.sleep(rng.uniform(d_min / 1000.0, d_max / 1000.0))
    time.sleep(0.5)
    client.loop_stop()
    client.disconnect()

def extract_features(csv_path, scenario_name, label, flow_id, num_msgs, pad_bytes):
    import pandas as pd

    df = pd.read_csv(csv_path)
    if len(df) == 0:
        return None
    df = df.sort_values("timestamp").reset_index(drop=True)
    df["iat_ms"] = df["timestamp"].diff().fillna(0.0) * 1000.0
    c2s = df[df["direction"] == "c2s"]
    s2c = df[df["direction"] == "s2c"]

    def stats(s, p):
        return {
            f"{p}_min": float(s.min()) if len(s) else 0.0,
            f"{p}_max": float(s.max()) if len(s) else 0.0,
            f"{p}_mean": float(s.mean()) if len(s) else 0.0,
            f"{p}_std": float(s.std()) if len(s) > 1 else 0.0,
        }

    row = {
        "scenario": scenario_name,
        "flow_id": flow_id,
        "label": label,
        "num_msgs": num_msgs,
        "pad_bytes": pad_bytes,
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
    return row

def main():
    args = parse_args()
    rng = random.Random(args.seed)
    output_dir = args.output_dir.expanduser()
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    output_csv = output_dir / OUTPUT_FILENAME
    manifest_path = output_dir / "manifest.json"
    tmp_csv = output_dir / "_tmp_flow_packets.csv"
    rows = []
    collected_by_scenario = {scenario["name"]: 0 for scenario in SCENARIOS}

    for sc in SCENARIOS:
        print(f"\n=== Collecting {args.flows_per_class} flows for: {sc['name']} (client jitter {sc['delay_min']}-{sc['delay_max']}ms) ===")
        for i in range(1, args.flows_per_class + 1):
            if os.path.exists(tmp_csv):
                os.remove(tmp_csv)
            num_msgs = rng.randint(120, 220)
            pad_bytes = rng.randint(sc["pad_min"], sc["pad_max"])
            cid = f"{sc['name']}_{i:04d}_{rng.getrandbits(32):08x}"
            # Proxy runs with 0 delay so packets aren't coalesced in the socket buffer
            proc = subprocess.Popen(
                [PYTHON, str(PROXY_SCRIPT), "0", str(tmp_csv)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                if not wait_for_port("127.0.0.1", 1884, timeout=5.0):
                    print(f"  [{i:02d}/{args.flows_per_class}] SKIP: proxy did not open port 1884")
                    continue
                if sc["kind"] == "benign":
                    send_benign(num_msgs, cid, sc["delay_min"], sc["delay_max"], rng)
                else:
                    send_attack(num_msgs, cid, pad_bytes, sc["delay_min"], sc["delay_max"], rng)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=5)

            if os.path.exists(tmp_csv):
                feat = extract_features(tmp_csv, sc["name"], sc["label"], i, num_msgs, pad_bytes)
                if feat is not None:
                    rows.append(feat)
                    collected_by_scenario[sc["name"]] += 1
                    print(f"  [{i:02d}/{args.flows_per_class}] {num_msgs} msgs, {pad_bytes}B pad -> {feat['in_pkts']} pkts, dur={feat['flow_duration_ms']:.0f}ms, iat={feat['src_to_dst_iat_ms_mean']:.1f}ms")
                else:
                    print(f"  [{i:02d}/{args.flows_per_class}] EMPTY CSV")

    df_out = pd.DataFrame(rows)
    df_out.to_csv(output_csv, index=False)
    if os.path.exists(tmp_csv):
        os.remove(tmp_csv)

    manifest = {
        "seed": args.seed,
        "flows_per_class_requested": args.flows_per_class,
        "total_flows_collected": len(rows),
        "dataset_csv": output_csv.name,
        "metadata_columns": ["scenario", "flow_id", "num_msgs", "pad_bytes", "applied_delay_mean_ms"],
        "scenarios": [
            {
                "name": scenario["name"],
                "flows_requested": args.flows_per_class,
                "flows_collected": collected_by_scenario[scenario["name"]],
                "client_delay_ms_range": [scenario["delay_min"], scenario["delay_max"]],
                "padding_bytes_range": [scenario["pad_min"], scenario["pad_max"]],
                "ood_holdout": scenario.get("ood_holdout", False),
            }
            for scenario in SCENARIOS
        ],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"\nSaved {output_csv} with shape {df_out.shape}")
    print(f"Saved {manifest_path}")
    if len(df_out):
        cols = ["flow_duration_ms", "in_bytes", "in_pkts", "src_to_dst_iat_ms_mean"]
        print(df_out.groupby("scenario")[cols].mean().round(1).to_string())

if __name__ == "__main__":
    main()
