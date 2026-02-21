#!/bin/bash
# Load testing runner for ContractSaveAI
# Usage: ./run_load_test.sh [users] [duration] [spawn_rate]

USERS=${1:-10}
DURATION=${2:-60s}
SPAWN_RATE=${3:-2}
HOST="http://localhost:8000"

echo "================================================"
echo "ContractSaveAI Load Test"
echo "================================================"
echo "Users: $USERS"
echo "Duration: $DURATION"
echo "Spawn Rate: $SPAWN_RATE/s"
echo "Target: $HOST"
echo "================================================"

# Check if locust is installed
if ! command -v locust &> /dev/null; then
    echo "Installing locust..."
    pip install locust
fi

# Check if backend is reachable
echo "Checking backend health..."
if ! curl -sf "$HOST/health" > /dev/null 2>&1; then
    echo "ERROR: Backend not reachable at $HOST"
    echo "Start the backend first: docker compose up -d"
    exit 1
fi

echo "Backend is healthy. Starting load test..."

# Run locust in headless mode
locust \
    -f "$(dirname "$0")/locustfile.py" \
    --headless \
    --users "$USERS" \
    --spawn-rate "$SPAWN_RATE" \
    --run-time "$DURATION" \
    --host "$HOST" \
    --html "load-test-report.html" \
    --csv "load-test-results"

echo ""
echo "================================================"
echo "Load test complete!"
echo "HTML Report: load-test-report.html"
echo "CSV Results: load-test-results_*.csv"
echo "================================================"
