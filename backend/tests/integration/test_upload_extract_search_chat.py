"""Integration happy path: upload -> extract -> search -> chat."""

import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.orm import Session

from app.api.v1.endpoints import documents as documents_endpoint
from app.api.v1.endpoints import search as search_endpoint
from app.core.database import sync_engine
from app.main import app
from app.models.chunk import DocumentChunk
from app.models.contract import Contract
from app.models.document import ContractDocument


@pytest_asyncio.fixture
async def client():
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


def _fake_process_document(document_id: str, tenant_id: str):
    with Session(sync_engine) as db:
        doc = (
            db.query(ContractDocument)
            .filter(ContractDocument.id == document_id, ContractDocument.tenant_id == tenant_id)
            .first()
        )
        if not doc:
            return

        contract = Contract(
            tenant_id=tenant_id,
            title=f"Contract for {doc.filename}",
            contract_type="MSA",
            status="active",
            party_a="Acme Corp",
            party_b="Beta LLC",
            payment_terms="Net 30",
        )
        db.add(contract)
        db.flush()

        doc.contract_id = contract.id
        doc.processing_status = "completed"
        doc.document_type = "MSA"
        doc.text_content = "Payment terms are Net 30 days from invoice."

        db.add(
            DocumentChunk(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                document_id=doc.id,
                contract_id=contract.id,
                chunk_index=0,
                content=doc.text_content,
                page_number=1,
                char_offset_start=0,
                char_offset_end=len(doc.text_content),
                token_count=8,
            )
        )
        db.commit()


@pytest.mark.asyncio
async def test_upload_extract_search_chat_happy_path(client: AsyncClient, monkeypatch):
    signup = await client.post(
        "/api/v1/auth/signup",
        json={
            "email": "pipeline@example.com",
            "password": "StrongPass123!@#",
            "full_name": "Pipeline User",
            "organization_name": "Pipeline Org",
        },
    )
    assert signup.status_code == 201
    token = signup.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setattr(documents_endpoint, "ensure_bucket_exists", lambda: None)
    monkeypatch.setattr(documents_endpoint, "upload_file", lambda *args, **kwargs: None)
    monkeypatch.setattr(documents_endpoint, "process_document", _fake_process_document)
    monkeypatch.setattr(documents_endpoint.settings, "INGESTION_MODE", "inline")

    files = {
        "files": ("sample.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF", "application/pdf")
    }
    upload = await client.post("/api/v1/documents/upload", files=files, headers=headers)
    assert upload.status_code == 200
    body = upload.json()
    assert body["uploaded"] == 1
    document_id = body["documents"][0]["document_id"]

    process = await client.post("/api/v1/documents/process-next", headers=headers)
    assert process.status_code == 200
    assert process.json().get("status") in {"processed", "busy", "idle", "managed_by_worker"}

    with Session(sync_engine) as db:
        doc = db.query(ContractDocument).filter(ContractDocument.id == document_id).first()
        assert doc is not None
        assert doc.contract_id is not None
        contract_id = doc.contract_id

    async def _fake_search(**kwargs):
        return [
            {
                "chunk_id": "chunk-1",
                "document_id": document_id,
                "contract_id": contract_id,
                "document_title": "sample.pdf",
                "contract_type": "MSA",
                "status": "active",
                "content": "Payment terms are Net 30 days from invoice.",
                "page_number": 1,
                "score": 0.94,
            }
        ]

    async def _fake_chat(**kwargs):
        return {
            "answer": "Payment terms are Net 30 days. [Doc: sample.pdf, Page: 1]",
            "citations": [
                {
                    "document_id": document_id,
                    "document_title": "sample.pdf",
                    "page_number": 1,
                    "snippet": "Payment terms are Net 30 days from invoice.",
                    "confidence": 0.94,
                }
            ],
            "retrieval_confidence": 0.94,
            "model_used": "mock-v1",
        }

    monkeypatch.setattr(search_endpoint, "hybrid_search", _fake_search)
    monkeypatch.setattr(search_endpoint, "chat_with_contracts", _fake_chat)

    search = await client.post(
        "/api/v1/search",
        json={"query": "payment terms", "search_type": "hybrid"},
        headers=headers,
    )
    assert search.status_code == 200
    assert search.json()["total"] == 1

    chat = await client.post(
        "/api/v1/chat",
        json={"message": "What are payment terms?"},
        headers=headers,
    )
    assert chat.status_code == 200
    chat_body = chat.json()
    assert "Net 30" in chat_body["answer"]
    assert len(chat_body["citations"]) == 1
