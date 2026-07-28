"""Prometheus metrics for API and agent execution."""

from prometheus_client import Counter, Histogram

HTTP_REQUESTS_TOTAL = Counter(
    "technical_agent_http_requests_total",
    "Total HTTP requests handled by the API.",
    ["method", "path", "status"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "technical_agent_http_request_duration_seconds",
    "HTTP request duration in seconds.",
    ["method", "path"],
)

AGENT_RUNS_TOTAL = Counter(
    "technical_agent_runs_total",
    "Agent runs completed by status.",
    ["status"],
)

TOOL_CALLS_TOTAL = Counter(
    "technical_agent_tool_calls_total",
    "Tool calls completed by tool and status.",
    ["tool_name", "status"],
)
