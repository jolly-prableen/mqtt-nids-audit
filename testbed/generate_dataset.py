import os, random, socket, subprocess, sys, time
import pandas as pd
import paho.mqtt.client as mqtt
from paho.mqtt.properties import Properties
from paho.mqtt.packettypes import PacketTypes

PYTHON = sys.executable
PROXY_SCRIPT = r"testbed\proxy_cli.py"
OUT_DATASET = r"captures\mqtt_dataset_v2.csv"
FLOWS_PER_CLASS = 20

SCENARIOS = [
    {"name": "benign",       "kind": "benign", "delay_min": 10, "delay_max": 50,  "label": 0},
    {"name": "attack_base",  "kind": "attack", "delay_min": 0,  "delay_max": 0,   "label": 1},
    {"name": "attack_50ms",  "kind": "attack", "delay_min": 0,  "delay_max": 50,  "label": 1},
    {"name": "attack_150ms", "kind": "attack", "delay_min": 0,  "delay_max": 150, "label": 1},
]

def wait_for_port(host, port, timeout=5.0):
    start = time.time()
    while time.time() - start < timeout:
        try:
            with socket.create_connection((host, port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.1)
    return False

def send_benign(num_msgs, client_id, d_min, d_max):
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv5,
    )
    client.connect("127.0.0.1", 1884, 60)
    client.loop_start()
    for _ in range(num_msgs):
        t = round(random.uniform(22.0, 29.5), 2)
        h = round(random.uniform(45.0, 65.0), 1)
        client.publish("smarthome/livingroom/telemetry", payload=f'{{"t":{t},"h":{h}}}', qos=1)
        time.sleep(random.uniform(d_min / 1000.0, d_max / 1000.0))
    time.sleep(0.5)
    client.loop_stop()
    client.disconnect()

def send_attack(num_msgs, client_id, pad_bytes, d_min, d_max):
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv5,
    )
    client.connect("127.0.0.1", 1884, 60)
    client.loop_start()
    for i in range(num_msgs):
        props = Properties(PacketTypes.PUBLISH)
        props.UserProperty = [("pad", "X" * pad_bytes)]
        client.publish("smarthome/door/cmd", payload=f"UNLOCK_{i}", qos=1, properties=props)
        if d_max > 0:
            time.sleep(random.uniform(d_min / 1000.0, d_max / 1000.0))
    time.sleep(0.5)
    client.loop_stop()
    client.disconnect()

def extract_features(csv_path, scenario_name, label, flow_id, num_msgs):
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
    os.makedirs("captures", exist_ok=True)
    tmp_csv = r"captures\_tmp_flow_packets.csv"
    rows = []

    for sc in SCENARIOS:
        print(f"\n=== Collecting {FLOWS_PER_CLASS} flows for: {sc['name']} (client jitter {sc['delay_min']}-{sc['delay_max']}ms) ===")
        for i in range(1, FLOWS_PER_CLASS + 1):
            if os.path.exists(tmp_csv):
                os.remove(tmp_csv)
            num_msgs = random.randint(120, 220)
            # Proxy runs with 0 delay so packets aren't coalesced in the socket buffer
            proc = subprocess.Popen(
                [PYTHON, PROXY_SCRIPT, "0", tmp_csv],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                if not wait_for_port("127.0.0.1", 1884, timeout=5.0):
                    print(f"  [{i:02d}/{FLOWS_PER_CLASS}] SKIP: proxy did not open port 1884")
                    continue
                cid = f"{sc['name']}_{i:02d}"
                if sc["kind"] == "benign":
                    send_benign(num_msgs, cid, sc["delay_min"], sc["delay_max"])
                else:
                    pad_bytes = random.choice([96, 128, 160])
                    send_attack(num_msgs, cid, pad_bytes, sc["delay_min"], sc["delay_max"])
            finally:
                proc.terminate()
                proc.wait(timeout=5)

            if os.path.exists(tmp_csv):
                feat = extract_features(tmp_csv, sc["name"], sc["label"], i, num_msgs)
                if feat is not None:
                    rows.append(feat)
                    print(f"  [{i:02d}/{FLOWS_PER_CLASS}] {num_msgs} msgs -> {feat['in_pkts']} pkts, dur={feat['flow_duration_ms']:.0f}ms, iat={feat['src_to_dst_iat_ms_mean']:.1f}ms")
                else:
                    print(f"  [{i:02d}/{FLOWS_PER_CLASS}] EMPTY CSV")

    df_out = pd.DataFrame(rows)
    df_out.to_csv(OUT_DATASET, index=False)
    if os.path.exists(tmp_csv):
        os.remove(tmp_csv)

    print(f"\nSaved {OUT_DATASET} with shape {df_out.shape}")
    if len(df_out):
        cols = ["flow_duration_ms", "in_bytes", "in_pkts", "src_to_dst_iat_ms_mean"]
        print(df_out.groupby("scenario")[cols].mean().round(1).to_string())

if __name__ == "__main__":
    main()
