import logging

# HDF5 data file (Docker volume mount)
HDF5_PATH = "/data/seismic.h5"

# Default number of most-recent samples returned by /latest endpoints
DEFAULT_LATEST_COUNT = 1000

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
