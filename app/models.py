"""
SQLAlchemy database models for FoodShare.

Models:
- User: Stores both Food Givers and Food Receivers with hashed passwords.
- FoodListing: Surplus food items posted by Food Givers.
- FoodClaim: One-to-one claim record ensuring a listing can only be claimed once.
- DonationHistory: Completed pickup log used for auditability and impact analytics.
"""

from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()

# Allowed sub-categories for user accounts
GIVER_ORG_TYPES = (
    "Restaurant",
    "Hotel",
    "Marriage Hall",
    "Hostel",
    "Caterer",
    "Event Organiser",
)

RECEIVER_ORG_TYPES = (
    "NGO",
    "Shelter",
    "Individual",
)

FOOD_CATEGORIES = (
    "Cooked Meals",
    "Bakery & Bread",
    "Fruits & Vegetables",
    "Packaged Food",
    "Dairy & Beverages",
    "Sweets & Desserts",
)


def utc_now():
    """Return current UTC time as a naive datetime (consistent across SQLite and PostgreSQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    """Represents either a Food Giver or a Food Receiver account."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # "giver" or "receiver"
    organization_type = db.Column(db.String(50), nullable=False)
    organization_name = db.Column(db.String(150), nullable=True)
    phone = db.Column(db.String(30), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    def set_password(self, raw_password):
        """
        Hash and store the user's password securely using Werkzeug.

        Uses pbkdf2:sha256 for broad compatibility across macOS LibreSSL Python builds
        and Linux OpenSSL Python 3.12 containers.
        """
        self.password_hash = generate_password_hash(raw_password, method="pbkdf2:sha256")

    def check_password(self, raw_password):
        """Verify a plaintext password against the stored hash."""
        return check_password_hash(self.password_hash, raw_password)

    def to_public_dict(self):
        """Return safe non-private profile details shown before a claim."""
        return {
            "id": self.id,
            "full_name": self.full_name,
            "role": self.role,
            "organization_type": self.organization_type,
            "organization_name": self.organization_name or self.full_name,
        }

    def to_private_dict(self):
        """Return full contact details (only shared with the user themselves or after a claim)."""
        data = self.to_public_dict()
        data.update(
            {
                "email": self.email,
                "phone": self.phone,
                "address": self.address,
                "created_at": self.created_at.isoformat() + "Z",
            }
        )
        return data


class FoodListing(db.Model):
    """Represents a surplus food post created by a Food Giver."""

    __tablename__ = "food_listings"

    id = db.Column(db.Integer, primary_key=True)
    giver_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    food_name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(60), nullable=False)
    dietary_type = db.Column(db.String(20), nullable=False)  # "veg" or "non-veg"
    quantity = db.Column(db.String(60), nullable=False)
    meals_count = db.Column(db.Integer, nullable=False)
    image_filename = db.Column(db.String(255), nullable=True)
    cooked_at = db.Column(db.DateTime, nullable=False)
    pickup_deadline = db.Column(db.DateTime, nullable=False, index=True)
    pickup_location = db.Column(db.String(255), nullable=False)
    pricing_type = db.Column(db.String(20), nullable=False, default="free")  # "free" or "low-price"
    price = db.Column(db.Float, nullable=False, default=0.0)

    # Private contact details kept hidden until a receiver successfully claims this listing
    contact_name = db.Column(db.String(120), nullable=False)
    contact_phone = db.Column(db.String(30), nullable=False)
    contact_details = db.Column(db.String(255), nullable=True)

    safety_confirmed = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(20), nullable=False, default="available", index=True)
    # Status values: "available", "claimed", "completed", "expired"
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    giver = db.relationship("User", backref=db.backref("listings", lazy=True))
    claim = db.relationship(
        "FoodClaim",
        uselist=False,
        back_populates="listing",
        cascade="all, delete-orphan",
    )
    history = db.relationship(
        "DonationHistory",
        uselist=False,
        back_populates="listing",
        cascade="all, delete-orphan",
    )

    @property
    def is_expired(self):
        """Return True if the listing is already marked expired or past its pickup deadline."""
        if self.status == "expired":
            return True
        return self.status == "available" and self.pickup_deadline <= utc_now()

    @property
    def effective_status(self):
        """Compute live status so expired items are never reported as available."""
        if self.is_expired:
            return "expired"
        return self.status

    @property
    def image_url(self):
        """Return the public URL path for the listing's food photo."""
        if self.image_filename:
            return f"/uploads/{self.image_filename}"
        return "/static/img/default-food.svg"

    def to_dict(self, include_private_contact=False, include_claim=False):
        """
        Serialize listing to JSON.

        IMPORTANT: Private contact fields (contact_name, contact_phone, contact_details)
        are omitted unless include_private_contact=True (giver or successful claimant).
        """
        data = {
            "id": self.id,
            "giver_id": self.giver_id,
            "giver": self.giver.to_public_dict() if self.giver else None,
            "food_name": self.food_name,
            "description": self.description,
            "category": self.category,
            "dietary_type": self.dietary_type,
            "quantity": self.quantity,
            "meals_count": self.meals_count,
            "image_url": self.image_url,
            "cooked_at": self.cooked_at.isoformat() + "Z",
            "pickup_deadline": self.pickup_deadline.isoformat() + "Z",
            "pickup_location": self.pickup_location,
            "pricing_type": self.pricing_type,
            "price": round(float(self.price or 0.0), 2),
            "safety_confirmed": bool(self.safety_confirmed),
            "status": self.effective_status,
            "created_at": self.created_at.isoformat() + "Z",
        }

        if include_private_contact:
            data["giver_contact"] = {
                "contact_name": self.contact_name,
                "contact_phone": self.contact_phone,
                "contact_details": self.contact_details or "",
                "pickup_address": self.giver.address if self.giver else self.pickup_location,
                "email": self.giver.email if self.giver else "",
            }

        if include_claim and self.claim:
            data["claim"] = self.claim.to_dict(include_receiver_contact=include_private_contact)

        return data


