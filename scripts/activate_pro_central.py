"""Activate the approved PRO audience after its worker has been deployed.

Uses Render's single-variable endpoint; never replaces unrelated configuration.
Credentials and response bodies containing environment variables are never logged.
"""
import argparse
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

FLAG = "PRO_CENTRAL_ROLLOUT_ENABLED"


def render_request(path, *, method="GET", payload=None):
    request = Request("https://api.render.com/v1/" + path, method=method,
                      headers={"Authorization": "Bearer " + os.environ["RENDER_API_KEY"],
                               "Content-Type": "application/json"},
                      data=None if payload is None else json.dumps(payload).encode())
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Render request failed with HTTP {error.code}; response body withheld.") from None


def activate(service_id, *, enabled, request=render_request, sleep=time.sleep):
    if not re.fullmatch(r"srv-[a-z0-9]+", service_id):
        raise ValueError("Invalid Render service id")
    service = request(f"services/{service_id}")
    if service.get("type") != "web_service":
        raise ValueError("The configured API target is not a Render web service")
    value = "true" if enabled else "false"
    # Keep financial reads available if automatic enrollment is later paused.
    flags = ("PRO_FINANCIAL_CENTER_ENABLED", FLAG) if enabled else (FLAG,)
    for flag in flags:
        request(f"services/{service_id}/env-vars/{flag}", method="PUT", payload={"value": value})
        verified = request(f"services/{service_id}/env-vars/{flag}")
        if verified.get("value", verified.get("envVar", {}).get("value")) != value:
            raise RuntimeError("The rollout configuration could not be verified")
    deploy = request(f"services/{service_id}/deploys", method="POST", payload={"clearCache": "do_not_clear"})
    deploy_id = deploy["id"]
    if not re.fullmatch(r"dep-[a-z0-9]+", deploy_id):
        raise ValueError("Invalid deployment id returned by Render")
    print(f"Central rollout: enabled={enabled}; deployment={deploy_id}", flush=True)
    for _ in range(90):
        status = request(f"services/{service_id}/deploys/{deploy_id}")["status"]
        if status == "live":
            print("API deployment is live with the requested Central rollout setting.", flush=True)
            return deploy_id
        if status in {"build_failed", "update_failed", "pre_deploy_failed", "canceled", "deactivated"}:
            raise RuntimeError(f"API deployment did not complete: {status}")
        sleep(10)
    raise TimeoutError("API deployment has not reached live status; check the retained deployment id.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enabled", choices=("true", "false"), required=True)
    args = parser.parse_args()
    activate(os.environ["RENDER_SERVICE_ID"], enabled=args.enabled == "true")
