"""
Prometheus instrumentation for FoodShare.

Tracks:
- Total HTTP requests by method, endpoint, and status code.
- HTTP error counts (4xx and 5xx responses).
- Request latency histogram (for p50 / p95 / average response time).
- Business metrics: listings created, food claims, pickups completed, active listings.
"""

import time
from flask import Response, g, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "foodshare_http_requests_total",
    "Total HTTP requests handled by FoodShare",
    ["method", "endpoint", "status"],
)

HTTP_ERRORS_TOTAL = Counter(
    "foodshare_http_errors_total",
    "Total HTTP error responses (4xx and 5xx)",
    ["method", "endpoint", "status"],
)

HTTP_REQUEST_DURATION = Histogram(
    "foodshare_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

LISTINGS_CREATED_TOTAL = Counter(
    "foodshare_listings_created_total",
    "Total surplus food listings posted",
    ["category", "pricing_type"],
)

CLAIMS_TOTAL = Counter(
    "foodshare_claims_total",
    "Total successful food claims",
)

PICKUPS_COMPLETED_TOTAL = Counter(
    "foodshare_pickups_completed_total",
    "Total food pickups confirmed by givers",
)

ACTIVE_LISTINGS_GAUGE = Gauge(
    "foodshare_active_listings",
    "Current number of available unexpired food listings",
)


def register_metrics(app):
    """Attach Prometheus request timing hooks and the /metrics scrape endpoint."""

    @app.before_request
    def _start_timer():
        g.request_start_time = time.perf_counter()

    @app.after_request
    def _record_request_metrics(response):
        # Use parameterized URL rule (e.g. /api/listings/<int:listing_id>) to avoid high cardinality
        endpoint = request.url_rule.rule if request.url_rule else "unmatched"
        method = request.method
        status = str(response.status_code)

        # Avoid counting Prometheus's own polling in API request totals
        if endpoint != "/metrics":
            HTTP_REQUESTS_TOTAL.labels(method=method, endpoint=endpoint, status=status).inc()
            if response.status_code >= 400:
                HTTP_ERRORS_TOTAL.labels(method=method, endpoint=endpoint, status=status).inc()
            if hasattr(g, "request_start_time"):
                elapsed = time.perf_counter() - g.request_start_time
                HTTP_REQUEST_DURATION.labels(method=method, endpoint=endpoint).observe(elapsed)

        return response

    @app.route("/metrics")
    def metrics():
        """Expose metrics in Prometheus text exposition format."""
        from app.models import FoodListing, utc_now

        try:
            active_count = FoodListing.query.filter(
                FoodListing.status == "available",
                FoodListing.pickup_deadline > utc_now(),
            ).count()
            ACTIVE_LISTINGS_GAUGE.set(active_count)
        except Exception:
            # Never fail the /metrics endpoint if the database is temporarily unavailable
            pass

        return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
