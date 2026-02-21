"""Tests for contract graph engine."""

import pytest
from app.services.graph import _detect_circular, _infer_relationship


class TestCircularDetection:
    def test_no_cycles(self):
        edges = [
            {"source": "a", "target": "b"},
            {"source": "b", "target": "c"},
        ]
        cycles = _detect_circular(edges)
        assert len(cycles) == 0

    def test_simple_cycle(self):
        edges = [
            {"source": "a", "target": "b"},
            {"source": "b", "target": "c"},
            {"source": "c", "target": "a"},
        ]
        cycles = _detect_circular(edges)
        assert len(cycles) > 0

    def test_self_loop(self):
        edges = [{"source": "a", "target": "a"}]
        cycles = _detect_circular(edges)
        assert len(cycles) > 0

    def test_empty_graph(self):
        assert _detect_circular([]) == []


class TestRelationshipInference:
    def test_sow(self):
        assert _infer_relationship("SOW") == "has_sow"

    def test_amendment(self):
        assert _infer_relationship("amendment") == "has_amendment"

    def test_unknown(self):
        assert _infer_relationship("unknown_type") == "related_to"

    def test_none(self):
        assert _infer_relationship(None) == "related_to"
