import logging

# MQTT broker
BROKER_HOST = "vcm-53151.vm.duke.edu"
BROKER_PORT = 8883

# TLS certificate paths (as mounted inside the container)
CA_CERT = "/certs/ca.crt"
CLIENT_CERT = "/certs/ingestion-client.crt"
CLIENT_KEY = "/certs/ingestion-client.key"

# MQTT topic — '+' matches any station_id
MQTT_TOPIC = "sensors/+/raw"

# Batch and queue tuning
BATCH_SIZE = 100
QUEUE_WARNING_THRESHOLD = 50

# HDF5 storage
HDF5_PATH = "/data/seismic.h5"

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