class FoodClaim(db.Model):
    """
    Tracks which Food Receiver claimed a FoodListing.

    The unique constraint on listing_id guarantees at the database level that
    two receivers can never claim the same listing.
    """

    __tablename__ = "food_claims"

    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(
        db.Integer, db.ForeignKey("food_listings.id"), unique=True, nullable=False
    )
    receiver_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    notes = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="claimed")  # "claimed", "completed"
    claimed_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)

    listing = db.relationship("FoodListing", back_populates="claim")
    receiver = db.relationship("User", backref=db.backref("claims", lazy=True))

    def to_dict(self, include_receiver_contact=False):
        """Serialize claim info; optionally include receiver private contact details."""
        data = {
            "id": self.id,
            "listing_id": self.listing_id,
            "receiver_id": self.receiver_id,
            "notes": self.notes or "",
            "status": self.status,
            "claimed_at": self.claimed_at.isoformat() + "Z",
            "completed_at": (self.completed_at.isoformat() + "Z") if self.completed_at else None,
        }
        if self.receiver:
            data["receiver"] = (
                self.receiver.to_private_dict()
                if include_receiver_contact
                else self.receiver.to_public_dict()
            )
        return data


class DonationHistory(db.Model):
    """Permanent record of completed food handoffs for reporting and impact tracking."""

    __tablename__ = "donation_history"

    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(
        db.Integer, db.ForeignKey("food_listings.id"), unique=True, nullable=False
    )
    giver_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    food_name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(60), nullable=False)
    meals_count = db.Column(db.Integer, nullable=False)
    pricing_type = db.Column(db.String(20), nullable=False)
    completed_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    listing = db.relationship("FoodListing", back_populates="history")
    giver = db.relationship("User", foreign_keys=[giver_id])
    receiver = db.relationship("User", foreign_keys=[receiver_id])

    def to_dict(self):
        """Serialize completed donation history entry."""
        return {
            "id": self.id,
            "listing_id": self.listing_id,
            "food_name": self.food_name,
            "category": self.category,
            "meals_count": self.meals_count,
            "pricing_type": self.pricing_type,
            "giver_name": self.giver.organization_name or self.giver.full_name if self.giver else "",
            "receiver_name": (
                self.receiver.organization_name or self.receiver.full_name if self.receiver else ""
            ),
            "completed_at": self.completed_at.isoformat() + "Z",
        }
