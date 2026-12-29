"""
Routes and REST API endpoints for FoodShare.

Sections:
1. Helper utilities (authentication decorators, datetime parsing, image validation, expiry sync)
2. HTML Page Routes (landing, auth, dashboards, analytics, uploaded file serving, health)
3. Authentication API (/api/auth/*)
4. Food Listing & Claim API (/api/listings/*, /api/claims/*)
5. Analytics & Donation History API (/api/analytics, /api/history)
"""

from datetime import datetime, timezone
from functools import wraps
import os
import uuid

from flask import (
    Blueprint,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, or_, text
from sqlalchemy.exc import IntegrityError

from app.metrics import CLAIMS_TOTAL, LISTINGS_CREATED_TOTAL, PICKUPS_COMPLETED_TOTAL
from app.models import (
    FOOD_CATEGORIES,
    GIVER_ORG_TYPES,
    RECEIVER_ORG_TYPES,
    DonationHistory,
    FoodClaim,
    FoodListing,
    User,
    db,
    utc_now,
)

main_bp = Blueprint("main", __name__)

ALLOWED_PIL_FORMATS = {"png", "jpeg", "webp", "gif"}


# ---------------------------------------------------------------------------
# Helper Functions
# ---------------------------------------------------------------------------


def get_current_user():
    """Return the logged-in User object from the Flask session, or None."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    return db.session.get(User, user_id)


def login_required(view_func):
    """Decorator enforcing an authenticated user session for API endpoints."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({"error": "Authentication required. Please log in."}), 401
        return view_func(user, *args, **kwargs)

    return wrapped


def role_required(required_role):
    """Decorator enforcing both login and a specific account role ('giver' or 'receiver')."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if not user:
                return jsonify({"error": "Authentication required. Please log in."}), 401
            if user.role != required_role:
                return (
                    jsonify(
                        {
                            "error": (
                                f"Access denied. This action requires a '{required_role}' account."
                            )
                        }
                    ),
                    403,
                )
            return view_func(user, *args, **kwargs)

        return wrapped

    return decorator


def parse_iso_datetime(value):
    """
    Parse ISO-8601 date/time strings into naive UTC datetimes.

    Supports formats like:
    - '2026-12-29T18:30:00Z'
    - '2026-12-29T18:30:00+05:30'
    - '2026-12-29T18:30'
    """
    if not value or not isinstance(value, str):
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None

    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def parse_bool(value):
    """Interpret form/JSON boolean representations safely."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "on"}
    return False


def sync_expired_listings():
    """
    Automatically mark any available listings past their pickup deadline as 'expired'.

    This guarantees expired listings are never shown as available and cannot be claimed.
    """
    now = utc_now()
    updated = (
        FoodListing.query.filter(
            FoodListing.status == "available",
            FoodListing.pickup_deadline <= now,
        ).update({"status": "expired"}, synchronize_session=False)
    )
    if updated:
        db.session.commit()


def validate_and_save_image(file_storage):
    """
    Validate an uploaded food image (extension, file size, and actual image bytes)
    and store it under UPLOAD_FOLDER with a randomized UUID filename.

    Returns (filename, error_message).
    """
    if not file_storage or not file_storage.filename:
        return None, None

    original_name = file_storage.filename.strip()
    if "." not in original_name:
        return None, "Uploaded image must have a valid file extension (.png, .jpg, .jpeg, .webp, .gif)."

    ext = original_name.rsplit(".", 1)[1].lower()
    allowed_exts = current_app.config["ALLOWED_IMAGE_EXTENSIONS"]
    if ext not in allowed_exts:
        return None, f"Unsupported image type '.{ext}'. Allowed types: {', '.join(sorted(allowed_exts))}."

    # Check actual file size before saving
    file_storage.stream.seek(0, os.SEEK_END)
    file_size = file_storage.stream.tell()
    file_storage.stream.seek(0)

    max_bytes = current_app.config["MAX_CONTENT_LENGTH"]
    if file_size == 0:
        return None, "Uploaded image file is empty."
    if file_size > max_bytes:
        max_mb = current_app.config["MAX_UPLOAD_MB"]
        return None, f"Image file exceeds maximum allowed size of {max_mb} MB."

    # Verify image signature / integrity using Pillow so non-image files cannot be disguised
    try:
        img = Image.open(file_storage.stream)
        img.verify()
        detected_format = (img.format or "").lower()
    except (UnidentifiedImageError, Exception):
        return None, "Uploaded file is not a valid or supported image."
    finally:
        file_storage.stream.seek(0)

    if detected_format not in ALLOWED_PIL_FORMATS:
        return None, f"Invalid image format '{detected_format}'."

    normalized_ext = "jpg" if detected_format == "jpeg" else detected_format
    safe_filename = f"{uuid.uuid4().hex}.{normalized_ext}"
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    file_storage.save(os.path.join(upload_dir, safe_filename))
    return safe_filename, None


# ---------------------------------------------------------------------------
# HTML Page & Infrastructure Routes
# ---------------------------------------------------------------------------


@main_bp.route("/")
def index():
    """Render the public FoodShare landing page."""
    return render_template("index.html", user=get_current_user())


@main_bp.route("/auth")
def auth_page():
    """Render the sign-up and log-in page."""
    user = get_current_user()
    if user:
        target = "main.giver_dashboard" if user.role == "giver" else "main.receiver_dashboard"
        return redirect(url_for(target))
    return render_template(
        "auth.html",
        giver_org_types=GIVER_ORG_TYPES,
        receiver_org_types=RECEIVER_ORG_TYPES,
    )


@main_bp.route("/dashboard/giver")
def giver_dashboard():
    """Render the Food Giver dashboard (role-protected)."""
    user = get_current_user()
    if not user:
        return redirect(url_for("main.auth_page"))
    if user.role != "giver":
        return redirect(url_for("main.receiver_dashboard"))
    return render_template(
        "giver_dashboard.html",
        user=user,
        categories=FOOD_CATEGORIES,
    )


@main_bp.route("/dashboard/receiver")
def receiver_dashboard():
    """Render the Food Receiver dashboard (role-protected)."""
    user = get_current_user()
    if not user:
        return redirect(url_for("main.auth_page"))
    if user.role != "receiver":
        return redirect(url_for("main.giver_dashboard"))
    return render_template(
        "receiver_dashboard.html",
        user=user,
        categories=FOOD_CATEGORIES,
    )


@main_bp.route("/analytics")
def analytics_page():
    """Render the impact & analytics dashboard."""
    return render_template("analytics.html", user=get_current_user())


@main_bp.route("/uploads/<path:filename>")
def serve_upload(filename):
    """Serve uploaded food photos safely from the configured uploads folder."""
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)


