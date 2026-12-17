"""Resolution SQLAlchemy model storing engineer-verified incident fixes."""

from app.extensions import db
from app.models.incident import _format_dt, utc_now


class Resolution(db.Model):
    """Represents a verified resolution recorded for an Incident."""

    __tablename__ = "resolutions"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    incident_id = db.Column(
        db.Integer,
        db.ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    confirmed_root_cause = db.Column(db.Text, nullable=False)
    fix_applied = db.Column(db.Text, nullable=False)
    prevention_notes = db.Column(db.Text, nullable=True)
    verified_by = db.Column(db.String(100), nullable=False, default="engineer")
    stored_in_hindsight = db.Column(db.Boolean, nullable=False, default=False)
    hypothesis_accurate = db.Column(db.Boolean, nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    incident = db.relationship("Incident", back_populates="resolutions")

    def to_dict(self) -> dict:
        """Serialize Resolution to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "incident_id": self.incident_id,
            "confirmed_root_cause": self.confirmed_root_cause,
            "fix_applied": self.fix_applied,
            "prevention_notes": self.prevention_notes,
            "verified_by": self.verified_by,
            "stored_in_hindsight": self.stored_in_hindsight,
            "hypothesis_accurate": self.hypothesis_accurate,
            "created_at": _format_dt(self.created_at),
        }
