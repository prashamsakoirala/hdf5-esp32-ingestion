import logging
import queue
from types import SimpleNamespace

import paho.mqtt.client as mqtt

from parser import parse_payload

logger = logging.getLogger(__name__)


def _extract_station_id(topic: str) -> str:
    """Return the station_id segment from 'sensors/{station_id}/raw'."""
    parts = topic.split("/")
    if len(parts) != 3:
        raise ValueError(f"Unexpected topic format: {topic!r}")
    return parts[1]


def create_mqtt_client(
    config: SimpleNamespace,
    message_queue: queue.Queue,
) -> mqtt.Client:
    """Build and return a configured (but not yet connected) paho MQTT client.

    TLS client-certificate authentication is configured using the paths in
    *config*.  The caller is responsible for calling ``client.connect()``
    and ``client.loop_start()`` / ``client.loop_forever()``.
    """
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="ingestion-service",
        protocol=mqtt.MQTTv311,
    )

    client.tls_set(
        ca_certs=config.CA_CERT,
        certfile=config.CLIENT_CERT,
        keyfile=config.CLIENT_KEY,
    )

    def on_connect(
        client: mqtt.Client,
        userdata: object,
        connect_flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        properties: object,
    ) -> None:
        if reason_code == 0:
            logger.info("Connected to broker; subscribing to %s", config.MQTT_TOPIC)
            client.subscribe(config.MQTT_TOPIC, qos=1)
        else:
            logger.error("Connection refused: %s", reason_code)

    def on_message(
        client: mqtt.Client,
        userdata: object,
        msg: mqtt.MQTTMessage,
    ) -> None:
        try:
            station_id = _extract_station_id(msg.topic)
            samples = parse_payload(msg.payload)
            message_queue.put((station_id, samples))
        except ValueError as exc:
            logger.warning("Discarding malformed message on %s: %s", msg.topic, exc)
        except Exception as exc:
            logger.error("Unexpected error processing message: %s", exc)

    def on_disconnect(
        client: mqtt.Client,
        userdata: object,
        disconnect_flags: mqtt.DisconnectFlags,
        reason_code: mqtt.ReasonCode,
        properties: object,
    ) -> None:
        if reason_code != 0:
            logger.warning("Unexpected disconnection (%s); paho will reconnect", reason_code)

    client.on_connect = on_connect
    client.on_message = on_message
    client.on_disconnect = on_disconnect

    return client
