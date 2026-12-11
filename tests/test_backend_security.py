import io
import os
import unittest
from unittest import mock

import backend

TOKEN = "test-push-token"


class BackendSecurityTests(unittest.TestCase):
    def setUp(self):
        self.client = backend.app.test_client()

    def test_cors_rejects_unlisted_origin(self):
        res = self.client.get("/api/health", headers={"Origin": "https://evil.example"})
        self.assertNotIn("Access-Control-Allow-Origin", res.headers)

    def test_cors_allows_default_streamlit_origin(self):
        res = self.client.get("/api/health", headers={"Origin": "http://localhost:8501"})
        self.assertEqual(res.headers.get("Access-Control-Allow-Origin"), "http://localhost:8501")

    def test_cors_ignores_wildcard(self):
        with mock.patch.dict(os.environ, {"OMNI_CORS_ORIGINS": "*,https://app.example"}):
            self.assertEqual(backend._cors_origins(), ["https://app.example"])

    def test_crm_push_disabled_without_token(self):
        with mock.patch.dict(os.environ, {"OMNI_CRM_PUSH_TOKEN": ""}):
            res = self.client.post("/api/crm/push", json={"lead": "x"})
        self.assertEqual(res.status_code, 503)

    def test_crm_push_requires_valid_token(self):
        with mock.patch.dict(os.environ, {"OMNI_CRM_PUSH_TOKEN": TOKEN}):
            self.assertEqual(self.client.post("/api/crm/push", json={}).status_code, 401)
            res = self.client.post("/api/crm/push", json={}, headers={"Authorization": "Bearer wrong"})
            self.assertEqual(res.status_code, 401)

    def test_crm_push_validates_payload(self):
        headers = {"Authorization": f"Bearer {TOKEN}"}
        with mock.patch.dict(os.environ, {"OMNI_CRM_PUSH_TOKEN": TOKEN}):
            self.assertEqual(self.client.post("/api/crm/push", json=["x"], headers=headers).status_code, 400)
            self.assertEqual(self.client.post("/api/crm/push", json={"dispatch": "yes"}, headers=headers).status_code, 400)
            self.assertEqual(self.client.post("/api/crm/push", json={"note": "a" * 5000}, headers=headers).status_code, 400)
            self.assertEqual(self.client.post("/api/crm/push", data="x", headers=headers).status_code, 415)

    def test_crm_push_preview_and_dispatch_uses_server_key(self):
        env = {"OMNI_CRM_PUSH_TOKEN": TOKEN, "OMNI_CRM_WEBHOOK": "https://crm.example/hook", "OMNI_CRM_API_KEY": "server-key"}
        with mock.patch.dict(os.environ, env), mock.patch.object(backend.requests, "post") as post:
            post.return_value.ok = True
            post.return_value.status_code = 200
            preview = self.client.post("/api/crm/push", json={"lead": "Ana"}, headers={"X-Omni-Token": TOKEN})
            self.assertEqual(preview.get_json()["status"], "preview")
            post.assert_not_called()
            sent = self.client.post("/api/crm/push", json={"lead": "Ana", "dispatch": True}, headers={"Authorization": f"Bearer {TOKEN}"})
            self.assertEqual(sent.get_json()["status"], "sent")
            self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer server-key"})

    def test_crm_push_refuses_key_over_plain_http(self):
        env = {"OMNI_CRM_PUSH_TOKEN": TOKEN, "OMNI_CRM_WEBHOOK": "http://crm.example/hook", "OMNI_CRM_API_KEY": "server-key"}
        with mock.patch.dict(os.environ, env), mock.patch.object(backend.requests, "post") as post:
            res = self.client.post("/api/crm/push", json={"dispatch": True}, headers={"X-Omni-Token": TOKEN})
        self.assertEqual(res.status_code, 500)
        post.assert_not_called()

    def test_crm_push_limits_body_size_including_streamed(self):
        big = b'{"note": "' + b"a" * (backend.CRM_MAX_PAYLOAD_BYTES + 10) + b'"}'
        headers = {"X-Omni-Token": TOKEN, "Content-Type": "application/json"}
        with mock.patch.dict(os.environ, {"OMNI_CRM_PUSH_TOKEN": TOKEN}):
            self.assertEqual(self.client.post("/api/crm/push", data=big, headers=headers).status_code, 413)
            streamed = self.client.post("/api/crm/push", input_stream=io.BytesIO(big), headers=headers,
                                        environ_overrides={"wsgi.input_terminated": True})
            self.assertEqual(streamed.status_code, 413)

    def test_root_does_not_500_without_dashboard(self):
        with mock.patch.object(backend, "DASHBOARD_DIR", "/nonexistent"):
            res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["health"], "/api/health")

    def test_method_not_allowed_keeps_allow_header(self):
        res = self.client.get("/api/crm/push")
        self.assertEqual(res.status_code, 405)
        self.assertIn("POST", res.headers.get("Allow", ""))
        self.assertEqual(res.get_json()["error"], "Method Not Allowed")

    def test_errors_do_not_leak_exception_text(self):
        self.assertEqual(self.client.get("/does-not-exist").status_code, 404)
        with mock.patch.object(backend, "_load_overview", side_effect=RuntimeError("secret-detail")):
            res = self.client.get("/api/market/overview")
        self.assertEqual(res.status_code, 500)
        self.assertNotIn("secret-detail", res.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
