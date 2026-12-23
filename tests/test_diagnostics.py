import json

from fastapi.testclient import TestClient

from dsany import VERSION, server
from dsany.broker import MESSAGES
from dsany.diagnostics import shareable


def test_diagnostics_export_is_a_separate_allowlist(tmp_path, monkeypatch):
    library = server.Library(tmp_path, root=tmp_path, scanner=lambda: [], capabilities={})
    monkeypatch.setattr(server, "Library", lambda *_: library)
    app = server.create_app(tmp_path, tmp_path, hardware=False)
    private = "PRIVATE_DO_NOT_INCLUDE"
    engine = app.state.engine
    with TestClient(app) as client:
        engine.log(f"Current game: {private}")
        session = client.get("/api/health").json()["session"]
        assert private in client.get("/api/status").text
        response = client.get("/api/diagnostics")
        assert response.status_code == 200
        assert response.headers["content-disposition"].startswith("attachment;")
        assert private not in response.text and session not in response.text
        report = response.json()
        assert report["version"] == VERSION and report["schema"] == 1
        assert "input" not in report["device"] and "logs" not in report
        assert set(report["sources"]) == {"forza", "f1", "dsx", "events"}
        assert report["sources"]["forza"]["port"] == 5301
        assert private in client.get("/api/status").text


def test_new_nested_keys_raw_values_and_unsafe_exception_text_are_not_shareable():
    private = "PRIVATE_DO_NOT_INCLUDE"
    state = {
        "mode": private,
        "version": private,
        "session": private,
        "logs": [private],
        "enabled": {"new": private},
        "device": {
            "connected": True,
            "model": private,
            "transport": private,
            "input": private,
            "error": private,
            "xinput_error": private,
            "active_max_ms": float("nan"),
        },
        "effect": {"label": private},
        "events": {"game": private},
        "new": private,
        "native": {
            "state": private,
            "error": private,
            "broker": {
                "address": private,
                "version": private,
                "state": "review",
                "error": MESSAGES["REVIEW"],
            },
        },
        "routing": {
            "game": {"title": private},
            "reason": private,
            "requested": private,
            "route": "forza",
        },
        "sources": {
            private: {"port": 1234},
            "forza": {"port": 5301, "error": private, "packets": private},
        },
        "rumble": {"updates": 3, "levels": [private]},
    }
    report = shareable(state)
    assert private not in json.dumps(report, allow_nan=False)
    assert report["native"]["broker"]["error"] == "REVIEW"
    assert report["native"]["error"] == "OTHER"
    assert report["device"]["error"] and report["device"]["connected"]
    assert report["routing"]["route"] == "forza"
    assert report["sources"] == {"forza": {"port": 5301, "error": True}}
    assert report["rumble"] == {"updates": 3}
