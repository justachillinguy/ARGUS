"""Transactional guest workspace summary, conversion, deletion, and retention cleanup."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import ensure_utc, revoke_user_sessions, utcnow
from app.models import (
    AITaskPrompt,
    AnalystAnnotation,
    AuditLog,
    ChangeEvent,
    CollectionMember,
    Contradiction,
    Entity,
    EntityResolution,
    Evidence,
    ExtractedAttribute,
    GoogleOAuthState,
    Hypothesis,
    IntelligenceRecord,
    Investigation,
    InvestigationCollection,
    InvestigationEvent,
    InvestigationSnapshot,
    InvestigationSummary,
    EmbeddedCaseJob, InvestigationTask,
    ModuleRun,
    MonitoringSchedule,
    ProviderScoutCandidate,
    Relationship,
    SavedSearch,
    SearchFabricRun,
    UploadedMedia,
    User,
    InvestigationTarget,
)
from app.services.targets import UPLOADS_DIR


class GuestConversionError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def guest_workspace_summary(db: Session, guest_user: User) -> dict[str, Any]:
    inv_ids = [
        row[0]
        for row in db.query(Investigation.id).filter(Investigation.owner_id == guest_user.id).all()
    ]
    if inv_ids:
        entities_count = db.query(Entity).filter(Entity.investigation_id.in_(inv_ids)).count()
        evidence_count = db.query(Evidence).filter(Evidence.investigation_id.in_(inv_ids)).count()
        relationships_count = db.query(Relationship).filter(Relationship.investigation_id.in_(inv_ids)).count()
    else:
        entities_count = 0
        evidence_count = 0
        relationships_count = 0

    attachments_count = db.query(UploadedMedia).filter(UploadedMedia.owner_id == guest_user.id).count()
    annotations_count = db.query(AnalystAnnotation).filter(AnalystAnnotation.owner_id == guest_user.id).count()
    collections_count = db.query(InvestigationCollection).filter(InvestigationCollection.owner_id == guest_user.id).count()
    saved_searches_count = db.query(SavedSearch).filter(SavedSearch.owner_id == guest_user.id).count()
    intel_records_count = db.query(IntelligenceRecord).filter(IntelligenceRecord.owner_id == guest_user.id).count()
    search_runs_count = db.query(SearchFabricRun).filter(SearchFabricRun.owner_id == guest_user.id).count()

    expires_at = ensure_utc(guest_user.guest_expires_at)
    now = utcnow()
    days_remaining = None
    if expires_at is not None:
        seconds_left = max(0.0, (expires_at - now).total_seconds())
        days_remaining = round(seconds_left / 86400.0, 2)

    return {
        "guest_user_id": guest_user.id,
        "investigations_count": len(inv_ids),
        "entities_count": entities_count,
        "evidence_count": evidence_count,
        "relationships_count": relationships_count,
        "attachments_count": attachments_count,
        "annotations_count": annotations_count,
        "collections_count": collections_count,
        "saved_searches_count": saved_searches_count,
        "intelligence_records_count": intel_records_count,
        "search_fabric_runs_count": search_runs_count,
        "has_data": any([
            len(inv_ids),
            attachments_count,
            annotations_count,
            collections_count,
            saved_searches_count,
            intel_records_count,
            search_runs_count,
        ]),
        "guest_expires_at": expires_at.isoformat() if expires_at else None,
        "days_remaining": days_remaining,
        "created_at": guest_user.created_at.isoformat() if guest_user.created_at else None,
    }


def transfer_guest_workspace(db: Session, guest_user: User, dest_user: User) -> dict[str, Any]:
    """Atomically claim a guest account and move all owned records to dest_user inside the caller's DB transaction."""
    if not guest_user.is_guest or guest_user.role != "guest":
        raise GuestConversionError("Only an active guest session can be converted", status_code=403)
    if dest_user.is_guest or dest_user.role == "guest":
        raise GuestConversionError("Cannot transfer a guest workspace into another guest session", status_code=400)
    if not dest_user.is_active:
        raise GuestConversionError("Destination account is disabled", status_code=403)
    if guest_user.id == dest_user.id:
        raise GuestConversionError("Guest and destination accounts cannot be identical", status_code=400)

    exp = ensure_utc(guest_user.guest_expires_at)
    if exp is not None and exp < utcnow():
        raise GuestConversionError("Guest workspace has expired and can no longer be transferred", status_code=401)

    summary = guest_workspace_summary(db, guest_user)

    # Atomic single-claim guard: prevents concurrent conversion races from
    # transferring or reviving the same guest workspace twice.
    claimed = (
        db.query(User)
        .filter(User.id == guest_user.id, User.is_guest.is_(True), User.is_active.is_(True))
        .update({"is_active": False, "auth_token_version": User.auth_token_version + 1}, synchronize_session=False)
    )
    if claimed == 0:
        raise GuestConversionError("Guest workspace has already been converted or is unavailable", status_code=409)

    guest_id = guest_user.id
    dest_id = dest_user.id

    db.query(Investigation).filter(Investigation.owner_id == guest_id).update(
        {"owner_id": dest_id}, synchronize_session=False
    )
    db.query(UploadedMedia).filter(UploadedMedia.owner_id == guest_id).update(
        {"owner_id": dest_id}, synchronize_session=False
    )
    db.query(AnalystAnnotation).filter(AnalystAnnotation.owner_id == guest_id).update(
        {"owner_id": dest_id}, synchronize_session=False
    )
    db.query(MonitoringSchedule).filter(MonitoringSchedule.owner_id == guest_id).update(
        {"owner_id": dest_id}, synchronize_session=False
    )
    db.query(InvestigationCollection).filter(InvestigationCollection.owner_id == guest_id).update(
        {"owner_id": dest_id}, synchronize_session=False
    )
    db.query(SearchFabricRun).filter(SearchFabricRun.owner_id == guest_id).update(
        {"owner_id": dest_id}, synchronize_session=False
    )
    db.query(IntelligenceRecord).filter(IntelligenceRecord.owner_id == guest_id).update(
        {"owner_id": dest_id}, synchronize_session=False
    )
    db.query(EntityResolution).filter(EntityResolution.owner_id == guest_id).update(
        {"owner_id": dest_id}, synchronize_session=False
    )
    db.query(EntityResolution).filter(EntityResolution.decided_by == guest_id).update(
        {"decided_by": dest_id}, synchronize_session=False
    )

    # Deduplicate SavedSearch by (query_text, filters_json) to avoid redundant clutter
    existing_saved = {
        (row.query_text, row.filters_json)
        for row in db.query(SavedSearch).filter(SavedSearch.owner_id == dest_id).all()
    }
    for saved in db.query(SavedSearch).filter(SavedSearch.owner_id == guest_id).all():
        if (saved.query_text, saved.filters_json) in existing_saved:
            db.delete(saved)
        else:
            saved.owner_id = dest_id

    # Deduplicate ProviderScoutCandidate on unique constraint (owner_id, source, candidate_key)
    existing_candidates = {
        (row.source, row.candidate_key)
        for row in db.query(ProviderScoutCandidate).filter(ProviderScoutCandidate.owner_id == dest_id).all()
    }
    for cand in db.query(ProviderScoutCandidate).filter(ProviderScoutCandidate.owner_id == guest_id).all():
        if (cand.source, cand.candidate_key) in existing_candidates:
            db.delete(cand)
        else:
            cand.owner_id = dest_id

    db.query(GoogleOAuthState).filter(GoogleOAuthState.owner_id == guest_id).delete(synchronize_session=False)
    revoke_user_sessions(db, guest_id, reason="guest_converted")
    db.flush()

    return {
        "converted": True,
        "guest_user_id": guest_id,
        "destination_user_id": dest_id,
        "investigations": summary["investigations_count"],
        "entities": summary["entities_count"],
        "evidence": summary["evidence_count"],
        "relationships": summary["relationships_count"],
        "attachments": summary["attachments_count"],
        "annotations": summary["annotations_count"],
        "collections": summary["collections_count"],
        "saved_searches": summary["saved_searches_count"],
    }


