"""One real exchange against the Claude API, to check credentials, the schema and the cost.
Spends a few cents. Usage:  python scripts/live_smoke.py [model]"""

import sys

from polyglot.api import create_app
from polyglot.config import Settings
from fastapi.testclient import TestClient

model = sys.argv[1] if len(sys.argv) > 1 else "claude-opus-5-6"
cfg = Settings(database_url="sqlite:///smoke.db", live_model=model)
c = TestClient(create_app(cfg))
lid = c.post("/api/learners", json={"name": f"smoke-{model}", "support_language": "en"})
lid = lid.json().get("id") or next(x["id"] for x in c.get("/api/learners").json() if x["name"] == f"smoke-{model}")
r = c.post(f"/api/learners/{lid}/sessions")
r.raise_for_status()
r = r.json()
print("TUTOR:", *r["messages"], sep="\n")
for text in ["no idea", "I think it means good morning?"]:
    print("\nME:", text)
    r = c.post(f"/api/sessions/{r['session_id']}/messages", json={"text": text}).json()
    print("TUTOR:", *r.get("messages", [r]), sep="\n")
end = c.post(f"/api/sessions/{r['session_id']}/end", json={}).json()
print(f"\nModel cost for this smoke test: ${end['cost_usd']:.4f}")
