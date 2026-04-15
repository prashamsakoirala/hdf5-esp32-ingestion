import struct

SAMPLE_SIZE = 12       # uint32 + int32 + int32
SAMPLE_FORMAT = "<Iii"  # little-endian: uint32, int32, int32


def parse_payload(raw_bytes: bytes) -> list[tuple[int, int, int]]:
    """Deserialize an ESP32 binary payload.

    Each sample is 12 bytes: [uint32 timestamp_ms][int32 ch0][int32 ch1],
    all little-endian.  A valid message contains exactly 100 samples
    (1200 bytes), but any positive multiple of 12 is accepted.

    Returns:
        List of (timestamp_ms, ch0_raw, ch1_raw) tuples.

    Raises:
        ValueError: if the payload length is not a positive multiple of 12.
    """
    n = len(raw_bytes)
    if n == 0 or n % SAMPLE_SIZE != 0:
        raise ValueError(
            f"Payload length {n} is not a positive multiple of {SAMPLE_SIZE}"
        )

    num_samples = n // SAMPLE_SIZE
    samples: list[tuple[int, int, int]] = []
    for i in range(num_samples):
        ts_ms, ch0, ch1 = struct.unpack_from(SAMPLE_FORMAT, raw_bytes, offset=i * SAMPLE_SIZE)
        samples.append((ts_ms, ch0, ch1))

    return samples
