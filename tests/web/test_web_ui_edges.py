"""Web UI edge cases (Phase 2.4, automated part).

Covers the index page's form semantics, empty and oversized inputs,
and file uploads (valid, empty, binary garbage, oversized). Real
phone/desktop use and unaided crocheter sessions still require
humans; these tests pin the graceful-degradation behaviour they
would rely on.
"""

from fastapi.testclient import TestClient

from crochet_checker.web import app

client = TestClient(app)


class TestIndexPage:
    def test_index_serves_responsive_page_with_native_controls(self):
        r = client.get("/")
        assert r.status_code == 200
        # Responsive viewport declaration for phone layouts.
        assert 'name="viewport"' in r.text
        # Native, keyboard-operable controls with labels.
        assert "<textarea" in r.text
        assert "<label" in r.text
        assert "<button" in r.text
        assert 'id="pattern"' in r.text
        assert 'id="file"' in r.text


class TestCheckEdgeInputs:
    def test_empty_text_is_rejected(self):
        r = client.post("/api/check", json={"pattern_text": ""})
        assert r.status_code == 422

    def test_oversized_text_is_rejected(self):
        r = client.post("/api/check", json={"pattern_text": "sc " * 70_000})
        assert r.status_code == 422

    def test_whitespace_only_text_is_handled(self):
        r = client.post("/api/check", json={"pattern_text": "   \n  "})
        assert r.status_code == 200
        assert r.json()["status"] == "NEEDS_REVIEW"


class TestUploadEdgeInputs:
    def test_upload_valid_file(self):
        r = client.post(
            "/api/upload",
            files={
                "file": (
                    "p.txt",
                    b"Round 1: 6 sc into magic ring (6)\n",
                    "text/plain",
                )
            },
        )
        assert r.status_code == 200
        assert r.json()["status"] in {
            "PASS",
            "PASS_WITH_WARNINGS",
            "NEEDS_REVIEW",
            "ERROR",
        }

    def test_upload_empty_file_is_handled_gracefully(self):
        r = client.post(
            "/api/upload",
            files={"file": ("empty.txt", b"", "text/plain")},
        )
        assert r.status_code == 200
        assert r.json()["status"] == "NEEDS_REVIEW"

    def test_upload_binary_garbage_is_rejected(self):
        r = client.post(
            "/api/upload",
            files={"file": ("blob.bin", b"\xff\xfe\x00\x01", "application/octet-stream")},
        )
        assert r.status_code == 400

    def test_upload_oversized_file_is_rejected(self):
        r = client.post(
            "/api/upload",
            files={"file": ("big.txt", b"x" * 200_001, "text/plain")},
        )
        assert r.status_code == 413

    def test_upload_at_size_limit_is_accepted(self):
        r = client.post(
            "/api/upload",
            files={"file": ("limit.txt", b"a" * 200_000, "text/plain")},
        )
        assert r.status_code == 200
