from contextvars import ContextVar

# Request-local counter; no SQL text, parameters or private data retained.
request_query_metrics = ContextVar("oi_request_query_metrics", default=None)
