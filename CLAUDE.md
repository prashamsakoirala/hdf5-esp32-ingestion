# CLAUDE.md — Seismic Data Pipeline (Server)

## Project Overview
This is the backend infrastructure for a seismic data acquisition system. It runs on a University Ubuntu 22.04 VM as the user `vcm` (use `sudo` for privileged commands). All services are containerized with Docker Compose.

## Architecture
Three Docker containers on a `seismic-net` bridge network sharing an `hdf5_data` named volume:

1. **mosquitto** — MQTT broker with mTLS (port 8883 only, no plaintext)
2. **ingestion** — Python service: subscribes to MQTT, deserializes binary, batch-writes to HDF5
3. **api** — FastAPI service: read-only REST API for querying HDF5 data (port 8000)

Data flow: `ESP32 → MQTT(TLS) → ingestion → HDF5 ← api → HTTP clients`

## Current Focus: Data Pipeline ONLY
The alert pipeline (STA/LTA, event detection) is NOT implemented yet. Do not add alert-related code unless explicitly asked.

## Directory Structure
```
~/iot-pipeline/
├── CLAUDE.md
├── docker-compose.yml
├── mosquitto/
│   ├── config/mosquitto.conf
│   ├── config/passwd
│   ├── certs/                   # CA + server + client certs (mTLS)
│   ├── data/                    # broker persistence
│   └── log/                     # mosquitto.log
├── ingestion/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                  # entry point ONLY — wires modules, starts threads
│   ├── config.py                # all constants and configuration
│   ├── parser.py                # binary deserialization
│   ├── mqtt_client.py           # MQTT connection + TLS setup
│   └── hdf5_writer.py           # HDF5 init + batch write loop
├── api/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                  # FastAPI app creation + lifespan + router includes
│   ├── config.py                # file paths, default query params
│   ├── hdf5_reader.py           # all HDF5 read operations
│   └── routes/
│       ├── __init__.py
│       ├── health.py            # GET / health check
│       └── stations.py          # all /stations/* endpoints
├── tools/
│   ├── fake_esp32.py            # synthetic binary payload publisher
│   ├── export_data.py           # HDF5 → CSV/NPZ exporter
│   ├── backup.sh                # snapshot HDF5 to dated backup
│   └── sync_remote.sh           # rsync to remote server
├── docs/
│   └── migration.md             # server migration runbook
└── data/
    └── seismic.h5               # HDF5 data file (Docker volume mount)
```

## Code Organization Rules

CRITICAL: No single .py file should exceed ~150 lines. Every module has one job.

### Ingestion Service Modules

**main.py** (~30 lines max) — Entry point only. Imports config, mqtt_client, hdf5_writer. Creates the shared queue. Starts the HDF5 writer thread. Creates and starts the MQTT client. Blocks on MQTT loop. Nothing else lives here.

**config.py** (~30 lines) — All constants:
- MQTT broker host, port
- TLS cert file paths (ca.crt, ingestion-client.crt, ingestion-client.key)
- MQTT topic to subscribe to
- Station ID
- Batch size (100 samples)
- Queue warning threshold (50 batches)
- HDF5 file path
- Logging configuration

**parser.py** (~40 lines) — Single function: `parse_payload(raw_bytes: bytes) -> list[tuple[int, int, int]]`. Takes raw MQTT payload bytes, returns list of (timestamp_ms, ch0_raw, ch1_raw) tuples. Pure function — no side effects, no state, no imports beyond struct. Validates payload length before unpacking. Raises ValueError on malformed data.

**mqtt_client.py** (~60 lines) — `create_mqtt_client(config, message_queue) -> paho.Client`. Sets up TLS with client certs. Defines on_connect (subscribe to topic) and on_message (call parser, push parsed samples to queue). Returns configured client ready to connect. Does NOT start the loop — main.py does that.

**hdf5_writer.py** (~100 lines) — `HDF5Writer` class:
- `__init__(self, file_path, queue)` — opens HDF5 file in append mode
- `_init_station(self, station_id)` — creates station group + channel datasets if they don't exist
- `_append_batch(self, station_id, timestamps, ch0_data, ch1_data)` — resize + write
- `run(self)` — main loop: drain queue, accumulate samples, write when batch is full, log warning if queue depth > threshold
- Thread target: `writer.run()`

### API Service Modules

**main.py** (~20 lines max) — Creates FastAPI app with lifespan context manager that opens/closes HDF5 file handle. Includes routers. Nothing else.

**config.py** (~15 lines) — HDF5 file path, default query params (default latest count, max response size).

**hdf5_reader.py** (~100 lines) — All HDF5 read operations:
- `list_stations(h5file) -> list[str]`
- `get_station_metadata(h5file, station_id) -> dict`
- `query_time_range(h5file, station_id, channel, start, end) -> dict`
- `get_latest(h5file, station_id, channel, n) -> dict`
Each function takes the h5py.File handle as first argument. Uses numpy boolean indexing for time filtering. Never loads entire datasets into memory.

**routes/health.py** (~10 lines) — Single `GET /` endpoint returning `{"status": "ok"}`.

**routes/stations.py** (~80 lines) — All station endpoints:
- `GET /stations` — list stations
- `GET /stations/{station_id}` — metadata
- `GET /stations/{station_id}/channels/{ch}/data?start=&end=` — time range query
- `GET /stations/{station_id}/channels/{ch}/latest?n=1000` — most recent samples
Each endpoint calls an hdf5_reader function. Handles errors (missing station, empty data).

