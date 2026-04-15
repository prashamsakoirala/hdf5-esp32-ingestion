"""Synthetic ESP32 publisher for pipeline testing.

Generates binary payloads that match the real ESP32 wire format:
  100 × [uint32 timestamp_ms | int32 ch0 | int32 ch1]  (little-endian, 1200 bytes)

Ch0/ch1 are overlaid sine waves with Gaussian noise to simulate geophone signals.
Publishes to sensors/esp32_01/raw every 200 ms (simulating ~500 SPS).
Runs until Ctrl-C.

Usage (from repo root):
    python3 tools/fake_esp32.py
"""

import logging
import math
import random
import signal
import struct
import sys
import time

import paho.mqtt.client as mqtt

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BROKER_HOST = "vcm-53151.vm.duke.edu"
BROKER_PORT = 8883
CA_CERT = "mosquitto/certs/ca.crt"
CLIENT_CERT = "mosquitto/certs/esp32-client.crt"
CLIENT_KEY = "mosquitto/certs/esp32-client.key"

TOPIC = "sensors/esp32_01/raw"
SAMPLES_PER_MSG = 100
PUBLISH_INTERVAL_S = 0.2  # 200 ms → 500 SPS
SAMPLE_FREQ_HZ = 500

# Sine wave parameters (realistic geophone-like signal)
CH0_FREQ_HZ = 2.5
CH1_FREQ_HZ = 4.0
AMPLITUDE = 80_000        # ADC counts, ~half of int32 range at this scale
NOISE_STD = 3_000

# ---------------------------------------------------------------------------
# Signal generation
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("fake_esp32")

_start_time_ms: int = int(time.time() * 1000)
_sample_counter: int = 0


def _build_payload() -> bytes:
    """Return one 1200-byte binary payload for 100 synthetic samples."""
    global _sample_counter

    buf = bytearray()
    now_ms = int(time.time() * 1000)
    interval_ms = int(1000 / SAMPLE_FREQ_HZ)  # 2 ms per sample

    for i in range(SAMPLES_PER_MSG):
        t = _sample_counter / SAMPLE_FREQ_HZ
        ch0 = int(AMPLITUDE * math.sin(2 * math.pi * CH0_FREQ_HZ * t)
                  + random.gauss(0, NOISE_STD))
        ch1 = int(AMPLITUDE * math.sin(2 * math.pi * CH1_FREQ_HZ * t + math.pi / 4)
                  + random.gauss(0, NOISE_STD))
        # Mask to uint32 to match ESP32 millis() which wraps at 2^32 (~49 days)
        ts_ms = (now_ms + i * interval_ms) & 0xFFFFFFFF
        buf += struct.pack("<Iii", ts_ms, ch0, ch1)
        _sample_counter += 1

    return bytes(buf)


# ---------------------------------------------------------------------------
# MQTT callbacks
# ---------------------------------------------------------------------------

def _on_connect(
    client: mqtt.Client,
    userdata: object,
    connect_flags: mqtt.ConnectFlags,
    reason_code: mqtt.ReasonCode,
    properties: object,
) -> None:
    if reason_code == 0:
        logger.info("Connected to broker %s:%d", BROKER_HOST, BROKER_PORT)
    else:
        logger.error("Connection failed: %s", reason_code)
        sys.exit(1)


def _on_publish(
    client: mqtt.Client,
    userdata: object,
    mid: int,
    reason_code: mqtt.ReasonCode,
    properties: object,
) -> None:
    logger.debug("Message %d acknowledged by broker", mid)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="fake-esp32",
        protocol=mqtt.MQTTv311,
    )
    client.tls_set(ca_certs=CA_CERT, certfile=CLIENT_CERT, keyfile=CLIENT_KEY)
    client.on_connect = _on_connect
    client.on_publish = _on_publish

    client.connect(BROKER_HOST, BROKER_PORT)
    client.loop_start()

    def _shutdown(sig: int, frame: object) -> None:
        logger.info("Shutting down fake publisher")
        client.loop_stop()
        client.disconnect()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    logger.info("Publishing to %s every %.0f ms", TOPIC, PUBLISH_INTERVAL_S * 1000)

    while True:
        payload = _build_payload()
        result = client.publish(TOPIC, payload, qos=1)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            logger.warning("Publish failed: rc=%d", result.rc)
        time.sleep(PUBLISH_INTERVAL_S)


if __name__ == "__main__":
    main()
