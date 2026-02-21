"""Embedding provider abstraction."""

import hashlib
import struct
from typing import Optional

from app.core.config import get_settings

settings = get_settings()


class EmbeddingProvider:
    """Abstract embedding interface."""

    def embed(self, text: str) -> list[float]:
        raise NotImplementedError

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


class OpenAIEmbeddingProvider(EmbeddingProvider):
    def __init__(self):
        import openai
        self.client = openai.OpenAI(api_key=settings.OPENAI_API_KEY)

    def embed(self, text: str) -> list[float]:
        response = self.client.embeddings.create(
            model=settings.EMBEDDING_MODEL,
            input=text,
            dimensions=settings.EMBEDDING_DIMENSIONS,
        )
        return response.data[0].embedding

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        response = self.client.embeddings.create(
            model=settings.EMBEDDING_MODEL,
            input=texts,
            dimensions=settings.EMBEDDING_DIMENSIONS,
        )
        return [d.embedding for d in response.data]


class MockEmbeddingProvider(EmbeddingProvider):
    """Deterministic mock embeddings for testing."""

    def embed(self, text: str) -> list[float]:
        # Generate deterministic pseudo-random embedding from text hash
        h = hashlib.sha256(text.encode()).digest()
        # Expand hash to fill dimensions
        vectors = []
        for i in range(settings.EMBEDDING_DIMENSIONS):
            seed = h[i % len(h)] ^ (i & 0xFF)
            vectors.append((seed / 255.0) * 2 - 1)  # Normalize to [-1, 1]
        # Normalize to unit vector
        magnitude = sum(v ** 2 for v in vectors) ** 0.5
        if magnitude > 0:
            vectors = [v / magnitude for v in vectors]
        return vectors


def get_embedding_provider() -> EmbeddingProvider:
    if settings.EMBEDDING_PROVIDER == "openai" and settings.OPENAI_API_KEY:
        return OpenAIEmbeddingProvider()
    return MockEmbeddingProvider()
