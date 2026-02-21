"""Load testing with Locust for ContractSaveAI API."""

import json
import random
import string
from locust import HttpUser, task, between, events

# Test user credentials (created during test setup)
TEST_PASSWORD = "LoadTest123!@#"


def random_email():
    suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    return f"loadtest-{suffix}@test.com"


class ContractSaveAIUser(HttpUser):
    """Simulates a typical user interacting with ContractSaveAI."""

    wait_time = between(1, 3)
    host = "http://localhost:8000"
    token = None
    tenant_id = None
    contract_ids = []

    def on_start(self):
        """Signup and authenticate."""
        email = random_email()
        res = self.client.post("/api/v1/auth/signup", json={
            "email": email,
            "password": TEST_PASSWORD,
            "full_name": "Load Test User",
            "organization_name": f"LoadTest-{''.join(random.choices(string.digits, k=6))}",
        })

        if res.status_code == 201:
            data = res.json()
            self.token = data["access_token"]
            self.tenant_id = data["tenant_id"]
        else:
            # Try login if signup fails (email collision)
            res = self.client.post("/api/v1/auth/login", json={
                "email": email,
                "password": TEST_PASSWORD,
            })
            if res.status_code == 200:
                data = res.json()
                self.token = data["access_token"]
                self.tenant_id = data["tenant_id"]

    @property
    def auth_headers(self):
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @task(5)
    def list_contracts(self):
        """Most common operation - list contracts."""
        with self.client.get(
            "/api/v1/contracts",
            headers=self.auth_headers,
            catch_response=True,
        ) as res:
            if res.status_code == 200:
                data = res.json()
                if isinstance(data, dict) and "items" in data:
                    self.contract_ids = [c["id"] for c in data["items"][:10]]
                res.success()
            elif res.status_code == 401:
                res.failure("Authentication failed")
            else:
                res.failure(f"Unexpected status: {res.status_code}")

    @task(3)
    def create_contract(self):
        """Create a new contract."""
        with self.client.post(
            "/api/v1/contracts",
            json={"title": f"Load Test Contract {random.randint(1, 99999)}"},
            headers=self.auth_headers,
            catch_response=True,
        ) as res:
            if res.status_code in (200, 201):
                data = res.json()
                if data.get("id"):
                    self.contract_ids.append(data["id"])
                res.success()
            else:
                res.failure(f"Create failed: {res.status_code}")

    @task(2)
    def view_contract_detail(self):
        """View a specific contract."""
        if not self.contract_ids:
            return
        cid = random.choice(self.contract_ids)
        self.client.get(
            f"/api/v1/contracts/{cid}",
            headers=self.auth_headers,
            name="/api/v1/contracts/[id]",
        )

    @task(2)
    def search_contracts(self):
        """Search for contracts."""
        queries = ["service agreement", "NDA", "software", "payment", "delivery"]
        self.client.post(
            "/api/v1/search",
            json={
                "query": random.choice(queries),
                "search_type": "hybrid",
                "limit": 10,
            },
            headers=self.auth_headers,
        )

    @task(1)
    def chat_query(self):
        """RAG chat query."""
        questions = [
            "What are our active contracts?",
            "Which contracts expire this year?",
            "Show me high risk contracts",
            "What are our payment obligations?",
        ]
        self.client.post(
            "/api/v1/chat",
            json={"message": random.choice(questions)},
            headers=self.auth_headers,
        )

    @task(2)
    def list_reviews(self):
        """Check review queue."""
        self.client.get(
            "/api/v1/reviews",
            headers=self.auth_headers,
        )

    @task(1)
    def obligation_calendar(self):
        """Fetch obligation calendar."""
        self.client.get(
            "/api/v1/calendar",
            headers=self.auth_headers,
        )

    @task(1)
    def dashboard_renewals(self):
        """Fetch renewal dashboard."""
        self.client.get(
            "/api/v1/dashboard/renewals",
            headers=self.auth_headers,
        )

    @task(1)
    def health_check(self):
        """Health check endpoint."""
        self.client.get("/health")


class AdminUser(HttpUser):
    """Simulates admin-level operations."""

    wait_time = between(3, 8)
    host = "http://localhost:8000"
    token = None

    def on_start(self):
        email = random_email()
        res = self.client.post("/api/v1/auth/signup", json={
            "email": email,
            "password": TEST_PASSWORD,
            "full_name": "Admin Load User",
            "organization_name": f"AdminLoadTest-{''.join(random.choices(string.digits, k=6))}",
        })
        if res.status_code == 201:
            data = res.json()
            self.token = data["access_token"]

    @property
    def auth_headers(self):
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @task(2)
    def audit_log(self):
        """Fetch audit log."""
        self.client.get(
            "/api/v1/security/audit-log?limit=50",
            headers=self.auth_headers,
        )

    @task(1)
    def access_review(self):
        """Fetch access review report."""
        self.client.get(
            "/api/v1/security/access-review",
            headers=self.auth_headers,
        )

    @task(1)
    def extraction_metrics(self):
        """Fetch extraction metrics."""
        self.client.get(
            "/api/v1/metrics/extraction",
            headers=self.auth_headers,
        )

    @task(1)
    def revenue_recognition(self):
        """Fetch revenue recognition schedule."""
        self.client.get(
            "/api/v1/revenue-recognition",
            headers=self.auth_headers,
        )

    @task(1)
    def pending_notices(self):
        """Fetch pending notices."""
        self.client.get(
            "/api/v1/notices/pending",
            headers=self.auth_headers,
        )
