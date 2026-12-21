import json

SSE_HEADERS = {
    "Content-Type": "text/event-stream; charset=utf-8",
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
}


def sse_event(data: dict) -> bytes:
    """`data: {json}\\n\\n`. JSON은 JS JSON.stringify와 같은 모양(공백 없음, 한글 그대로)."""
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"data: {payload}\n\n".encode()
