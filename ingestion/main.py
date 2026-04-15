import logging
import queue
from types import SimpleNamespace

import config
from hdf5_writer import HDF5Writer
from mqtt_client import create_mqtt_client

logger = logging.getLogger(__name__)


def main() -> None:
    cfg = SimpleNamespace(**{k: v for k, v in vars(config).items() if k.isupper()})

    message_queue: queue.Queue = queue.Queue()

    writer = HDF5Writer(
        file_path=cfg.HDF5_PATH,
        message_queue=message_queue,
        batch_size=cfg.BATCH_SIZE,
        warn_threshold=cfg.QUEUE_WARNING_THRESHOLD,
    )
    writer.start()
    logger.info("HDF5Writer thread started")

    client = create_mqtt_client(cfg, message_queue)
    client.connect(cfg.BROKER_HOST, cfg.BROKER_PORT)
    logger.info("Connecting to broker %s:%d", cfg.BROKER_HOST, cfg.BROKER_PORT)

    client.loop_forever()


if __name__ == "__main__":
    main()
