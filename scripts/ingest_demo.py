"""Idempotent demo workspace & sample document ingestion script."""

import asyncio
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from fastapi import BackgroundTasks  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.database.connection import Base, SessionLocal, engine  # noqa: E402
from app.database.repositories.user_repo import UserRepository  # noqa: E402
from app.database.repositories.workspace_repo import WorkspaceRepository  # noqa: E402
from app.ingestion.embeddings import get_embedding_provider  # noqa: E402
from app.services.document_service import DocumentService  # noqa: E402
from scripts.generate_sample_docs import generate_all_sample_documents  # noqa: E402


class _LocalUploadFile:
    def __init__(self, path: Path) -> None:
        self.filename = path.name
        self.content_type = "application/pdf"
        self._path = path

    async def read(self) -> bytes:
        return self._path.read_bytes()


async def seed_demo_workspace() -> tuple[str, str]:
    """Ensure demo user, demo workspace, and ingested sample PDFs exist."""
    settings = get_settings()
    settings.ensure_local_dirs()
    Base.metadata.create_all(bind=engine)

    pdf_paths = generate_all_sample_documents()
    db = SessionLocal()
    try:
        user_repo = UserRepository(db)
        user = user_repo.get_by_email("demo@nexus.ai")
        if user is None:
            user = user_repo.create(
                email="demo@nexus.ai",
                hashed_password=hash_password("DemoNexus2027!"),
                full_name="NEXUS Demo Researcher",
            )

        ws_repo = WorkspaceRepository(db)
        workspaces, _ = ws_repo.list_for_user(user.id)
        ws = next((w for w in workspaces if w.name == "NEXUS Demo Research"), None)
        if ws is None:
            ws = ws_repo.create(
                owner_id=user.id,
                name="NEXUS Demo Research",
                description="Reproducible sample workspace for NEXUS AI demos and benchmarks",
            )

        embedder = get_embedding_provider()
        doc_service = DocumentService(db=db, embedder=embedder)
        existing_docs, _ = doc_service.list_documents(ws.id, user)
        existing_names = {d.original_filename for d in existing_docs}

        to_upload = [_LocalUploadFile(p) for p in pdf_paths if p.name not in existing_names]
        if to_upload:
            await doc_service.upload_documents(
                workspace_id=ws.id,
                user=user,
                files=to_upload,  # type: ignore[arg-type]
                background_tasks=BackgroundTasks(),
                process_sync=True,
            )
            print(f"Ingested {len(to_upload)} sample PDFs into workspace '{ws.name}'.")
        else:
            print(f"Demo workspace '{ws.name}' already contains all {len(pdf_paths)} sample PDFs.")

        return user.id, ws.id
    finally:
        db.close()


if __name__ == "__main__":
    uid, wid = asyncio.run(seed_demo_workspace())
    print(f"Demo User ID: {uid}")
    print(f"Demo Workspace ID: {wid}")
