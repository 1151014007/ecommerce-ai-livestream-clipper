from app.contracts import DomainError


def canonical_interval(start_ms, end_ms, duration_ms):
    if (
        any(type(n) is not int for n in (start_ms, end_ms, duration_ms))
        or not 0 <= start_ms < end_ms <= duration_ms
    ):
        raise DomainError(422, "transcript_range", "媒体时间区间超出范围")
    return start_ms, end_ms


def chunk_interval(start_ms, end_ms, chunk_start_ms, chunk_end_ms):
    canonical_interval(start_ms, end_ms, chunk_end_ms - chunk_start_ms)
    # Chunk offsets are already relative to media zero; raw PTS never enters this conversion.
    return chunk_start_ms + start_ms, chunk_start_ms + end_ms
