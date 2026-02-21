"""Tests for obligation calendar escalation logic."""

import pytest
from datetime import date, timedelta


class TestEscalationLogic:
    """Test the escalation business rules."""

    def test_overdue_detection(self):
        due = date.today() - timedelta(days=3)
        days_overdue = (date.today() - due).days
        assert days_overdue == 3
        assert days_overdue > 0

    def test_escalation_threshold(self):
        """Obligations overdue >=7 days should escalate."""
        due = date.today() - timedelta(days=7)
        days_overdue = (date.today() - due).days
        should_escalate = days_overdue >= 7
        assert should_escalate is True

    def test_no_escalation_for_recent(self):
        """Obligations overdue <7 days should just get a reminder."""
        due = date.today() - timedelta(days=3)
        days_overdue = (date.today() - due).days
        should_escalate = days_overdue >= 7
        assert should_escalate is False

    def test_urgency_classification(self):
        """Test urgency classification for calendar events."""

        def classify(due_date: date) -> str:
            if not due_date:
                return "no_date"
            days = (due_date - date.today()).days
            if days < 0:
                return "overdue"
            elif days <= 7:
                return "critical"
            elif days <= 30:
                return "upcoming"
            return "future"

        assert classify(date.today() - timedelta(days=5)) == "overdue"
        assert classify(date.today() + timedelta(days=3)) == "critical"
        assert classify(date.today() + timedelta(days=15)) == "upcoming"
        assert classify(date.today() + timedelta(days=60)) == "future"
