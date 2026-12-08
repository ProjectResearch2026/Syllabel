"""app/api/syllabus.py のテスト。app.agents.tools の関数を monkeypatch する。"""
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

SYLLABI_RESPONSE = {
    "count": 1,
    "limit": 20,
    "offset": 0,
    "results": [{"syllabus_code": "B12345", "course_title": "情報基礎"}],
}
SYLLABUS_DETAIL = {"syllabus_code": "B12345", "course_title": "情報基礎", "instructor": "田中"}
MASTERS_RESPONSE = {"faculties": ["理工学部"], "terms": ["前期", "後期"]}


# ---------------------------------------------------------------------------
# GET /api/syllabi
# ---------------------------------------------------------------------------

def test_search_syllabi_ok(monkeypatch):
    async def mock_search(**kwargs):
        return SYLLABI_RESPONSE

    import app.api.syllabus as mod
    monkeypatch.setattr(mod, "search_syllabi", mock_search)

    resp = client.get("/api/syllabi", params={"q": "情報"})
    assert resp.status_code == 200
    assert resp.json() == SYLLABI_RESPONSE


def test_search_syllabi_passes_query_params(monkeypatch):
    captured = {}

    async def mock_search(**kwargs):
        captured.update(kwargs)
        return SYLLABI_RESPONSE

    import app.api.syllabus as mod
    monkeypatch.setattr(mod, "search_syllabi", mock_search)

    client.get("/api/syllabi", params={"q": "AI", "faculty": "理工", "limit": 10})
    assert captured["q"] == "AI"
    assert captured["faculty"] == "理工"
    assert captured["limit"] == 10


def test_search_syllabi_502_on_upstream_error(monkeypatch):
    import httpx

    async def mock_search(**kwargs):
        req = httpx.Request("GET", "http://test/syllabi")
        resp = httpx.Response(500, request=req)
        raise httpx.HTTPStatusError("error", request=req, response=resp)

    import app.api.syllabus as mod
    monkeypatch.setattr(mod, "search_syllabi", mock_search)

    resp = client.get("/api/syllabi")
    assert resp.status_code == 502


# ---------------------------------------------------------------------------
# GET /api/syllabi/{code}
# ---------------------------------------------------------------------------

def test_get_syllabus_ok(monkeypatch):
    async def mock_get(code: str) -> dict:
        return SYLLABUS_DETAIL

    import app.api.syllabus as mod
    monkeypatch.setattr(mod, "get_syllabus", mock_get)

    resp = client.get("/api/syllabi/B12345")
    assert resp.status_code == 200
    assert resp.json() == SYLLABUS_DETAIL


def test_get_syllabus_404(monkeypatch):
    import httpx

    async def mock_get(code: str) -> dict:
        req = httpx.Request("GET", f"http://test/syllabi/{code}")
        resp = httpx.Response(404, request=req)
        raise httpx.HTTPStatusError("not found", request=req, response=resp)

    import app.api.syllabus as mod
    monkeypatch.setattr(mod, "get_syllabus", mock_get)

    resp = client.get("/api/syllabi/NOTEXIST")
    assert resp.status_code == 404


def test_get_syllabus_502_on_upstream_error(monkeypatch):
    import httpx

    async def mock_get(code: str) -> dict:
        req = httpx.Request("GET", f"http://test/syllabi/{code}")
        resp = httpx.Response(503, request=req)
        raise httpx.HTTPStatusError("error", request=req, response=resp)

    import app.api.syllabus as mod
    monkeypatch.setattr(mod, "get_syllabus", mock_get)

    resp = client.get("/api/syllabi/B12345")
    assert resp.status_code == 502


# ---------------------------------------------------------------------------
# GET /api/masters
# ---------------------------------------------------------------------------

def test_get_masters_ok(monkeypatch):
    async def mock_masters() -> dict:
        return MASTERS_RESPONSE

    import app.api.syllabus as mod
    monkeypatch.setattr(mod, "get_masters", mock_masters)

    resp = client.get("/api/masters")
    assert resp.status_code == 200
    assert resp.json() == MASTERS_RESPONSE


def test_get_masters_502_on_upstream_error(monkeypatch):
    import httpx

    async def mock_masters() -> dict:
        req = httpx.Request("GET", "http://test/masters")
        resp = httpx.Response(500, request=req)
        raise httpx.HTTPStatusError("error", request=req, response=resp)

    import app.api.syllabus as mod
    monkeypatch.setattr(mod, "get_masters", mock_masters)

    resp = client.get("/api/masters")
    assert resp.status_code == 502


# ---------------------------------------------------------------------------
# GET /api/course-targets(§6.1.3)
# ---------------------------------------------------------------------------

FACULTY = "先端理工学部"


@pytest.fixture(autouse=True)
def _clear_targets_cache():
    """口ごとにキャッシュを捨てる。テスト間で組み立て結果を持ち越さない。"""
    import app.api.syllabus as mod

    mod.clear_targets_cache()
    yield
    mod.clear_targets_cache()


