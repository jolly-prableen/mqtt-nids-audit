LOG_PATH = r"testbed\mosquitto\log\mosquitto.log"
EXPECTED_CLIENT = "attacker_01"

with open(LOG_PATH, "r", encoding="utf-8", errors="ignore") as f:
    lines = f.readlines()

published = [l for l in lines if f"Received PUBLISH from {EXPECTED_CLIENT}" in l]
errors = [l for l in lines if "error" in l.lower() or "protocol error" in l.lower()]

print(f"Verified PUBLISH messages from {EXPECTED_CLIENT}: {len(published)}")
print(f"Protocol/parse errors detected: {len(errors)}")
if errors:
    print("Sample error:", errors[0].strip())