@main_bp.route("/health")
def health_check():
    """Health check endpoint used by Docker, load balancers, and monitoring."""
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "healthy", "database": "connected"}), 200
    except Exception as exc:
        return jsonify({"status": "unhealthy", "database": str(exc)}), 503


# ---------------------------------------------------------------------------
# Authentication API
# ---------------------------------------------------------------------------


@main_bp.route("/api/auth/register", methods=["POST"])
def api_register():
    """Register a new Food Giver or Food Receiver account."""
    data = request.get_json(silent=True) or {}

    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    role = (data.get("role") or "").strip().lower()
    organization_type = (data.get("organization_type") or "").strip()
    organization_name = (data.get("organization_name") or "").strip()
    phone = (data.get("phone") or "").strip()
    address = (data.get("address") or "").strip()

    if not all([full_name, email, password, role, organization_type, phone, address]):
        return jsonify({"error": "All required registration fields must be filled in."}), 400

    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "Please enter a valid email address."}), 400

    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long."}), 400

    if role not in {"giver", "receiver"}:
        return jsonify({"error": "Account role must be either 'giver' or 'receiver'."}), 400

    valid_org_types = GIVER_ORG_TYPES if role == "giver" else RECEIVER_ORG_TYPES
    if organization_type not in valid_org_types:
        return (
            jsonify(
                {
                    "error": (
                        f"Invalid organization type for {role}. "
                        f"Choose one of: {', '.join(valid_org_types)}."
                    )
                }
            ),
            400,
        )

    existing_user = User.query.filter_by(email=email).first()
    if existing_user:
        return jsonify({"error": "An account with this email already exists."}), 409

    user = User(
        full_name=full_name,
        email=email,
        role=role,
        organization_type=organization_type,
        organization_name=organization_name or full_name,
        phone=phone,
        address=address,
    )
    user.set_password(password)

    db.session.add(user)
    db.session.commit()

    session["user_id"] = user.id
    session["user_role"] = user.role

    return jsonify({"message": "Account created successfully.", "user": user.to_private_dict()}), 201


