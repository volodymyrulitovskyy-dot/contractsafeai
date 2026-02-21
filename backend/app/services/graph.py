"""Contract Graph Engine - relationship visualization and integrity."""

from typing import Optional
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contract import Contract
from app.models.document import ContractDocument


async def get_contract_graph(
    db: AsyncSession, tenant_id: str, contract_id: str
) -> dict:
    """
    Build a contract relationship graph starting from a given contract.
    Includes parent/child, amendments, SOWs, and order forms.
    """
    nodes = []
    edges = []
    visited = set()

    async def traverse(cid: str, depth: int = 0):
        if cid in visited or depth > 10:
            return
        visited.add(cid)

        result = await db.execute(
            select(Contract).where(Contract.id == cid, Contract.tenant_id == tenant_id)
        )
        contract = result.scalar_one_or_none()
        if not contract:
            return

        doc_result = await db.execute(
            select(ContractDocument).where(
                ContractDocument.contract_id == cid,
                ContractDocument.tenant_id == tenant_id,
            )
        )
        docs = doc_result.scalars().all()

        nodes.append({
            "id": contract.id,
            "title": contract.title,
            "type": contract.contract_type or "unknown",
            "status": contract.status,
            "party_a": contract.party_a,
            "party_b": contract.party_b,
            "total_value": contract.total_value,
            "document_count": len(docs),
            "depth": depth,
        })

        # Parent relationship
        if contract.parent_contract_id:
            edges.append({
                "source": contract.parent_contract_id,
                "target": contract.id,
                "relationship": "parent_of",
            })
            await traverse(contract.parent_contract_id, depth + 1)

        # Children
        children_result = await db.execute(
            select(Contract).where(
                Contract.parent_contract_id == cid,
                Contract.tenant_id == tenant_id,
            )
        )
        for child in children_result.scalars().all():
            edges.append({
                "source": cid,
                "target": child.id,
                "relationship": _infer_relationship(child.contract_type),
            })
            await traverse(child.id, depth + 1)

        # Same-party contracts
        if contract.party_a and contract.party_b and depth == 0:
            related = await db.execute(
                select(Contract).where(
                    Contract.tenant_id == tenant_id,
                    Contract.id != cid,
                    Contract.party_a == contract.party_a,
                    Contract.party_b == contract.party_b,
                )
            )
            for rel in related.scalars().all():
                if rel.id not in visited:
                    edges.append({
                        "source": cid,
                        "target": rel.id,
                        "relationship": "same_parties",
                    })
                    await traverse(rel.id, depth + 1)

    await traverse(contract_id)

    # Detect orphans
    orphan_result = await db.execute(
        select(ContractDocument).where(
            ContractDocument.tenant_id == tenant_id,
            ContractDocument.contract_id.is_(None),
        )
    )
    orphan_docs = orphan_result.scalars().all()

    # Detect circular references
    circular = _detect_circular(edges)

    return {
        "root_id": contract_id,
        "nodes": nodes,
        "edges": edges,
        "orphan_documents": [
            {"id": d.id, "filename": d.filename} for d in orphan_docs
        ],
        "circular_references": circular,
        "integrity": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "orphan_count": len(orphan_docs),
            "has_circular": len(circular) > 0,
        },
    }


def _infer_relationship(contract_type: Optional[str]) -> str:
    mapping = {
        "SOW": "has_sow",
        "amendment": "has_amendment",
        "order_form": "has_order_form",
        "NDA": "has_nda",
    }
    return mapping.get(contract_type, "related_to")


def _detect_circular(edges: list[dict]) -> list[list[str]]:
    """Detect circular references in the graph."""
    adj = {}
    for e in edges:
        src = e["source"]
        tgt = e["target"]
        if src not in adj:
            adj[src] = []
        adj[src].append(tgt)

    cycles = []
    visited = set()
    rec_stack = set()

    def dfs(node, path):
        visited.add(node)
        rec_stack.add(node)
        path.append(node)

        for neighbor in adj.get(node, []):
            if neighbor not in visited:
                dfs(neighbor, path)
            elif neighbor in rec_stack:
                cycle_start = path.index(neighbor)
                cycles.append(path[cycle_start:] + [neighbor])

        path.pop()
        rec_stack.discard(node)

    for node in adj:
        if node not in visited:
            dfs(node, [])

    return cycles
