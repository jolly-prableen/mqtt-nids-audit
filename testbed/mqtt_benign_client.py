import random, sys, time
import paho.mqtt.client as mqtt

def run_benign(num_msgs=200, port=1884, client_id="sensor_01"):
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv5,
    )
    client.connect("127.0.0.1", port, 60)
    client.loop_start()

    for i in range(num_msgs):
        temp = round(random.uniform(22.0, 29.5), 2)
        hum = round(random.uniform(45.0, 65.0), 1)
        client.publish("smarthome/livingroom/telemetry", payload=f'{{"t":{temp},"h":{hum}}}', qos=1)
        time.sleep(random.uniform(0.01, 0.05))

    time.sleep(1)
    client.loop_stop()
    client.disconnect()
    print(f"Sent {num_msgs} benign sensor messages.")

if __name__ == "__main__":
    run_benign()