def _fake_search_by_program(by_program: dict[str | None, list[str]], calls: list[dict]):
    """`program` ごとにコード一覧を返す `search_syllabi` の差し替え。

    api-clean の `program` は完全一致で、対象課程を持たないシラバスは絞り込みから
    落ちる。その振る舞いを、辞書に無い課程名を空で返すことで模す。
    """

    async def mock_search(**kwargs):
        calls.append(kwargs)
        codes = by_program.get(kwargs.get("program"), [])
        rows = [{"syllabus_code": c} for c in codes] if kwargs["offset"] == 0 else []
        return {"count": len(rows), "limit": kwargs["limit"], "offset": kwargs["offset"], "results": rows}

    return mock_search


def _fake_masters(names: list[str]):
    async def mock_masters():
        return {"course_program": [{"id": i, "name": n} for i, n in enumerate(names, 1)]}

    return mock_masters


def test_course_targets_maps_codes_to_programs(monkeypatch):
    """コード → 対象課程を返す。どの課程にも現れないコードは空配列(課程指定なし)。"""
    import app.api.syllabus as mod

    calls: list[dict] = []
    monkeypatch.setattr(
        mod,
        "search_syllabi",
        _fake_search_by_program(
            {None: ["A1", "B1", "S1", "G1"], "課程A": ["A1", "S1"], "課程B": ["B1", "S1"]},
            calls,
        ),
    )
    monkeypatch.setattr(mod, "get_masters", _fake_masters(["課程A", "課程B"]))

    resp = client.get("/api/course-targets", params={"year": 2026, "faculty": FACULTY})

    assert resp.status_code == 200
    body = resp.json()
    assert body["offeringYear"] == 2026
    assert body["faculty"] == FACULTY
    assert body["targets"] == {
        "A1": ["課程A"],
        "B1": ["課程B"],
        "S1": ["課程A", "課程B"],
        "G1": [],  # 課程指定なし
    }
    # 学部で絞った全件を1本、課程ごとに1本ずつ引く
    assert [c.get("program") for c in calls] == [None, "課程A", "課程B"]
    assert {c["faculty"] for c in calls} == {FACULTY}


def test_course_targets_has_etag_and_returns_304(monkeypatch):
    """学生データを含まないため ETag で再検証できる(§6.1.3)。"""
    import app.api.syllabus as mod

    monkeypatch.setattr(
        mod, "search_syllabi", _fake_search_by_program({None: ["A1"], "課程A": ["A1"]}, [])
    )
    monkeypatch.setattr(mod, "get_masters", _fake_masters(["課程A"]))

    first = client.get("/api/course-targets", params={"year": 2026, "faculty": FACULTY})
    etag = first.headers["ETag"]
    assert "max-age" in first.headers["Cache-Control"]

    again = client.get(
        "/api/course-targets",
        params={"year": 2026, "faculty": FACULTY},
        headers={"If-None-Match": etag},
    )
    assert again.status_code == 304
    assert again.headers["ETag"] == etag


def test_course_targets_caches_between_requests(monkeypatch):
    """2回目は上流を引き直さない(組み立ては10リクエスト規模になるため)。"""
    import app.api.syllabus as mod

    calls: list[dict] = []
    monkeypatch.setattr(
        mod, "search_syllabi", _fake_search_by_program({None: ["A1"], "課程A": ["A1"]}, calls)
    )
    monkeypatch.setattr(mod, "get_masters", _fake_masters(["課程A"]))

    client.get("/api/course-targets", params={"year": 2026, "faculty": FACULTY})
    n = len(calls)
    client.get("/api/course-targets", params={"year": 2026, "faculty": FACULTY})

    assert len(calls) == n


def test_course_targets_upstream_failure_is_502(monkeypatch):
    """上流に届かないときは 502(§6.1 / §3.4.4)。"""
    import httpx

    import app.api.syllabus as mod

    async def boom(**kwargs):
        raise httpx.RequestError("connect error")

    monkeypatch.setattr(mod, "search_syllabi", boom)
    monkeypatch.setattr(mod, "get_masters", _fake_masters(["課程A"]))

    resp = client.get("/api/course-targets", params={"year": 2026, "faculty": FACULTY})
    assert resp.status_code == 502


@pytest.mark.asyncio
async def test_course_targets_concurrent_requests_build_once(monkeypatch):
    """同時に来た要求は組み立てを1本にまとめる。以前は5件同時で5回組み立てていた。"""
    import asyncio

    import app.api.syllabus as mod

    calls: list[dict] = []
    search = _fake_search_by_program({None: ["A1"], "課程A": ["A1"]}, calls)

    async def slow_search(**kwargs):
        await asyncio.sleep(0.01)  # 組み立て中に次の要求が来るようにする
        return await search(**kwargs)

    monkeypatch.setattr(mod, "search_syllabi", slow_search)
    monkeypatch.setattr(mod, "get_masters", _fake_masters(["課程A"]))

    results = await asyncio.gather(*(mod._targets_payload(2026, FACULTY) for _ in range(5)))

    assert len({etag for _, etag in results}) == 1
    assert [c.get("program") for c in calls] == [None, "課程A"]  # 1回分だけ


