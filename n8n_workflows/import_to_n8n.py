"""import_to_n8n.py — put the core workflows into a running n8n and turn them on.

Uses the n8n public API, so it works on hosts without a shell (Render free plan).
Safe to run again: a workflow whose name already exists is updated, not duplicated.

Core workflows (no n8n credentials needed, they read settings from n8n env vars):
    wf_notify.json      backend event -> push to the staff LINE group
    wf_sla_check.json   every 15 min  -> BACKEND_URL/api/internal/sla/check
    wf_keepalive.json   every 10 min  -> BACKEND_URL/health
    wf_line_forward.json  /webhook/line-webhook -> BACKEND_URL/api/line/webhook
                        (used only when the LINE console points at n8n)

Usage (any machine with Python 3.9+, no extra packages):
    1) In n8n: Settings -> n8n API -> Create an API key
    2) N8N_URL=https://<your-n8n>.onrender.com N8N_API_KEY=<key> python import_to_n8n.py
       (PowerShell: $env:N8N_URL="..."; $env:N8N_API_KEY="..."; python import_to_n8n.py)

Options:
    --with-allinone   also import wf_allinone.json (needs Postgres/Google credentials set up
                      by hand in n8n afterwards; left inactive)
"""
import json
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = ["wf_notify.json", "wf_sla_check.json", "wf_keepalive.json", "wf_line_forward.json"]
OPTIONAL = {"--with-allinone": "wf_allinone.json"}
# The public API rejects any top-level field other than these.
ALLOWED_KEYS = ("name", "nodes", "connections", "settings")
ALLOWED_SETTINGS = ("executionOrder", "timezone", "saveDataErrorExecution", "saveDataSuccessExecution",
                    "saveManualExecutions", "saveExecutionProgress", "executionTimeout", "errorWorkflow",
                    "callerPolicy")


def api(base, key, method, path, body=None):
    req = urllib.request.Request(
        f"{base}/api/v1{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-N8N-API-KEY": key, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path} -> HTTP {e.code}: {e.read().decode(errors='replace')[:400]}")


def load(fname):
    with open(os.path.join(HERE, fname), encoding="utf-8") as f:
        d = json.load(f)
    body = {k: d[k] for k in ALLOWED_KEYS if k in d}
    body["settings"] = {k: v for k, v in (d.get("settings") or {}).items() if k in ALLOWED_SETTINGS}
    if "<N8N_SHARED_SECRET>" in json.dumps(body):
        secret = os.environ.get("N8N_SHARED_SECRET", "").strip()
        if not secret:
            sys.exit(f"{fname} needs N8N_SHARED_SECRET in the environment (same value as on Render)")
        body = json.loads(json.dumps(body).replace("<N8N_SHARED_SECRET>", secret))
    return body


def main():
    base = os.environ.get("N8N_URL", "").rstrip("/")
    key = os.environ.get("N8N_API_KEY", "").strip()
    if not base or not key:
        sys.exit("Set N8N_URL and N8N_API_KEY first (see the top of this file)")

    files = [(f, True) for f in CORE] + [(f, False) for flag, f in OPTIONAL.items() if flag in sys.argv]

    existing = {}
    cursor = None
    while True:
        page = api(base, key, "GET", "/workflows?limit=100" + (f"&cursor={cursor}" if cursor else ""))
        for w in page.get("data", []):
            existing[w["name"]] = w
        cursor = page.get("nextCursor")
        if not cursor:
            break

    for fname, activate in files:
        body = load(fname)
        current = existing.get(body["name"])
        if current:
            wid = current["id"]
            if current.get("active"):
                api(base, key, "POST", f"/workflows/{wid}/deactivate")
            api(base, key, "PUT", f"/workflows/{wid}", body)
            action = "updated"
        else:
            wid = api(base, key, "POST", "/workflows", body)["id"]
            action = "created"
        if activate:
            api(base, key, "POST", f"/workflows/{wid}/activate")
        print(f"{action:8} {'active  ' if activate else 'inactive'} {body['name']}  ({fname}, id {wid})")

    print(f"\nDone. Backend env N8N_WEBHOOK_URL should be: {base}/webhook/")


if __name__ == "__main__":
    main()