@main_bp.route("/api/auth/login", methods=["POST"])
def api_login():
    """Authenticate an existing user and create a session."""
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        return jsonify({"error": "Invalid email or password."}), 401

    session["user_id"] = user.id
    session["user_role"] = user.role

    return jsonify({"message": "Logged in successfully.", "user": user.to_private_dict()}), 200


@main_bp.route("/api/auth/logout", methods=["POST"])
def api_logout():
    """Clear the active user session."""
    session.clear()
    return jsonify({"message": "Logged out successfully."}), 200


@main_bp.route("/api/auth/me", methods=["GET"])
@login_required
def api_me(user):
    """Return the currently logged-in user's profile."""
    return jsonify({"user": user.to_private_dict()}), 200


# ---------------------------------------------------------------------------
# Food Listings & Claiming API
# ---------------------------------------------------------------------------


@main_bp.route("/api/listings", methods=["GET"])
def api_list_available_food():
    """
    Return currently available, unexpired food listings with optional filters.

    Private contact information is NEVER returned by this endpoint.
    """
    sync_expired_listings()
    now = utc_now()

    query = FoodListing.query.filter(
        FoodListing.status == "available",
        FoodListing.pickup_deadline > now,
    )

    search_q = (request.args.get("q") or request.args.get("search") or "").strip()
    if search_q:
        pattern = f"%{search_q}%"
        query = query.filter(
            or_(
                FoodListing.food_name.ilike(pattern),
                FoodListing.description.ilike(pattern),
            )
        )

    location = (request.args.get("location") or "").strip()
    if location:
        query = query.filter(FoodListing.pickup_location.ilike(f"%{location}%"))

    category = (request.args.get("category") or "").strip()
    if category and category.lower() != "all":
        query = query.filter(FoodListing.category == category)

    dietary_type = (
        request.args.get("dietary_type") or request.args.get("food_type") or ""
    ).strip().lower()
    if dietary_type in {"veg", "non-veg"}:
        query = query.filter(FoodListing.dietary_type == dietary_type)

    pricing_type = (request.args.get("pricing_type") or "").strip().lower()
    if pricing_type in {"free", "low-price"}:
        query = query.filter(FoodListing.pricing_type == pricing_type)

    min_meals_raw = request.args.get("min_meals") or request.args.get("min_quantity")
    if min_meals_raw:
        try:
            min_meals = int(min_meals_raw)
            if min_meals > 0:
                query = query.filter(FoodListing.meals_count >= min_meals)
        except ValueError:
            return jsonify({"error": "min_meals must be a valid integer."}), 400

    listings = query.order_by(FoodListing.pickup_deadline.asc()).all()
    return jsonify(
        {
            "listings": [
                item.to_dict(include_private_contact=False, include_claim=False)
                for item in listings
            ],
            "count": len(listings),
        }
    ), 200


