"""7 类 SSE 事件序列化与无缓冲 StreamingResponse 封装。"""

import json
from collections.abc import AsyncIterator

from starlette.responses import StreamingResponse

from app_agent_core.runtime.manager import Envelope

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def format_sse(envelope: Envelope) -> str:
    data = json.dumps(envelope.to_dict(), ensure_ascii=False)
    return f"event: {envelope.event_type}\ndata: {data}\n\n"


def sse_response(source: AsyncIterator[Envelope]) -> StreamingResponse:
    async def generator() -> AsyncIterator[str]:
        async for envelope in source:
            yield format_sse(envelope)

    return StreamingResponse(generator(), media_type="text/event-stream", headers=SSE_HEADERS)
