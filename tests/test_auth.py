"""Automated tests for authentication, password hashing, sessions, and RBAC."""

from app.models import User
from tests.conftest import create_sample_listing, register_user


def test_register_giver_and_receiver_success(app, client):
    """Both giver and receiver accounts register cleanly with hashed passwords."""
    res_giver = register_user(
        client,
        email="chef@greenleaf.org",
        role="giver",
        organization_type="Restaurant",
        organization_name="Green Leaf Bistro",
    )
    assert res_giver.status_code == 201
    giver_data = res_giver.get_json()["user"]
    assert giver_data["role"] == "giver"
    assert giver_data["organization_type"] == "Restaurant"

    with app.app_context():
        stored = User.query.filter_by(email="chef@greenleaf.org").first()
        assert stored is not None
        assert stored.password_hash != "password123"
        assert stored.check_password("password123")

    client.post("/api/auth/logout")

    res_receiver = register_user(
        client,
        email="help@hopengo.org",
        role="receiver",
        organization_type="NGO",
        organization_name="Hope Shelter NGO",
    )
    assert res_receiver.status_code == 201
    assert res_receiver.get_json()["user"]["role"] == "receiver"


def test_duplicate_email_rejected(client):
    """Registering twice with the same email returns 409 Conflict."""
    first = register_user(client, email="dup@example.com", role="giver")
    assert first.status_code == 201
    second = register_user(client, email="dup@example.com", role="receiver")
    assert second.status_code == 409


def test_login_logout_and_invalid_password(client):
    """Login validates hashed password and manages Flask session cleanly."""
    register_user(client, email="login@example.com", password="secret123", role="giver")
    client.post("/api/auth/logout")

    me_logged_out = client.get("/api/auth/me")
    assert me_logged_out.status_code == 401

    bad_login = client.post(
        "/api/auth/login", json={"email": "login@example.com", "password": "wrong"}
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/auth/login", json={"email": "login@example.com", "password": "secret123"}
    )
    assert good_login.status_code == 200
    assert good_login.get_json()["user"]["email"] == "login@example.com"

    me_logged_in = client.get("/api/auth/me")
    assert me_logged_in.status_code == 200


def test_role_based_access_control(app, client):
    """Receivers cannot post food or confirm pickup; givers cannot claim food."""
    giver_client = app.test_client()
    receiver_client = app.test_client()
    anon_client = app.test_client()

    # Unauthenticated post blocked
    assert anon_client.post("/api/listings", json={}).status_code == 401

    register_user(giver_client, email="giver_rbac@example.com", role="giver")
    register_user(receiver_client, email="receiver_rbac@example.com", role="receiver")

    # Receiver cannot post food
    res_rec_post = create_sample_listing(receiver_client)
    assert res_rec_post.status_code == 403

    # Giver creates listing
    res_create = create_sample_listing(giver_client)
    assert res_create.status_code == 201
    listing_id = res_create.get_json()["listing"]["id"]

    # Giver cannot claim food
    res_giver_claim = giver_client.post(f"/api/listings/{listing_id}/claim", json={})
    assert res_giver_claim.status_code == 403

    # Receiver claims food
    res_claim = receiver_client.post(f"/api/listings/{listing_id}/claim", json={})
    assert res_claim.status_code == 200

    # Receiver cannot confirm pickup
    res_rec_complete = receiver_client.post(f"/api/listings/{listing_id}/complete")
    assert res_rec_complete.status_code == 403