@pytest.mark.asyncio
async def test_course_targets_expired_returns_stale_and_refreshes_once(monkeypatch):
    """期限切れでも古い結果をすぐ返し、組み直しは裏で1本だけ走らせる。"""
    import time

    import app.api.syllabus as mod

    key = (2026, FACULTY)
    mod._targets_cache[key] = (b"old", '"old"', time.monotonic() - mod._TARGETS_TTL_SECONDS - 1)
    calls: list[dict] = []
    monkeypatch.setattr(
        mod, "search_syllabi", _fake_search_by_program({None: ["A1"], "課程A": ["A1"]}, calls)
    )
    monkeypatch.setattr(mod, "get_masters", _fake_masters(["課程A"]))

    first = await mod._targets_payload(*key)
    second = await mod._targets_payload(*key)
    assert first == second == (b"old", '"old"')

    await mod._targets_building[key]
    body, etag = await mod._targets_payload(*key)
    assert etag != '"old"'
    assert json.loads(body)["targets"] == {"A1": ["課程A"]}
    assert [c.get("program") for c in calls] == [None, "課程A"]


@pytest.mark.asyncio
async def test_course_targets_refresh_failure_keeps_stale(monkeypatch):
    """組み直しに失敗したら古い結果を使い続け、すぐには組み直しを繰り返さない。"""
    import time

    import httpx

    import app.api.syllabus as mod

    key = (2026, FACULTY)
    mod._targets_cache[key] = (b"old", '"old"', time.monotonic() - mod._TARGETS_TTL_SECONDS - 1)
    attempts = 0

    async def boom(**kwargs):
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(mod, "search_syllabi", boom)
    monkeypatch.setattr(mod, "get_masters", _fake_masters(["課程A"]))

    assert await mod._targets_payload(*key) == (b"old", '"old"')
    with pytest.raises(httpx.ConnectError):
        await mod._targets_building[key]
    assert attempts == 1

    # 失敗の直後に来た要求でも古い結果を返し、組み直しは再試行の間隔まで走らせない
    assert await mod._targets_payload(*key) == (b"old", '"old"')
    assert key not in mod._targets_building
    assert attempts == 1


# ---------------------------------------------------------------------------
# 接続失敗・タイムアウト(httpx.RequestError)は 502。捕まえないと 500 になる
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("attr", "path"),
    [
        ("search_syllabi", "/api/syllabi"),
        ("get_syllabus", "/api/syllabi/B12345"),
        ("get_masters", "/api/masters"),
    ],
)
@pytest.mark.parametrize("error", ["connect", "timeout"])
def test_unreachable_upstream_is_502(monkeypatch, attr, path, error):
    import httpx

    async def mock_unreachable(*args, **kwargs):
        req = httpx.Request("GET", "http://test/")
        if error == "connect":
            raise httpx.ConnectError("connection refused", request=req)
        raise httpx.ReadTimeout("timed out", request=req)

    import app.api.syllabus as mod
    monkeypatch.setattr(mod, attr, mock_unreachable)

    resp = client.get(path)
    assert resp.status_code == 502


# ---------------------------------------------------------------------------
# 入力の検査(上流へ化けた要求を出さない・際限なく引かせない)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/api/syllabi/%2E%2E", "/api/syllabi/X%3Flimit%3D1"])
def test_get_syllabus_rejects_non_code(monkeypatch, path):
    """シラバスコードの形をしない値は api-clean へ送らずに 404 を返す。"""
    import app.agents.tools as tools_mod

    sent: list[str] = []

    class _Client:
        async def get(self, url, **kwargs):
            sent.append(url)
            raise AssertionError("上流へ送ってはならない")

    monkeypatch.setattr(tools_mod, "_get_client", lambda: _Client())

    resp = client.get(path)
    assert resp.status_code == 404
    assert sent == []


@pytest.mark.parametrize("params", [{"limit": 501}, {"limit": 0}, {"offset": -1}])
def test_search_syllabi_rejects_out_of_range_paging(monkeypatch, params):
    """`limit` は1〜500、`offset` は0以上。範囲外は上流へ送らず 422。"""
    import app.api.syllabus as mod

    async def mock_search(**kwargs):
        raise AssertionError("上流へ送ってはならない")

    monkeypatch.setattr(mod, "search_syllabi", mock_search)
    assert client.get("/api/syllabi", params=params).status_code == 422


@pytest.mark.parametrize(
    "params", [{"year": 2025, "faculty": FACULTY}, {"year": 2026, "faculty": "理工学部"}]
)
def test_course_targets_rejects_other_year_or_faculty(monkeypatch, params):
    """参照する開講年度・対象学部以外の組は組み立てずに 404(キャッシュも作らない)。"""
    import app.api.syllabus as mod

    async def mock_search(**kwargs):
        raise AssertionError("上流へ送ってはならない")

    monkeypatch.setattr(mod, "search_syllabi", mock_search)
    monkeypatch.setattr(mod, "get_masters", mock_search)

    assert client.get("/api/course-targets", params=params).status_code == 404
    assert mod._targets_cache == {}