def delete_guest_workspace(db: Session, guest_user: User) -> dict[str, Any]:
    """Delete a guest workspace, its investigations, child records, and owned media files."""
    if not guest_user.is_guest:
        raise GuestConversionError("Only guest workspaces can be deleted through this operation", status_code=403)

    guest_id = guest_user.id
    inv_ids = [row[0] for row in db.query(Investigation.id).filter(Investigation.owner_id == guest_id).all()]
    media_rows = db.query(UploadedMedia).filter(UploadedMedia.owner_id == guest_id).all()
    media_files = [row.filename for row in media_rows]

    if inv_ids:
        db.query(EntityResolution).filter(
            (EntityResolution.investigation_id.in_(inv_ids))
            | (EntityResolution.target_investigation_id.in_(inv_ids))
        ).delete(synchronize_session=False)
        for model in (
            ExtractedAttribute,
            IntelligenceRecord,
            AITaskPrompt,
            AnalystAnnotation,
            ChangeEvent,
            InvestigationSnapshot,
            Contradiction,
            Hypothesis,
            CollectionMember,
            MonitoringSchedule,
            InvestigationSummary,
            EmbeddedCaseJob, InvestigationTask,
            InvestigationEvent,
            ModuleRun,
            Evidence,
            Relationship,
            Entity,
            InvestigationTarget,
        ):
            db.query(model).filter(model.investigation_id.in_(inv_ids)).delete(synchronize_session=False)
        db.query(Investigation).filter(Investigation.id.in_(inv_ids)).delete(synchronize_session=False)

    col_ids = [row[0] for row in db.query(InvestigationCollection.id).filter(InvestigationCollection.owner_id == guest_id).all()]
    if col_ids:
        db.query(CollectionMember).filter(CollectionMember.collection_id.in_(col_ids)).delete(synchronize_session=False)
        db.query(InvestigationCollection).filter(InvestigationCollection.id.in_(col_ids)).delete(synchronize_session=False)

    for model in (
        AnalystAnnotation,
        SavedSearch,
        SearchFabricRun,
        ProviderScoutCandidate,
        IntelligenceRecord,
        UploadedMedia,
        GoogleOAuthState,
    ):
        db.query(model).filter(model.owner_id == guest_id).delete(synchronize_session=False)

    revoke_user_sessions(db, guest_id, reason="guest_deleted")
    db.query(AuditLog).filter(AuditLog.user_id == guest_id).update({"user_id": None}, synchronize_session=False)
    db.query(User).filter(User.id == guest_id).delete(synchronize_session=False)
    db.commit()

    removed_files = 0
    for filename in media_files:
        # Only unlink if no remaining UploadedMedia record points to this filename
        still_referenced = db.query(UploadedMedia.id).filter_by(filename=filename).first()
        if still_referenced:
            continue
        path = (UPLOADS_DIR / filename).resolve()
        if path.parent == UPLOADS_DIR.resolve() and path.is_file():
            try:
                path.unlink(missing_ok=True)
                removed_files += 1
            except OSError:
                pass

    return {
        "deleted": True,
        "guest_user_id": guest_id,
        "deleted_investigations": len(inv_ids),
        "deleted_media_files": removed_files,
    }


def cleanup_expired_guests(db: Session) -> dict[str, int]:
    """Purge expired unconverted guest workspaces and stale converted guest shells."""
    now = utcnow()
    expired_guests = (
        db.query(User)
        .filter(User.is_guest.is_(True), User.guest_expires_at.is_not(None))
        .all()
    )
    purged_workspaces = 0
    deleted_investigations = 0
    deleted_files = 0
    for guest in expired_guests:
        exp = ensure_utc(guest.guest_expires_at)
        if exp is not None and exp < now:
            res = delete_guest_workspace(db, guest)
            purged_workspaces += 1
            deleted_investigations += res["deleted_investigations"]
            deleted_files += res["deleted_media_files"]

    return {
        "purged_workspaces": purged_workspaces,
        "deleted_investigations": deleted_investigations,
        "deleted_media_files": deleted_files,
    }
