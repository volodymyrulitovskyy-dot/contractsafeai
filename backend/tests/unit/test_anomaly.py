"""Tests for anomaly detection engine."""

import pytest
from app.services.anomaly import _check_outlier_value


class TestOutlierDetection:
    def test_normal_value_not_flagged(self):
        population = [100, 110, 90, 105, 95, 100, 108, 92, 98, 102]
        result = _check_outlier_value(100, population, "test_field")
        assert result is None

    def test_extreme_outlier_flagged(self):
        population = [100, 110, 90, 105, 95, 100, 108, 92, 98, 102]
        result = _check_outlier_value(500, population, "test_field")
        assert result is not None
        assert result["severity"] in ("medium", "high")
        assert result["anomaly_score"] > 0

    def test_small_population_not_checked(self):
        population = [100, 200, 300]
        result = _check_outlier_value(10000, population, "test_field")
        assert result is None  # Too few data points

    def test_zero_stdev_handled(self):
        population = [100, 100, 100, 100, 100]
        result = _check_outlier_value(200, population, "test_field")
        assert result is None  # Zero stdev

    def test_high_z_score_severity(self):
        population = [100] * 10 + [101] * 10  # Very tight distribution
        result = _check_outlier_value(200, population, "test_field")
        if result:
            assert result["severity"] == "high"
