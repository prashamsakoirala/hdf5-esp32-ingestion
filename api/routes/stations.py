import logging
from contextlib import contextmanager
from typing import Generator, Optional

import h5py
from fastapi import APIRouter, HTTPException, Query

import config
import hdf5_reader
from config import DEFAULT_LATEST_COUNT

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/stations")


@contextmanager
def _open_h5() -> Generator[h5py.File, None, None]:
    """Open the HDF5 file read-only for the duration of a single request.

    Opening per-request (rather than holding one handle open) ensures the API
    always sees the latest data written by the ingestion service without
    requiring SWMR mode.
    """
    try:
        f = h5py.File(config.HDF5_PATH, "r")
    except OSError as exc:
        logger.error("Cannot open HDF5 file: %s", exc)
        raise HTTPException(status_code=503, detail="Data file unavailable")
    try:
        yield f
    finally:
        f.close()


@router.get("")
async def list_stations() -> dict:
    with _open_h5() as h5:
        return {"stations": hdf5_reader.list_stations(h5)}


@router.get("/{station_id}")
async def get_station(station_id: str) -> dict:
    with _open_h5() as h5:
        try:
            return hdf5_reader.get_station_metadata(h5, station_id)
        except KeyError:
            raise HTTPException(status_code=404, detail=f"Station '{station_id}' not found")


@router.get("/{station_id}/channels/{ch}/data")
async def get_channel_data(
    station_id: str,
    ch: str,
    start: Optional[float] = Query(default=None, description="Start time as Unix timestamp (seconds)"),
    end: Optional[float] = Query(default=None, description="End time as Unix timestamp (seconds)"),
) -> dict:
    if start is None or end is None:
        raise HTTPException(status_code=400, detail="Both 'start' and 'end' query parameters are required")
    if end <= start:
        raise HTTPException(status_code=400, detail="'end' must be greater than 'start'")

    with _open_h5() as h5:
        try:
            return hdf5_reader.query_time_range(h5, station_id, ch, start, end)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Not found: {exc}")


@router.get("/{station_id}/channels/{ch}/latest")
async def get_channel_latest(
    station_id: str,
    ch: str,
    n: int = Query(default=DEFAULT_LATEST_COUNT, ge=1, description="Number of most recent samples"),
) -> dict:
    with _open_h5() as h5:
        try:
            return hdf5_reader.get_latest(h5, station_id, ch, n)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Not found: {exc}")
