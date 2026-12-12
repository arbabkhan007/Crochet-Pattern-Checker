"""CLI + REST API integration for the Axiom Engine."""

import json
from pathlib import Path

from click.testing import CliRunner

from crochet_checker.cli import cli

REPO_ROOT = Path(__file__).resolve().parents[2]
AMIGURUMI = str(REPO_ROOT / "examples" / "amigurumi.txt")
BROKEN = str(REPO_ROOT / "examples" / "intentionally_broken_pattern.txt")
KNIT_DSL = str(REPO_ROOT / "examples" / "axioms" / "knitting.json")


def test_cli_verify_passing():
    result = CliRunner().invoke(cli, ["verify", AMIGURUMI])
    assert result.exit_code == 0, result.output
    assert "PROVED" in result.output
    assert "AX.GENERIC.NONNEG" in result.output


def test_cli_verify_failing_exits_1():
    result = CliRunner().invoke(cli, ["verify", BROKEN])
    assert result.exit_code == 1, result.output
    assert "FAILED" in result.output


def test_cli_verify_json():
    result = CliRunner().invoke(cli, ["verify", AMIGURUMI, "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["status"] == "PROVED"
    assert data["axioms_ran"] > 0
    assert "machine_log" in data


def test_cli_verify_with_dsl():
    result = CliRunner().invoke(cli, ["verify", AMIGURUMI, "--craft", "knitting", "--dsl", KNIT_DSL])
    assert result.exit_code == 0, result.output
    assert "AX.KNIT.FOUNDATION" in result.output


def test_api_verify_endpoint():
    from fastapi.testclient import TestClient

    from crochet_checker.web.app import app

    client = TestClient(app)
    text = (REPO_ROOT / "examples" / "amigurumi.txt").read_text(encoding="utf-8")
    resp = client.post("/api/verify", json={"pattern_text": text, "craft": "crochet"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "PROVED"
    assert body["axioms_ran"] > 0
    assert any(r["axiom_id"] == "AX.GENERIC.NONNEG" for r in body["results"])


def test_api_verify_broken():
    from fastapi.testclient import TestClient

    from crochet_checker.web.app import app

    client = TestClient(app)
    text = (REPO_ROOT / "examples" / "intentionally_broken_pattern.txt").read_text(encoding="utf-8")
    resp = client.post("/api/verify", json={"pattern_text": text})
    assert resp.status_code == 200
    assert resp.json()["status"] == "FAILED"


def test_api_verify_axioms_catalog():
    from fastapi.testclient import TestClient

    from crochet_checker.web.app import app

    client = TestClient(app)
    resp = client.get("/api/verify/axioms", params={"craft": "crochet"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["craft"] == "crochet"
    assert body["axiom_count"] > 0
    ids = {a["id"] for a in body["axioms"]}
    assert "AX.GENERIC.NONNEG" in ids
    assert "AX.CROCHET.FOUNDATION.ROOT" in ids