@main_bp.route("/api/listings", methods=["POST"])
@role_required("giver")
def api_create_listing(user):
    """Create a new surplus food listing (Food Givers only)."""
    data = request.form if request.form else (request.get_json(silent=True) or {})

    food_name = (data.get("food_name") or "").strip()
    description = (data.get("description") or "").strip()
    category = (data.get("category") or "").strip()
    dietary_type = (data.get("dietary_type") or "").strip().lower()
    quantity = (data.get("quantity") or "").strip()
    meals_count_raw = data.get("meals_count")
    cooked_at = parse_iso_datetime(data.get("cooked_at"))
    pickup_deadline = parse_iso_datetime(data.get("pickup_deadline"))
    pickup_location = (data.get("pickup_location") or "").strip()
    pricing_type = (data.get("pricing_type") or "free").strip().lower()
    price_raw = data.get("price", 0)
    contact_name = (data.get("contact_name") or user.full_name).strip()
    contact_phone = (data.get("contact_phone") or user.phone).strip()
    contact_details = (data.get("contact_details") or "").strip()
    safety_confirmed = parse_bool(data.get("safety_confirmed"))

    if not safety_confirmed:
        return (
            jsonify(
                {
                    "error": (
                        "Safety confirmation required: please confirm that the food "
                        "has been stored safely and is suitable for donation."
                    )
                }
            ),
            400,
        )

    if not all(
        [food_name, description, category, dietary_type, quantity, pickup_location, contact_name, contact_phone]
    ):
        return jsonify({"error": "Please fill in all required food listing fields."}), 400

    if category not in FOOD_CATEGORIES:
        return (
            jsonify({"error": f"Invalid category. Choose one of: {', '.join(FOOD_CATEGORIES)}."}),
            400,
        )

    if dietary_type not in {"veg", "non-veg"}:
        return jsonify({"error": "dietary_type must be 'veg' or 'non-veg'."}), 400

    try:
        meals_count = int(meals_count_raw)
        if meals_count <= 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"error": "Number of meals must be a positive whole number."}), 400

    if not cooked_at or not pickup_deadline:
        return jsonify({"error": "Valid cooking time and pickup deadline are required."}), 400

    now = utc_now()
    if pickup_deadline <= now:
        return jsonify({"error": "Pickup deadline must be in the future."}), 400

    if pickup_deadline < cooked_at:
        return jsonify({"error": "Pickup deadline cannot be earlier than cooking time."}), 400

    if pricing_type not in {"free", "low-price"}:
        return jsonify({"error": "pricing_type must be 'free' or 'low-price'."}), 400

    try:
        price = float(price_raw or 0.0)
    except (TypeError, ValueError):
        return jsonify({"error": "Price must be a valid number."}), 400

    if pricing_type == "free":
        price = 0.0
    elif price <= 0:
        return jsonify({"error": "Low-price listings must specify a price greater than 0."}), 400

    image_filename = None
    if "image" in request.files and request.files["image"].filename:
        image_filename, img_error = validate_and_save_image(request.files["image"])
        if img_error:
            return jsonify({"error": img_error}), 400

    listing = FoodListing(
        giver_id=user.id,
        food_name=food_name,
        description=description,
        category=category,
        dietary_type=dietary_type,
        quantity=quantity,
        meals_count=meals_count,
        image_filename=image_filename,
        cooked_at=cooked_at,
        pickup_deadline=pickup_deadline,
        pickup_location=pickup_location,
        pricing_type=pricing_type,
        price=price,
        contact_name=contact_name,
        contact_phone=contact_phone,
        contact_details=contact_details,
        safety_confirmed=True,
        status="available",
    )

    db.session.add(listing)
    db.session.commit()

    LISTINGS_CREATED_TOTAL.labels(category=category, pricing_type=pricing_type).inc()

    return (
        jsonify(
            {
                "message": "Surplus food listing posted successfully.",
                "listing": listing.to_dict(include_private_contact=True, include_claim=False),
            }
        ),
        201,
    )


@main_bp.route("/api/listings/mine", methods=["GET"])
@role_required("giver")
def api_giver_listings(user):
    """Return all listings posted by the current Food Giver, including claim status and claimant info."""
    sync_expired_listings()
    listings = (
        FoodListing.query.filter_by(giver_id=user.id)
        .order_by(FoodListing.created_at.desc())
        .all()
    )
    return jsonify(
        {
            "listings": [
                item.to_dict(include_private_contact=True, include_claim=True)
                for item in listings
            ]
        }
    ), 200


@main_bp.route("/api/listings/<int:listing_id>", methods=["GET"])
def api_get_listing(listing_id):
    """
    Return details for a single food listing.

    Private contact information is revealed ONLY to the owning giver or the successful claimant.
    """
    sync_expired_listings()
    listing = db.session.get(FoodListing, listing_id)
    if not listing:
        return jsonify({"error": "Food listing not found."}), 404

    user = get_current_user()
    is_owner = bool(user and user.id == listing.giver_id)
    is_claimant = bool(user and listing.claim and listing.claim.receiver_id == user.id)
    can_view_private = is_owner or is_claimant

    return jsonify(
        {
            "listing": listing.to_dict(
                include_private_contact=can_view_private,
                include_claim=can_view_private,
            )
        }
    ), 200


