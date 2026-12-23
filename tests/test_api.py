from fastapi.testclient import TestClient

from dsany import server


def test_local_api_boundary_and_validation(tmp_path, monkeypatch):
    # Do not enumerate a developer's real games in a test.
    library = server.Library(tmp_path, root=tmp_path, scanner=lambda: [], capabilities={})
    monkeypatch.setattr(server, "Library", lambda *_: library)
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui/index.html").write_text("<script>window.DSANY_TOKEN=__TOKEN__</script>", "utf-8")
    app = server.create_app(tmp_path, tmp_path, hardware=False)
    with TestClient(app) as c:
        assert c.get("/api/health").json()["app"] == "DS4AnyGame"
        assert c.post("/api/stop").status_code == 403
        headers = {"X-DSAny-Token": app.state.token}
        assert c.post("/api/settings", headers=headers, json={"strength": 2}).status_code == 422
        assert (
            c.post("/api/settings", headers=headers, json={"strength": 0.4}).json()["strength"] == 0.4
        )
        assert c.get("/api/status", headers={"Host": "outside.example"}).status_code == 403
        assert c.post("/api/test", headers=headers, json={"kind": "bow"}).status_code == 409
        assert c.post("/api/mode", headers=headers, json={"mode": "invalid"}).status_code == 422
        assert c.get("/assets/secret").status_code == 404
        assert c.get("/").status_code == 200
