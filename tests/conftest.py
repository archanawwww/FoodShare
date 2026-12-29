"""Pytest fixtures providing an isolated Flask app and test clients."""

from datetime import timedelta
import io
from PIL import Image
import pytest

from app import create_app
from app.config import TestConfig
from app.models import db, utc_now


@pytest.fixture
def app(tmp_path):
    """Create a fresh Flask app backed by an in-memory SQLite database for each test."""

    class IsolatedTestConfig(TestConfig):
        UPLOAD_FOLDER = str(tmp_path / "uploads")
        MAX_UPLOAD_MB = 1
        MAX_CONTENT_LENGTH = 1024 * 1024  # 1 MB limit for faster upload-limit testing

    flask_app = create_app(IsolatedTestConfig)
    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    """Default test client."""
    return app.test_client()


def register_user(
    client,
    *,
    email,
    role="giver",
    organization_type=None,
    full_name="Test User",
    organization_name="Test Org",
    password="password123",
    phone="+1-555-0100",
    address="100 Green Street, Downtown",
):
    """Helper to register a user via the REST API."""
    if organization_type is None:
        organization_type = "Restaurant" if role == "giver" else "NGO"
    return client.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "role": role,
            "organization_type": organization_type,
            "organization_name": organization_name,
            "phone": phone,
            "address": address,
        },
    )


def create_sample_listing(client, overrides=None):
    """Helper to post a valid food listing as the currently logged-in giver."""
    now = utc_now()
    payload = {
        "food_name": "Fresh Vegetable Pulao",
        "description": "Packed cleanly in insulated steel containers.",
        "category": "Cooked Meals",
        "dietary_type": "veg",
        "quantity": "15 kg",
        "meals_count": 30,
        "cooked_at": (now - timedelta(hours=1)).isoformat() + "Z",
        "pickup_deadline": (now + timedelta(hours=4)).isoformat() + "Z",
        "pickup_location": "Downtown Community Kitchen",
        "pricing_type": "free",
        "price": 0,
        "contact_name": "Chef Anita",
        "contact_phone": "+1-555-9999",
        "contact_details": "Back kitchen gate near loading dock",
        "safety_confirmed": True,
    }
    if overrides:
        payload.update(overrides)
    return client.post("/api/listings", json=payload)


def make_test_image_bytes(fmt="PNG", size=(40, 40), color=(34, 197, 94)):
    """Generate valid in-memory image bytes for upload tests."""
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format=fmt)
    buf.seek(0)
    return buf
