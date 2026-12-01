"""Real HTTP upload/worker/download checks against run_pro_work_preview.py."""
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8096"


def main():
    manifest = json.loads((ROOT / "tmp/pro-work-preview/runtime/manifest.json").read_text(encoding="utf-8"))
    session = requests.Session()
    session.trust_env = False
    session.headers.update({"Origin": "http://127.0.0.1:3196", "X-OFX-Pro-Client": "web"})
    response = session.post(BASE + "/auth/pro/session/login", json={"email": manifest["email"], "password": manifest["password"]}, timeout=30)
    assert response.status_code == 200, response.text
    evidence = []
    payloads = [f"date,description,amount\n2026-11-25,Upload real {uuid4().hex},125.50\n".encode() for _ in range(2)]
    response = session.post(BASE + "/api/pro/conversion-batches", headers={"Idempotency-Key": uuid4().hex}, json={"files": [
        {"filename": f"envio-real-{index}.csv", "content_type": "text/csv", "size_bytes": len(content),
         "sha256_hex": hashlib.sha256(content).hexdigest()} for index, content in enumerate(payloads)]}, timeout=60)
    assert response.status_code == 201, response.text
    batch = response.json()
    for upload, content in zip(batch["uploads"], payloads, strict=True):
        response = session.post(upload["url"], data=upload["fields"], files={"file": (upload["filename"], content, "text/csv")}, timeout=30)
        assert response.status_code == 200, response.text
    response = session.post(BASE + f'/api/pro/conversion-batches/{batch["batch_id"]}/submit', json={}, timeout=180)
    assert response.status_code == 202, response.text
    jobs = response.json()["jobs"]
    assert all(job["status"] == "completed" for job in jobs), jobs
    for job in jobs:
        analysis = job["result"]["analysis"]
        assert analysis["financial_lifecycle"] == "prepared", analysis
        response = session.get(BASE + f'/convert-report/{job["analysis_id"]}', params={"format": "csv"}, timeout=60)
        assert response.status_code == 200 and b"upload real" in response.content.lower(), response.text
        response = session.get(BASE + f'/report/{job["analysis_id"]}', timeout=60)
        assert response.status_code == 200 and response.content.startswith(b"PK"), response.text[:200]
    evidence.append({"journey": "upload_two_csv_real_worker_and_download", "status": "passed", "jobs": [j["job_id"] for j in jobs]})
    evidence.append({"route": "GET /report/{analysis_id}", "status": 200})
    # The historical /analyze POST was removed before this task. Preserve the contract.
    response = session.post(BASE + "/analyze", files={"file": ("sample.csv", payloads[0], "text/csv")}, timeout=30)
    assert response.status_code == 405, response.text
    evidence.append({"route": "POST /analyze", "status": 405, "reason": "Existing disabled route; no reactivation"})
    response = session.get(BASE + "/report/an_unknown", timeout=30)
    assert response.status_code == 404, response.text
    evidence.append({"route": "GET /report/an_unknown", "status": 404})
    response = session.post(BASE + "/api/pro/financial-incorporations/preview", json={"analysis_ids": ["an_unknown"]}, timeout=30)
    assert response.status_code == 404, response.text
    evidence.append({"route": "POST /financial-incorporations/preview unknown source", "status": 404})
    target = ROOT / "tmp/pro-work-preview/evidence/http-results.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps(evidence), flush=True)


if __name__ == "__main__":
    main()
