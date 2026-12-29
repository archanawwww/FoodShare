"""Tests for HTML template rendering, role redirects, and concurrent claim transactions."""

from concurrent.futures import ThreadPoolExecutor
from app import create_app
from app.config import TestConfig
from app.models import FoodClaim, db
from tests.conftest import create_sample_listing, register_user


def test_html_pages_and_role_redirects(app):
    """All HTML pages render 200 OK and dashboard routes redirect unauthorized roles."""
    anon = app.test_client()
    assert anon.get("/").status_code == 200
    assert b"FoodShare" in anon.get("/").data
    assert anon.get("/auth").status_code == 200
    assert anon.get("/analytics").status_code == 200

    # Unauthenticated access to dashboards redirects to /auth
    assert anon.get("/dashboard/giver").status_code == 302
    assert anon.get("/dashboard/receiver").status_code == 302

    giver = app.test_client()
    register_user(giver, email="page_giver@example.com", role="giver")
    assert giver.get("/dashboard/giver").status_code == 200
    assert giver.get("/dashboard/receiver").status_code == 302

    receiver = app.test_client()
    register_user(receiver, email="page_rec@example.com", role="receiver")
    assert receiver.get("/dashboard/receiver").status_code == 200
    assert receiver.get("/dashboard/giver").status_code == 302


def test_concurrent_claims_allow_only_one_winner(tmp_path):
    """Two simultaneous claim attempts in separate threads allow exactly one winner."""
    db_file = tmp_path / "concurrent_test.db"

    class ConcurrentConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_file}"
        UPLOAD_FOLDER = str(tmp_path / "uploads")

    app = create_app(ConcurrentConfig)
    with app.app_context():
        db.create_all()

    giver = app.test_client()
    register_user(giver, email="conc_giver@example.com", role="giver")
    res = create_sample_listing(giver)
    listing_id = res.get_json()["listing"]["id"]

    rec1 = app.test_client()
    rec2 = app.test_client()
    register_user(rec1, email="conc_r1@example.com", role="receiver")
    register_user(rec2, email="conc_r2@example.com", role="receiver")

    def attempt_claim(client):
        return client.post(f"/api/listings/{listing_id}/claim", json={}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(attempt_claim, rec1)
        f2 = pool.submit(attempt_claim, rec2)
        statuses = sorted([f1.result(), f2.result()])

    assert statuses == [200, 409]
    with app.app_context():
        assert FoodClaim.query.filter_by(listing_id=listing_id).count() == 1
