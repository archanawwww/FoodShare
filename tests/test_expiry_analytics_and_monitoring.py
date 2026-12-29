"""Automated tests for automatic expiry, analytics, database integrity, health, and metrics."""

from datetime import timedelta

from app.models import FoodListing, db, utc_now
from tests.conftest import create_sample_listing, register_user


def test_automatic_expiry_hides_and_blocks_claims(app):
    """Listings past pickup_deadline automatically expire and cannot be claimed."""
    giver = app.test_client()
    receiver = app.test_client()

    register_user(giver, email="exp_giver@example.com", role="giver")
    register_user(receiver, email="exp_rec@example.com", role="receiver")

    res = create_sample_listing(giver)
    listing_id = res.get_json()["listing"]["id"]

    # Simulate time passing by setting pickup_deadline in the past
    with app.app_context():
        listing = db.session.get(FoodListing, listing_id)
        listing.pickup_deadline = utc_now() - timedelta(minutes=5)
        db.session.commit()

    # Expired food must not appear in available listings
    avail = receiver.get("/api/listings").get_json()
    assert avail["count"] == 0

    # Attempting to claim expired food must be rejected
    claim_res = receiver.post(f"/api/listings/{listing_id}/claim", json={})
    assert claim_res.status_code == 400
    assert "expired" in claim_res.get_json()["error"].lower()

    with app.app_context():
        refreshed = db.session.get(FoodListing, listing_id)
        assert refreshed.status == "expired"


def test_analytics_and_history_calculations(app):
    """Analytics reports donated, claimed, active, expired meals and category counts accurately."""
    giver = app.test_client()
    receiver = app.test_client()

    register_user(giver, email="ana_giver@example.com", role="giver")
    register_user(receiver, email="ana_rec@example.com", role="receiver")

    # 1. Active listing: 25 meals
    create_sample_listing(
        giver, overrides={"food_name": "Bread Loaves", "category": "Bakery & Bread", "meals_count": 25}
    )
    # 2. Claimed & completed listing: 40 meals
    completed_res = create_sample_listing(
        giver, overrides={"food_name": "Hot Dal & Rice", "category": "Cooked Meals", "meals_count": 40}
    )
    completed_id = completed_res.get_json()["listing"]["id"]
    receiver.post(f"/api/listings/{completed_id}/claim", json={})
    giver.post(f"/api/listings/{completed_id}/complete")

    # 3. Expired listing: 10 meals
    exp_res = create_sample_listing(
        giver, overrides={"food_name": "Fruit Salad", "category": "Fruits & Vegetables", "meals_count": 10}
    )
    exp_id = exp_res.get_json()["listing"]["id"]
    with app.app_context():
        exp_item = db.session.get(FoodListing, exp_id)
        exp_item.pickup_deadline = utc_now() - timedelta(minutes=1)
        db.session.commit()

    stats_res = giver.get("/api/analytics")
    assert stats_res.status_code == 200
    stats = stats_res.get_json()

    assert stats["total_food_listings"] == 3
    assert stats["active_donations"] == 1
    assert stats["completed_donations"] == 1
    assert stats["expired_listings"] == 1
    assert stats["total_meals_donated"] == 65  # 25 active + 40 completed (excludes expired)
    assert stats["total_meals_claimed"] == 40
    assert stats["total_meals_completed"] == 40

    cat_lookup = {c["category"]: c for c in stats["donations_by_category"]}
    assert cat_lookup["Cooked Meals"]["meals_count"] == 40
    assert cat_lookup["Bakery & Bread"]["meals_count"] == 25

    history_res = receiver.get("/api/history")
    assert history_res.status_code == 200
    assert len(history_res.get_json()["history"]) == 1


def test_health_and_prometheus_metrics_endpoints(client):
    """Health check and Prometheus /metrics endpoint respond properly."""
    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "healthy"

    # Trigger a request so metrics counters have recorded entries
    client.get("/api/listings")

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    body = metrics.get_data(as_text=True)
    assert "foodshare_http_requests_total" in body
    assert "foodshare_http_request_duration_seconds" in body
    assert "foodshare_active_listings" in body
