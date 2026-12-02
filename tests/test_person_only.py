"""Write approvals and gate decisions come only from a person in the editor page: the browser's
`Sec-Fetch-Site: same-origin` is required, and the tab id and browser are recorded."""
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from agent_flow_studio.editor.api.common import client_of, person_only


def _client() -> TestClient:
    app = FastAPI()

    @app.post("/decide", dependencies=[Depends(person_only)])
    async def decide(request: Request) -> dict:
        return client_of(request)

    return TestClient(app)


def test_a_script_cannot_approve():
    r = _client().post("/decide", headers={"X-Flow-Editor": "1"})
    assert r.status_code == 403 and "person in the editor page" in r.json()["detail"]
    r = _client().post("/decide", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_the_page_can_and_says_which_tab():
    r = _client().post("/decide", headers={"Sec-Fetch-Site": "same-origin",
                                           "X-Flow-Tab": "abc123", "User-Agent": "Chrome  1"})
    assert r.status_code == 200 and r.json() == {"tab": "abc123", "browser": "Chrome 1"}
    r = _client().post("/decide", headers={"Sec-Fetch-Site": "same-origin",
                                           "X-Flow-Tab": "<script>"})
    assert r.json()["tab"] == "?"  # only a plain id is kept
