import hashlib
import hmac
import json
import os
import tempfile
import unittest
from unittest import mock

TEST_EMAIL_PREFIX = "codex-activity-role-test-"

os.environ["APP_ENV"] = "test"
os.environ["PAYMENT_MODE"] = "test"
os.environ["PUBLIC_BASE_URL"] = "https://example.test"
os.environ["RAZORPAY_KEY_ID"] = "rzp_test_key"
os.environ["RAZORPAY_KEY_SECRET"] = "rzp_test_secret"
os.environ["PAYMENT_WEBHOOK_SECRET"] = "whsec_test"
os.environ["BOT_USERNAME"] = "QuizPathshala_bot"
os.environ["DB_PATH"] = os.path.join(tempfile.gettempdir(), "railwaydepartmentalexamhelp_test_activity.sqlite3")

from db.database import database
from services.user_service_db import user_service
from services.web_identity_service import web_identity_service
from services.web_payment_service import web_payment_service
from webhook_server import app


class _FakeOrderResponse:
    def __init__(self, payload: dict):
        self._payload = payload
        self.status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return dict(self._payload)


class _FakeHttpxClient:
    def __init__(self, response_payload: dict, *args, **kwargs):
        self._response_payload = response_payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def post(self, url: str, json: dict):
        return _FakeOrderResponse(self._response_payload)


class WebActivityAndRolesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database._initialized = False
        database.initialize()

    def setUp(self):
        with database.connection() as conn:
            conn.execute("DELETE FROM processed_webhooks WHERE event_id LIKE 'evt_role_test_%'")
            conn.execute("DELETE FROM payments WHERE payment_id LIKE 'pay_role_test_%'")
            conn.execute("DELETE FROM payment_orders WHERE order_id LIKE 'order_role_test_%'")
            conn.execute("DELETE FROM user_activity_logs WHERE email LIKE ?", (f"{TEST_EMAIL_PREFIX}%",))
            conn.execute("DELETE FROM users WHERE login_identifier LIKE ?", (f"{TEST_EMAIL_PREFIX}%",))

    def _create_user(self, *, role: str = "user", email: str) -> dict:
        user = user_service.upsert_login_account(
            login_identifier=email,
            password="password123",
            full_name=email.split("@", 1)[0].title(),
            role=role,
        )
        if not user:
            user = user_service.find_by_login_identifier(email)
        self.assertTrue(user, f"Expected test user to exist for {email}")
        return user

    def _login_session(self, client, user: dict):
        snapshot = web_identity_service._build_user_snapshot(user)
        with client.session_transaction() as session:
            session[web_identity_service.AUTH_USER_KEY] = int(user["user_id"])
            session[web_identity_service.ROLE_KEY] = str(user.get("user_role") or "user")
            session[web_identity_service.SESSION_KEY] = int(user["user_id"])
            session[web_identity_service.SNAPSHOT_KEY] = snapshot
            if user.get("is_admin") or str(user.get("user_role") or "") in {"admin", "super_admin"}:
                session[web_identity_service.ADMIN_KEY] = True
            else:
                session.pop(web_identity_service.ADMIN_KEY, None)

    def _order_response(self, *, order_id: str, amount: int, user_id: int, plan_type: str) -> dict:
        return {
            "id": order_id,
            "amount": amount,
            "currency": "INR",
            "status": "created",
            "notes": {
                "user_id": str(user_id),
                "plan_type": plan_type,
            },
        }

    def _webhook_signature(self, raw_body: bytes) -> str:
        return hmac.new(b"whsec_test", raw_body, hashlib.sha256).hexdigest()

    def _payment_signature(self, order_id: str, payment_id: str) -> str:
        return hmac.new(
            b"rzp_test_secret",
            f"{order_id}|{payment_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def test_login_creates_user_activity_log_entry(self):
        email = f"{TEST_EMAIL_PREFIX}login@example.com"
        self._create_user(email=email)

        with app.test_client() as client:
            response = client.post(
                "/login",
                data={"login_identifier": email, "password": "password123"},
                headers={"User-Agent": "CodexTestBrowser/1.0"},
            )

        self.assertEqual(response.status_code, 302)
        user = user_service.find_by_login_identifier(email)
        with database.connection() as conn:
            row = conn.execute(
                """
                SELECT action, email, ip_address, user_agent, details
                FROM user_activity_logs
                WHERE user_id = ?
                ORDER BY created_at DESC, log_id DESC
                LIMIT 1
                """,
                (int(user["user_id"]),),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["action"], "login")
        self.assertEqual(row["email"], email)
        self.assertTrue(row["ip_address"])
        self.assertEqual(row["user_agent"], "CodexTestBrowser/1.0")
        self.assertIn("login_identifier=", row["details"])

    def test_payment_success_creates_user_activity_log_entry(self):
        user = self._create_user(email=f"{TEST_EMAIL_PREFIX}payment@example.com")
        response_payload = self._order_response(
            order_id="order_role_test_001",
            amount=29900,
            user_id=int(user["user_id"]),
            plan_type="month_1",
        )

        with mock.patch(
            "services.web_payment_service.httpx.Client",
            side_effect=lambda *args, **kwargs: _FakeHttpxClient(response_payload, *args, **kwargs),
        ):
            created_order = web_payment_service.create_order(int(user["user_id"]), "month_1")

        payment_id = "pay_role_test_001"
        signature = self._payment_signature(created_order["order_id"], payment_id)
        with app.test_client() as client:
            self._login_session(client, user)
            callback_response = client.post(
                "/payment/success",
                data={
                    "razorpay_order_id": created_order["order_id"],
                    "razorpay_payment_id": payment_id,
                    "razorpay_signature": signature,
                },
            )
        self.assertEqual(callback_response.status_code, 200)

        webhook_payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "order_id": created_order["order_id"],
                        "amount": 29900,
                        "currency": "INR",
                        "status": "captured",
                    }
                }
            },
        }
        raw_body = json.dumps(webhook_payload).encode("utf-8")
        webhook_response = app.test_client().post(
            "/payment/webhook",
            data=raw_body,
            headers={
                "Content-Type": "application/json",
                "X-Razorpay-Signature": self._webhook_signature(raw_body),
                "X-Razorpay-Event-Id": "evt_role_test_001",
            },
        )
        self.assertEqual(webhook_response.status_code, 200)

        with database.connection() as conn:
            row = conn.execute(
                """
                SELECT action, email, details
                FROM user_activity_logs
                WHERE user_id = ? AND action = 'payment_success'
                ORDER BY created_at DESC, log_id DESC
                LIMIT 1
                """,
                (int(user["user_id"]),),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["email"], user["email"])
        self.assertIn("payment_id=pay_role_test_001", row["details"])

    def test_admin_can_change_user_role_from_user_detail(self):
        admin_user = self._create_user(role="admin", email=f"{TEST_EMAIL_PREFIX}admin@example.com")
        target_user = self._create_user(email=f"{TEST_EMAIL_PREFIX}target@example.com")

        with app.test_client() as client:
            self._login_session(client, admin_user)
            response = client.post(
                f"/admin/users/{int(target_user['user_id'])}",
                data={"target_role": "manager"},
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        refreshed = user_service.get_user(int(target_user["user_id"]))
        self.assertEqual(refreshed["user_role"], "manager")
        self.assertEqual(refreshed["role"], "manager")
        self.assertFalse(bool(refreshed.get("is_admin")))

    def test_manager_sees_only_payment_logs(self):
        manager_user = self._create_user(role="manager", email=f"{TEST_EMAIL_PREFIX}manager@example.com")

        with app.test_client() as client:
            self._login_session(client, manager_user)
            response = client.get("/admin")

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Payment logs", body)
        self.assertIn("Payment Debug Logs", body)
        self.assertNotIn("Users and roles", body)
        self.assertNotIn("Bulk upload questions", body)

    def test_uploader_sees_only_bulk_upload(self):
        uploader_user = self._create_user(role="uploader", email=f"{TEST_EMAIL_PREFIX}uploader@example.com")

        with app.test_client() as client:
            self._login_session(client, uploader_user)
            response = client.get("/admin")

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Bulk upload questions", body)
        self.assertNotIn("Payment logs", body)
        self.assertNotIn("Users and roles", body)

    def test_normal_user_cannot_access_admin_pages(self):
        normal_user = self._create_user(email=f"{TEST_EMAIL_PREFIX}student@example.com")

        with app.test_client() as client:
            self._login_session(client, normal_user)
            response = client.get("/admin", follow_redirects=False)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/dashboard", response.headers["Location"])


if __name__ == "__main__":
    unittest.main()