@main_bp.route("/api/listings/<int:listing_id>", methods=["DELETE"])
@role_required("giver")
def api_delete_listing(user, listing_id):
    """Allow a giver to delete an unclaimed or expired listing they created."""
    sync_expired_listings()
    listing = db.session.get(FoodListing, listing_id)
    if not listing:
        return jsonify({"error": "Food listing not found."}), 404
    if listing.giver_id != user.id:
        return jsonify({"error": "You can only delete your own listings."}), 403
    if listing.status in {"claimed", "completed"}:
        return jsonify({"error": "Cannot delete a listing that has already been claimed."}), 400

    image_filename = listing.image_filename
    db.session.delete(listing)
    db.session.commit()

    if image_filename:
        image_path = os.path.join(current_app.config["UPLOAD_FOLDER"], image_filename)
        if os.path.exists(image_path):
            os.remove(image_path)

    return jsonify({"message": "Food listing deleted."}), 200


@main_bp.route("/api/listings/<int:listing_id>/claim", methods=["POST"])
@role_required("receiver")
def api_claim_listing(user, listing_id):
    """
    Claim an available food listing inside an atomic database transaction.

    Prevents:
    - Duplicate claims by concurrent receivers (atomic conditional UPDATE + unique constraint).
    - Claiming expired food.
    """
    data = request.get_json(silent=True) or {}
    notes = (data.get("notes") or "").strip()[:255]
    now = utc_now()

    listing = db.session.get(FoodListing, listing_id)
    if not listing:
        return jsonify({"error": "Food listing not found."}), 404

    if listing.pickup_deadline <= now or listing.status == "expired":
        if listing.status == "available":
            listing.status = "expired"
            db.session.commit()
        return jsonify({"error": "This food listing has expired and cannot be claimed."}), 400

    if listing.status != "available":
        return jsonify({"error": "This food listing has already been claimed."}), 409

    try:
        # Atomic conditional update ensures only one concurrent transaction wins the row
        updated_rows = (
            FoodListing.query.filter(
                FoodListing.id == listing_id,
                FoodListing.status == "available",
                FoodListing.pickup_deadline > now,
            ).update({"status": "claimed"}, synchronize_session=False)
        )

        if updated_rows == 0:
            db.session.rollback()
            refreshed = db.session.get(FoodListing, listing_id)
            if refreshed and refreshed.pickup_deadline <= now:
                return jsonify({"error": "This food listing has expired and cannot be claimed."}), 400
            return jsonify({"error": "This food listing has already been claimed."}), 409

        claim = FoodClaim(
            listing_id=listing_id,
            receiver_id=user.id,
            notes=notes,
            status="claimed",
        )
        db.session.add(claim)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "This food listing has already been claimed."}), 409

    CLAIMS_TOTAL.inc()
    db.session.expire_all()
    claimed_listing = db.session.get(FoodListing, listing_id)

    return (
        jsonify(
            {
                "message": "Food claimed successfully! Giver contact details are now unlocked.",
                "listing": claimed_listing.to_dict(
                    include_private_contact=True,
                    include_claim=True,
                ),
            }
        ),
        200,
    )


@main_bp.route("/api/claims/mine", methods=["GET"])
@role_required("receiver")
def api_receiver_claims(user):
    """Return all food listings claimed by the current receiver, with giver contact details."""
    claims = (
        FoodClaim.query.filter_by(receiver_id=user.id)
        .order_by(FoodClaim.claimed_at.desc())
        .all()
    )
    results = []
    for claim in claims:
        if claim.listing:
            results.append(
                claim.listing.to_dict(include_private_contact=True, include_claim=True)
            )
    return jsonify({"claims": results}), 200


@main_bp.route("/api/listings/<int:listing_id>/complete", methods=["POST"])
@role_required("giver")
def api_complete_pickup(user, listing_id):
    """Allow the Food Giver to confirm that a claimed food pickup was completed."""
    listing = db.session.get(FoodListing, listing_id)
    if not listing:
        return jsonify({"error": "Food listing not found."}), 404

    if listing.giver_id != user.id:
        return jsonify({"error": "Only the food giver who posted this listing can confirm pickup."}), 403

    if listing.status == "completed":
        return jsonify({"error": "Pickup has already been confirmed for this listing."}), 400

    if listing.status != "claimed" or not listing.claim:
        return jsonify({"error": "Only claimed listings can be marked as picked up."}), 400

    now = utc_now()
    listing.status = "completed"
    listing.claim.status = "completed"
    listing.claim.completed_at = now

    history = DonationHistory(
        listing_id=listing.id,
        giver_id=listing.giver_id,
        receiver_id=listing.claim.receiver_id,
        food_name=listing.food_name,
        category=listing.category,
        meals_count=listing.meals_count,
        pricing_type=listing.pricing_type,
        completed_at=now,
    )
    db.session.add(history)
    db.session.commit()

    PICKUPS_COMPLETED_TOTAL.inc()

    return (
        jsonify(
            {
                "message": "Pickup confirmed! Thank you for preventing food waste.",
                "listing": listing.to_dict(include_private_contact=True, include_claim=True),
                "history": history.to_dict(),
            }
        ),
        200,
    )


