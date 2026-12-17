"""Organization and role-based membership models for multi-tenant isolation."""

import hashlib
import re
from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db
from app.models.incident import _format_dt, utc_now

ALLOWED_ORG_ROLES = ("admin", "engineer", "viewer")
ALLOWED_MEMBERSHIP_STATUSES = ("active", "suspended")

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def build_org_slug(name: str) -> str:
    """Create a URL-safe slug fragment from an organization display name."""
    cleaned = _SLUG_CLEAN_RE.sub("-", (name or "").strip().lower()).strip("-")
    return cleaned[:48] or "org"


def build_isolated_bank_id(slug: str, seed: str = "") -> str:
    """Derive a deterministic, unique Hindsight bank ID isolated to one organization."""
    digest = hashlib.sha256(f"{slug}:{seed}".encode("utf-8")).hexdigest()[:10]
    safe_slug = build_org_slug(slug)[:32]
    return f"incidentmind-org-{safe_slug}-{digest}"


class Organization(db.Model):
    """Represents a tenant organization with isolated operational records and Hindsight bank."""

    __tablename__ = "organizations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False, index=True)
    hindsight_bank_id = db.Column(
        db.String(120), unique=True, nullable=False, index=True
    )
    prevent_self_approval = db.Column(db.Boolean, nullable=False, default=False)
    created_by = db.Column(db.String(128), nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    memberships = db.relationship(
        "OrganizationMembership",
        back_populates="organization",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def to_dict(self, *, role: str | None = None) -> dict:
        data = {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "hindsight_bank_id": self.hindsight_bank_id,
            "prevent_self_approval": bool(self.prevent_self_approval),
            "created_by": self.created_by,
            "created_at": _format_dt(self.created_at),
        }
        if role is not None:
            data["role"] = role
        return data


class OrganizationMembership(db.Model):
    """Maps a Supabase user_id (sub) to an Organization with an RBAC role."""

    __tablename__ = "organization_memberships"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(128), nullable=False, index=True)
    user_email = db.Column(db.String(200), nullable=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role = db.Column(db.String(20), nullable=False, default="viewer")
    status = db.Column(db.String(20), nullable=False, default="active")
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    organization = db.relationship("Organization", back_populates="memberships")

    __table_args__ = (
        UniqueConstraint("user_id", "organization_id", name="uq_org_membership_user_org"),
        CheckConstraint(
            "role IN ('admin', 'engineer', 'viewer')",
            name="ck_org_membership_role",
        ),
        CheckConstraint(
            "status IN ('active', 'suspended')",
            name="ck_org_membership_status",
        ),
        Index("ix_org_membership_org_status", "organization_id", "status"),
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "user_email": self.user_email,
            "organization_id": self.organization_id,
            "role": self.role,
            "status": self.status,
            "created_at": _format_dt(self.created_at),
        }
