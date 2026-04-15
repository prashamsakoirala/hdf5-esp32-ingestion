import logging
import queue
import threading
import time
from collections import defaultdict

import h5py
import numpy as np

logger = logging.getLogger(__name__)

CHUNK_SIZE = 1024
COMPRESSION = "lzf"


class HDF5Writer(threading.Thread):
    """Daemon thread that drains a queue and batch-writes samples to HDF5."""

    def __init__(self, file_path: str, message_queue: queue.Queue, batch_size: int, warn_threshold: int) -> None:
        super().__init__(daemon=True)
        self._file_path = file_path
        self._queue = message_queue
        self._batch_size = batch_size
        self._warn_threshold = warn_threshold
        self._h5: h5py.File | None = None

    # ------------------------------------------------------------------
    # HDF5 structure helpers
    # ------------------------------------------------------------------

    def _init_station(self, station_id: str) -> None:
        """Create station group and channel datasets if they don't already exist."""
        if f"stations/{station_id}" in self._h5:
            return

        logger.info("Initialising HDF5 group for station %s", station_id)
        grp = self._h5.require_group(f"stations/{station_id}/channels")

        now = time.time()
        self._h5[f"stations/{station_id}"].attrs["created_at"] = now
        self._h5[f"stations/{station_id}"].attrs["sample_rate"] = 500  # nominal 500 SPS

        for ch in ("ch0", "ch1"):
            ch_grp = grp.require_group(ch)
            for ds_name, dtype in (("data", np.float32), ("time", np.float64)):
                ch_grp.create_dataset(
                    ds_name,
                    shape=(0,),
                    maxshape=(None,),
                    dtype=dtype,
                    chunks=(CHUNK_SIZE,),
                    compression=COMPRESSION,
                )

    def _append_batch(
        self,
        station_id: str,
        timestamps: list[int],
        ch0_data: list[int],
        ch1_data: list[int],
    ) -> None:
        """Resize datasets and append one batch of samples."""
        self._init_station(station_id)

        time_s = np.array(timestamps, dtype=np.float64) / 1000.0
        ch0_arr = np.array(ch0_data, dtype=np.float32)
        ch1_arr = np.array(ch1_data, dtype=np.float32)
        n = len(time_s)

        base = f"stations/{station_id}/channels"
        for ch_name, arr in (("ch0", ch0_arr), ("ch1", ch1_arr)):
            for ds_name, data in (("data", arr), ("time", time_s)):
                ds = self._h5[f"{base}/{ch_name}/{ds_name}"]
                old_len = ds.shape[0]
                ds.resize((old_len + n,))
                ds[old_len:] = data

        self._h5.flush()

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def run(self) -> None:
        try:
            import os
            # Use "w" when creating a new file so the full HDF5 superblock is
            # written to disk immediately (96-byte partial write in "a" mode on
            # a new file would leave readers seeing a truncated file).
            mode = "a" if os.path.exists(self._file_path) else "w"
            self._h5 = h5py.File(self._file_path, mode)
            self._h5.flush()
        except Exception as exc:
            logger.critical("Cannot open HDF5 file %s: %s", self._file_path, exc)
            return

        # Accumulator: station_id → list of (timestamp_ms, ch0, ch1)
        pending: dict[str, list[tuple[int, int, int]]] = defaultdict(list)

        logger.info("HDF5Writer started, writing to %s", self._file_path)

        while True:
            depth = self._queue.qsize()
            if depth > self._warn_threshold:
                logger.warning("Queue depth %d exceeds threshold %d", depth, self._warn_threshold)

            # Drain up to batch_size items from the queue
            try:
                station_id, samples = self._queue.get(timeout=1.0)
                pending[station_id].extend(samples)
            except queue.Empty:
                pass

            # Write any station that has accumulated enough samples
            for sid, buf in list(pending.items()):
                if len(buf) >= self._batch_size:
                    ts, c0, c1 = zip(*buf[: self._batch_size])
                    try:
                        self._append_batch(sid, list(ts), list(c0), list(c1))
                    except Exception as exc:
                        logger.error("HDF5 write error for station %s: %s", sid, exc)
                    pending[sid] = buf[self._batch_size :]
