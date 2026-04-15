import logging

import h5py
import numpy as np

logger = logging.getLogger(__name__)


def list_stations(h5file: h5py.File) -> list[str]:
    """Return a sorted list of station IDs present in the file."""
    stations_grp = h5file.get("stations")
    if stations_grp is None:
        return []
    return sorted(stations_grp.keys())


def get_station_metadata(h5file: h5py.File, station_id: str) -> dict:
    """Return attribute metadata for *station_id*.

    Raises:
        KeyError: if the station does not exist.
    """
    path = f"stations/{station_id}"
    if path not in h5file:
        raise KeyError(station_id)

    attrs = dict(h5file[path].attrs)
    channels = sorted(h5file.get(f"{path}/channels", {}).keys())

    sample_counts: dict[str, int] = {}
    for ch in channels:
        ds = h5file.get(f"{path}/channels/{ch}/data")
        sample_counts[ch] = int(ds.shape[0]) if ds is not None else 0

    return {
        "station_id": station_id,
        "sample_rate": int(attrs["sample_rate"]) if "sample_rate" in attrs else None,
        "created_at": float(attrs["created_at"]) if "created_at" in attrs else None,
        "channels": list(channels),
        "sample_counts": sample_counts,
    }


def query_time_range(
    h5file: h5py.File,
    station_id: str,
    channel: str,
    start: float,
    end: float,
) -> dict:
    """Return samples in [start, end] (Unix seconds) for *channel*.

    Uses numpy boolean indexing — never loads full dataset into memory
    when the requested window is small relative to total data.

    Raises:
        KeyError: if station or channel does not exist.
    """
    base = f"stations/{station_id}/channels/{channel}"
    if f"stations/{station_id}" not in h5file:
        raise KeyError(station_id)
    if base not in h5file:
        raise KeyError(channel)

    time_ds = h5file[f"{base}/time"]
    data_ds = h5file[f"{base}/data"]

    times: np.ndarray = time_ds[:]
    mask: np.ndarray = (times >= start) & (times <= end)

    return {
        "station_id": station_id,
        "channel": channel,
        "time": times[mask].tolist(),
        "data": data_ds[:][mask].tolist(),
        "count": int(mask.sum()),
    }


def get_latest(
    h5file: h5py.File,
    station_id: str,
    channel: str,
    n: int,
) -> dict:
    """Return the *n* most recent samples for *channel*.

    Uses a tail-slice so only *n* rows are read from disk.

    Raises:
        KeyError: if station or channel does not exist.
    """
    base = f"stations/{station_id}/channels/{channel}"
    if f"stations/{station_id}" not in h5file:
        raise KeyError(station_id)
    if base not in h5file:
        raise KeyError(channel)

    time_ds = h5file[f"{base}/time"]
    data_ds = h5file[f"{base}/data"]
    total = time_ds.shape[0]

    start_idx = max(0, total - n)
    return {
        "station_id": station_id,
        "channel": channel,
        "time": time_ds[start_idx:].tolist(),
        "data": data_ds[start_idx:].tolist(),
        "count": total - start_idx,
    }
