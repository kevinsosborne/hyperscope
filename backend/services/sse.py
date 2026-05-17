"""Server-Sent Events emitter for live pipeline progress.

Each pipeline run gets a job_id and an asyncio.Queue of events. The /pipeline/stream/{job_id}
endpoint subscribes to that queue and forwards events to the client.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, asdict
from typing import AsyncIterator


@dataclass
class PipelineEvent:
    job_id: str
    node: str             # node id e.g. "N5_concern_extractor"
    status: str           # "started" | "progress" | "complete" | "failed"
    message: str = ""
    payload: dict | None = None
    timestamp: float = 0.0

    def to_dict(self) -> dict:
        d = asdict(self)
        if d["timestamp"] == 0.0:
            d["timestamp"] = time.time()
        return d


_queues: dict[str, asyncio.Queue[PipelineEvent | None]] = defaultdict(asyncio.Queue)


def new_job_id() -> str:
    return uuid.uuid4().hex[:12]


async def emit(event: PipelineEvent) -> None:
    await _queues[event.job_id].put(event)


async def finish(job_id: str) -> None:
    """Signal end-of-stream."""
    await _queues[job_id].put(None)


async def stream(job_id: str) -> AsyncIterator[dict]:
    """Async generator yielding event dicts. sse_starlette wraps into SSE protocol."""
    q = _queues[job_id]
    while True:
        event = await q.get()
        if event is None:
            yield {"event": "end", "data": "{}"}
            del _queues[job_id]
            return
        yield {"event": "node", "data": json.dumps(event.to_dict())}
