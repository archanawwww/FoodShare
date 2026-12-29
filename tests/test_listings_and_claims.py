"""Automated tests for food listing creation, filtering, image validation, and claiming."""

from datetime import timedelta
import io
import os

from app.models import DonationHistory, FoodClaim, FoodListing, utc_now
from tests.conftest import create_sample_listing, make_test_image_bytes, register_user


def test_listing_requires_safety_confirmation(client):
    """Giver cannot publish surplus food without confirming food safety."""
    register_user(client, email="safety@example.com", role="giver")
    res = create_sample_listing(client, overrides={"safety_confirmed": False})
    assert res.status_code == 400
    assert "safety" in res.get_json()["error"].lower()


def test_image_upload_validation_and_storage(app, client):
    """Valid images save securely; spoofed/disallowed or oversized files are rejected."""
    register_user(client, email="img@example.com", role="giver")
    now = utc_now()
    base_form = {
        "food_name": "Fresh Croissants",
        "description": "Baked this morning, wrapped individually.",
        "category": "Bakery & Bread",
        "dietary_type": "veg",
        "quantity": "40 pieces",
        "meals_count": "20",
        "cooked_at": (now - timedelta(hours=1)).isoformat() + "Z",
        "pickup_deadline": (now + timedelta(hours=5)).isoformat() + "Z",
        "pickup_location": "Maple Bakery, East Side",
        "pricing_type": "free",
        "contact_name": "Baker Sam",
        "contact_phone": "+1-555-3210",
        "safety_confirmed": "true",
    }

    # 1. Invalid extension rejected
    bad_ext = dict(base_form)
    bad_ext["image"] = (io.BytesIO(b"not an image"), "payload.txt")
    res_bad_ext = client.post("/api/listings", data=bad_ext, content_type="multipart/form-data")
    assert res_bad_ext.status_code == 400

    # 2. Disguised non-image bytes with .jpg extension rejected by Pillow verification
    fake_jpg = dict(base_form)
    fake_jpg["image"] = (io.BytesIO(b"<html>fake jpg</html>"), "fake.jpg")
    res_fake = client.post("/api/listings", data=fake_jpg, content_type="multipart/form-data")
    assert res_fake.status_code == 400

    # 3. Oversized file (> 1 MB in IsolatedTestConfig) rejected with 413
    oversized = dict(base_form)
    oversized["image"] = (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * (1024 * 1024 + 500)), "big.png")
    res_big = client.post("/api/listings", data=oversized, content_type="multipart/form-data")
    assert res_big.status_code == 413

    # 4. Valid PNG image accepted and saved with randomized UUID filename
    good_form = dict(base_form)
    good_form["image"] = (make_test_image_bytes("PNG"), "croissants.png")
    res_good = client.post("/api/listings", data=good_form, content_type="multipart/form-data")
    assert res_good.status_code == 201
    image_url = res_good.get_json()["listing"]["image_url"]
    assert image_url.startswith("/uploads/")
    assert "croissants.png" not in image_url

    saved_name = image_url.split("/uploads/")[1]
    assert os.path.exists(os.path.join(app.config["UPLOAD_FOLDER"], saved_name))


def test_food_filtering_and_privacy_before_claim(app, client):
    """Receivers can filter listings, and private contact details stay hidden before claiming."""
    giver_client = app.test_client()
    receiver_client = app.test_client()

    register_user(giver_client, email="filter_giver@example.com", role="giver")
    register_user(receiver_client, email="filter_rec@example.com", role="receiver")

    create_sample_listing(
        giver_client,
        overrides={
            "food_name": "Paneer Butter Masala & Naan",
            "category": "Cooked Meals",
            "dietary_type": "veg",
            "meals_count": 40,
            "pickup_location": "Indiranagar Hub",
            "pricing_type": "free",
            "contact_phone": "+91-90000-11111",
        },
    )
    create_sample_listing(
        giver_client,
        overrides={
            "food_name": "Chicken Biryani Trays",
            "category": "Cooked Meals",
            "dietary_type": "non-veg",
            "meals_count": 15,
            "pickup_location": "Koramangala Hall",
            "pricing_type": "low-price",
            "price": 3.5,
            "contact_phone": "+91-90000-22222",
        },
    )

    # Search by food name + location + veg + min_meals + free
    res = receiver_client.get(
        "/api/listings?q=Paneer&location=Indiranagar&dietary_type=veg&min_meals=30&pricing_type=free"
    )
    assert res.status_code == 200
    items = res.get_json()["listings"]
    assert len(items) == 1
    assert items[0]["food_name"] == "Paneer Butter Masala & Naan"

    # Private contact info MUST NOT appear before claim
    assert "giver_contact" not in items[0]
    detail_res = receiver_client.get(f"/api/listings/{items[0]['id']}")
    assert detail_res.status_code == 200
    assert "giver_contact" not in detail_res.get_json()["listing"]


def test_claim_hides_listing_prevents_duplicate_and_completes_pickup(app):
    """
    A listing can only be claimed once; second receiver gets 409;
    contact info unlocks for both parties; giver confirms pickup creating DonationHistory.
    """
    giver = app.test_client()
    receiver_1 = app.test_client()
    receiver_2 = app.test_client()

    register_user(giver, email="giver_claim@example.com", role="giver", phone="111-222-3333")
    register_user(receiver_1, email="rec1@example.com", role="receiver", phone="444-555-6666")
    register_user(receiver_2, email="rec2@example.com", role="receiver", phone="777-888-9999")

    res_create = create_sample_listing(giver, overrides={"contact_phone": "111-222-3333"})
    listing_id = res_create.get_json()["listing"]["id"]

    # First receiver claims successfully
    res_claim_1 = receiver_1.post(
        f"/api/listings/{listing_id}/claim",
        json={"notes": "Arriving in 20 minutes"},
    )
    assert res_claim_1.status_code == 200
    claimed_data = res_claim_1.get_json()["listing"]
    assert claimed_data["status"] == "claimed"
    assert claimed_data["giver_contact"]["contact_phone"] == "111-222-3333"

    # Second receiver cannot claim the same food listing
    res_claim_2 = receiver_2.post(f"/api/listings/{listing_id}/claim", json={})
    assert res_claim_2.status_code == 409

    # Listing disappears from available food feed
    available_res = receiver_2.get("/api/listings")
    assert available_res.get_json()["count"] == 0

    # Receiver 2 cannot view private contact info on detail endpoint
    rec2_detail = receiver_2.get(f"/api/listings/{listing_id}")
    assert "giver_contact" not in rec2_detail.get_json()["listing"]

    # Giver sees claim status and receiver 1's contact details
    giver_mine = giver.get("/api/listings/mine").get_json()["listings"]
    assert giver_mine[0]["claim"]["receiver"]["phone"] == "444-555-6666"

    # Giver confirms successful pickup
    complete_res = giver.post(f"/api/listings/{listing_id}/complete")
    assert complete_res.status_code == 200
    assert complete_res.get_json()["listing"]["status"] == "completed"

    with app.app_context():
        assert FoodClaim.query.count() == 1
        assert DonationHistory.query.count() == 1
        listing = db_get(app, FoodListing, listing_id)
        assert listing.status == "completed"


def db_get(app, model, pk):
    """Fetch row by primary key cleanly using SQLAlchemy Session.get."""
    from app.models import db

    return db.session.get(model, pk)