### Import Rules
- Each module imports only what it needs
- No circular imports
- Dependency flows ONE direction:
  - `main → mqtt_client → parser`
  - `main → hdf5_writer`
  - `routes → hdf5_reader → config`

## Key Technical Constraints

### Binary Payload Format (ESP32 ↔ Python)
Each MQTT message on `sensors/{station_id}/raw` contains 100 samples:
```
[uint32 timestamp_ms][int32 ch0_raw][int32 ch1_raw] × 100
= 12 bytes × 100 = 1200 bytes per message
```
All values are **little-endian**. Python unpacking:
```python
struct.unpack_from('<Iii', payload, offset=i*12)
```
The `I` format is unsigned 32-bit (uint32 for timestamp). The `i` format is signed 32-bit int (int32 for ADC values).

### HDF5 Data Model
```
/stations/{station_id}/
    attrs: {sample_rate, created_at}
    /channels/
        /ch0/
            data: float32, chunks=(1024,), compression="lzf", maxshape=(None,)
            time: float64 (Unix epoch seconds, converted from timestamp_ms)
        /ch1/
            data: float32, chunks=(1024,), compression="lzf", maxshape=(None,)
            time: float64
```
- Datasets grow via `resize()` + slice write
- Keep HDF5 file open persistently in ingestion (do NOT open/close per message)
- API opens in read-only mode: `h5py.File(path, "r")`
- No SWMR required — separate processes open the file independently

### MQTT Topics
- `sensors/{station_id}/raw` — binary batch data (100 samples per message)

### TLS/mTLS
- Broker: port 8883 only, requires client certificates
- Broker hostname: `vcm-53151.vm.duke.edu`
- CA cert: `mosquitto/certs/ca.crt`
- Ingestion client: `mosquitto/certs/ingestion-client.crt` + `.key`
- ESP32 client: `mosquitto/certs/esp32-client.crt` + `.key`
- `require_certificate true` and `use_identity_as_username true` in mosquitto.conf

### Docker
- User is `vcm`, use `sudo` for privileged operations
- Use `docker compose` (plugin, no hyphen), not `docker-compose`
- Named volume `hdf5_data` shared between ingestion (rw) and api (ro)
- All containers on `seismic-net` bridge network
- `restart: always` on all services
- Cert files mounted read-only into containers that need them

## Coding Standards

### Python
- Libraries allowed: paho-mqtt, h5py, numpy, fastapi, uvicorn — NO others unless asked
- Use `queue.Queue` for thread-safe communication between MQTT and HDF5 threads
- Use `threading` module (not multiprocessing) for ingestion service
- Use `contextlib.asynccontextmanager` for FastAPI lifespan (not deprecated `on_event`)
- Use numpy boolean indexing for time-range filtering in API
- Always validate/try-except around binary unpacking — malformed payloads must not crash ingestion
- Log using Python's `logging` module, not print statements
- Type hints on all function signatures

### Error Handling
- Ingestion must survive: malformed payloads, MQTT disconnects, HDF5 write errors
- API must survive: missing stations, empty datasets, invalid query params
- Never crash on bad input — log and continue

### API Design
- Strictly read-only — no writes to HDF5 from API
- Use FastAPI lifespan to hold h5py.File handle open across requests
- Return JSON with consistent structure
- Use query params for time filtering: `start` and `end` as Unix timestamps (float)
- Use HTTPException with appropriate status codes for errors

## Common Commands
```bash
# Build and start all services
docker compose up -d --build

# View logs
docker compose logs -f ingestion
docker compose logs -f api
docker compose logs -f mosquitto

# Restart a single service
docker compose restart ingestion

# Stop everything
docker compose down

# Test API
curl http://localhost:8000/
curl http://localhost:8000/stations
curl http://localhost:8000/stations/esp32_01/channels/ch0/latest

# Run fake publisher (from VM, outside Docker)
cd ~/iot-pipeline
python3 tools/fake_esp32.py

# Test MQTT with certs
mosquitto_pub -h vcm-53151.vm.duke.edu -p 8883 \
  --cafile mosquitto/certs/ca.crt \
  --cert mosquitto/certs/esp32-client.crt \
  --key mosquitto/certs/esp32-client.key \
  -t "sensors/esp32_01/raw" -f /path/to/test_payload.bin
```

## Debugging Priorities
1. Binary format mismatch (C struct packing ↔ Python struct unpacking) — check endianness and signedness
2. TLS handshake failures — check cert CN matches broker hostname (vcm-53151.vm.duke.edu)
3. HDF5 file corruption — verify only one writer at a time
4. Queue overflow — ingestion writing slower than MQTT receiving
5. Timestamp drift — verify NTP sync on ESP32, consistent epoch base

## What NOT To Do
- Do not implement alert pipeline unless explicitly asked
- Do not suggest databases other than HDF5
- Do not add ORMs, SQLAlchemy, or web frameworks other than FastAPI
- Do not use `async` paho-mqtt — use the synchronous threaded client
- Do not open/close HDF5 file per request or per message
- Do not mix ingestion and API write responsibilities
- Do not put more than 150 lines in any single .py file
- Do not put business logic in main.py — it is a wiring file only