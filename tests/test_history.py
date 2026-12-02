def test_history_requires_login(client):
    assert client.get("/predictions").status_code == 401


def test_history_starts_empty(client, auth_headers):
    r = client.get("/predictions", headers=auth_headers)
    assert r.status_code == 200
    assert r.json() == {"total": 0, "limit": 20, "offset": 0, "items": []}


def test_history_lists_newest_first(client, auth_headers, done_prediction):
    first = done_prediction(auth_headers, (255, 0, 0))
    second = done_prediction(auth_headers, (0, 255, 0))
    body = client.get("/predictions", headers=auth_headers).json()
    assert body["total"] == 2
    assert [item["upload_id"] for item in body["items"]] == [second["job_id"], first["job_id"]]


def test_history_pagination(client, auth_headers, done_prediction):
    for color in [(255, 0, 0), (0, 255, 0), (0, 0, 255)]:
        done_prediction(auth_headers, color)

    page1 = client.get("/predictions?limit=2&offset=0", headers=auth_headers).json()
    page2 = client.get("/predictions?limit=2&offset=2", headers=auth_headers).json()
    assert page1["total"] == 3
    assert len(page1["items"]) == 2
    assert len(page2["items"]) == 1


def test_history_rejects_bad_limit(client, auth_headers):
    assert client.get("/predictions?limit=0", headers=auth_headers).status_code == 422
    assert client.get("/predictions?limit=1000", headers=auth_headers).status_code == 422


def test_users_only_see_their_own_history(client, login_as, done_prediction):
    alice = login_as("alice@example.com")
    bob = login_as("bob@example.com")
    alice_pred = done_prediction(alice)

    assert client.get("/predictions", headers=bob).json()["total"] == 0
    r = client.get(f"/predictions/{alice_pred['job_id']}", headers=bob)
    assert r.status_code == 404
    r = client.get(f"/predictions/{alice_pred['job_id']}", headers=alice)
    assert r.status_code == 200