# ---------------------------------------------------------------------------
# Analytics & Donation History API
# ---------------------------------------------------------------------------


@main_bp.route("/api/analytics", methods=["GET"])
def api_analytics():
    """Return platform-wide food donation metrics and category breakdown."""
    sync_expired_listings()

    total_food_listings = FoodListing.query.count()
    active_donations = FoodListing.query.filter_by(status="available").count()
    claimed_donations = FoodListing.query.filter_by(status="claimed").count()
    completed_donations = FoodListing.query.filter_by(status="completed").count()
    expired_listings = FoodListing.query.filter_by(status="expired").count()

    total_meals_donated = (
        db.session.query(func.coalesce(func.sum(FoodListing.meals_count), 0))
        .filter(FoodListing.status.in_(["available", "claimed", "completed"]))
        .scalar()
    )
    total_meals_claimed = (
        db.session.query(func.coalesce(func.sum(FoodListing.meals_count), 0))
        .filter(FoodListing.status.in_(["claimed", "completed"]))
        .scalar()
    )
    total_meals_completed = (
        db.session.query(func.coalesce(func.sum(FoodListing.meals_count), 0))
        .filter(FoodListing.status == "completed")
        .scalar()
    )

    category_rows = (
        db.session.query(
            FoodListing.category,
            func.count(FoodListing.id),
            func.coalesce(func.sum(FoodListing.meals_count), 0),
        )
        .group_by(FoodListing.category)
        .all()
    )
    category_map = {
        cat: {"listings_count": count, "meals_count": int(meals)}
        for cat, count, meals in category_rows
    }

    donations_by_category = [
        {
            "category": cat,
            "listings_count": category_map.get(cat, {}).get("listings_count", 0),
            "meals_count": category_map.get(cat, {}).get("meals_count", 0),
        }
        for cat in FOOD_CATEGORIES
    ]

    payload = {
        "total_meals_donated": int(total_meals_donated or 0),
        "total_meals_claimed": int(total_meals_claimed or 0),
        "total_meals_completed": int(total_meals_completed or 0),
        "total_food_listings": total_food_listings,
        "active_donations": active_donations,
        "claimed_donations": claimed_donations,
        "completed_donations": completed_donations,
        "expired_listings": expired_listings,
        "donations_by_category": donations_by_category,
    }

    user = get_current_user()
    if user:
        if user.role == "giver":
            my_listings = FoodListing.query.filter_by(giver_id=user.id).all()
            payload["my_stats"] = {
                "role": "giver",
                "listings_posted": len(my_listings),
                "active_listings": sum(1 for item in my_listings if item.effective_status == "available"),
                "meals_offered": sum(item.meals_count for item in my_listings),
                "pickups_completed": sum(
                    1 for item in my_listings if item.effective_status == "completed"
                ),
            }
        else:
            my_claims = FoodClaim.query.filter_by(receiver_id=user.id).all()
            payload["my_stats"] = {
                "role": "receiver",
                "claims_made": len(my_claims),
                "meals_claimed": sum(
                    claim.listing.meals_count for claim in my_claims if claim.listing
                ),
                "pickups_completed": sum(1 for claim in my_claims if claim.status == "completed"),
            }

    return jsonify(payload), 200


@main_bp.route("/api/history", methods=["GET"])
def api_donation_history():
    """Return recent completed food donation handoffs."""
    history_items = (
        DonationHistory.query.order_by(DonationHistory.completed_at.desc())
        .limit(25)
        .all()
    )
    return jsonify({"history": [entry.to_dict() for entry in history_items]}), 200
