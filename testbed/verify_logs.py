import argparse
import re
from collections import defaultdict
from pathlib import Path


DEFAULT_LOG_PATH = Path(__file__).resolve().parent / "mosquitto" / "log" / "mosquitto.log"
SCENARIO_PREFIXES = (
    "attack_pad_only",
    "attack_time_only",
    "attack_combined",
    "attack_base",
    "attack_150ms",
    "attack_50ms",
    "benign",
)
CLIENT_EVENTS = re.compile(
    r"(?:as|Received PUBLISH from|Sending PUBACK to) (?P<client>[^ ]+)"
)
PUBLISH_EVENT = re.compile(r"Received PUBLISH from (?P<client>[^ ]+)")
PUBACK_EVENT = re.compile(r"Sending PUBACK to (?P<client>[^ ]+)")
ERROR_EVENT = re.compile(r"\b(?:error|protocol|parse|malformed|invalid)\b", re.IGNORECASE)


def scenario_for(client_id):
    for prefix in SCENARIO_PREFIXES:
        if client_id.startswith(f"{prefix}_"):
            return prefix
    return "other"


def main():
    parser = argparse.ArgumentParser(description="Summarize MQTT broker log delivery and errors.")
    parser.add_argument(
        "--log",
        type=Path,
        default=DEFAULT_LOG_PATH,
        help=f"Mosquitto log path (default: {DEFAULT_LOG_PATH})",
    )
    args = parser.parse_args()

    try:
        lines = args.log.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError as exc:
        parser.error(f"cannot read log file {args.log}: {exc}")

    clients_by_scenario = defaultdict(set)
    publishes_by_client = defaultdict(int)
    pubacks_by_client = defaultdict(int)
    client_scenarios = {}

    for line in lines:
        for match in CLIENT_EVENTS.finditer(line):
            client_id = match.group("client")
            client_scenarios[client_id] = scenario_for(client_id)
            clients_by_scenario[client_scenarios[client_id]].add(client_id)

        if match := PUBLISH_EVENT.search(line):
            publishes_by_client[match.group("client")] += 1
        if match := PUBACK_EVENT.search(line):
            pubacks_by_client[match.group("client")] += 1

    errors_by_scenario = defaultdict(int)
    for line in lines:
        if not ERROR_EVENT.search(line):
            continue
        matching_scenarios = {
            scenario
            for client_id, scenario in client_scenarios.items()
            if re.search(rf"(?<!\w){re.escape(client_id)}(?!\w)", line)
        }
        for scenario in matching_scenarios or {"unattributed"}:
            errors_by_scenario[scenario] += 1

    scenarios = set(clients_by_scenario) | set(errors_by_scenario)
    ordered_scenarios = [prefix for prefix in SCENARIO_PREFIXES if prefix in scenarios]
    ordered_scenarios.extend(sorted(scenarios - set(ordered_scenarios) - {"other", "unattributed"}))
    if "other" in scenarios:
        ordered_scenarios.append("other")
    if "unattributed" in scenarios:
        ordered_scenarios.append("unattributed")

    headers = ("Scenario", "Total clients", "Delivery rate (target 100%)", "Protocol/parse errors (target 0)")
    rows = []
    for scenario in ordered_scenarios:
        clients = clients_by_scenario.get(scenario, set())
        published = sum(publishes_by_client[client_id] for client_id in clients)
        acknowledged = sum(pubacks_by_client[client_id] for client_id in clients)
        delivery_rate = f"{acknowledged / published:.1%}" if published else "N/A"
        rows.append((scenario, str(len(clients)), delivery_rate, str(errors_by_scenario[scenario])))

    widths = [max(len(headers[index]), *(len(row[index]) for row in rows)) for index in range(len(headers))]
    print(" | ".join(header.ljust(widths[index]) for index, header in enumerate(headers)))
    print("-+-".join("-" * width for width in widths))
    for row in rows:
        print(" | ".join(value.ljust(widths[index]) for index, value in enumerate(row)))


if __name__ == "__main__":
    main()
