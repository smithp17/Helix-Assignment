from fastapi import HTTPException


class SessionNotFoundError(HTTPException):
    def __init__(self, session_id: str) -> None:
        super().__init__(
            status_code=404,
            detail={"code": "SESSION_NOT_FOUND", "session_id": session_id},
        )


class TraceNotFoundError(HTTPException):
    def __init__(self, trace_id: str) -> None:
        super().__init__(
            status_code=404,
            detail={"code": "TRACE_NOT_FOUND", "trace_id": trace_id},
        )


class UpstreamTimeoutError(HTTPException):
    def __init__(self) -> None:
        super().__init__(
            status_code=504,
            detail={"code": "UPSTREAM_TIMEOUT"},
        )
