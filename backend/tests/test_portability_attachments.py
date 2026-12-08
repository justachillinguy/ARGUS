from __future__ import annotations

import json
import os
import uuid
from io import BytesIO

from PIL import Image
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models import Entity, Investigation, UploadedMedia, User
from app.services import portability


def test_attachment_round_trip_rehomes_image_and_preserves_reference(tmp_path, monkeypatch):
    monkeypatch.setattr(portability, "UPLOADS_DIR", tmp_path)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        with Session() as db:
            user = User(email="portable@example.org", password_hash="unused")
            db.add(user)
            db.flush()
            original_name = f"{uuid.uuid4().hex}.png"
            image_path = tmp_path / original_name
            image_bytes = BytesIO()
            Image.new("RGB", (16, 12), (120, 20, 30)).save(image_bytes, format="PNG")
            image_path.write_bytes(image_bytes.getvalue())
            inv = Investigation(
                public_id=str(uuid.uuid4()), owner_id=user.id, title="Image case", target=f"upload://{original_name}",
                target_type="image", status="completed",
            )
            db.add(inv)
            db.flush()
            db.add(Entity(
                investigation_id=inv.id, entity_type="image", value=f"upload://{original_name}",
                normalized_value=f"upload://{original_name}", label="Evidence image", data_json=json.dumps({"preview": f"upload://{original_name}"}),
            ))
            db.commit()

            exported = portability.export_investigations_bundle(db, user.id, investigation_id=inv.id)
            assert len(exported["attachments"]) == 1
            assert exported["attachments"][0]["filename"] == original_name
            assert exported["attachments"][0]["sha256"]

            tampered = json.loads(json.dumps(exported))
            tampered["attachments"][0]["data_base64"] = "AAAA"
            with pytest.raises(ValueError, match="integrity"):
                portability.import_investigations_bundle(db, user.id, tampered)
            assert db.query(Investigation).count() == 1

            imported = portability.import_investigations_bundle(db, user.id, exported)
            new_inv_id = imported["investigations"][0]["id"]
            new_inv = db.query(Investigation).filter_by(id=new_inv_id).one()
            new_entity = db.query(Entity).filter_by(investigation_id=new_inv_id).one()
            assert new_inv.target.startswith("upload://")
            new_name = new_inv.target.removeprefix("upload://")
            assert new_name != original_name
            assert new_entity.value == new_inv.target
            assert json.loads(new_entity.data_json)["preview"] == new_inv.target
            assert (tmp_path / new_name).read_bytes() == image_path.read_bytes()
            mode = (tmp_path / new_name).stat().st_mode & 0o777
            if os.name == "nt":
                assert (mode & 0o600) == 0o600
            else:
                assert mode == 0o600
            assert db.query(UploadedMedia).filter_by(filename=new_name, owner_id=user.id).one()
    finally:
        engine.dispose()
