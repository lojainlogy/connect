"""Nearby search tests against local FAKE Nominatim and Overpass servers (no internet, no keys)."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAT, LON = 30.0444, 31.2357  # Cairo; 0.009 degrees of latitude is about 1 km


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def el(i, name, dlat=0.0, tags=None, kind="node"):
    t = {"name": name} if name else {}
    t.update(tags or {})
    return {"type": kind, "id": i, "lat": LAT + dlat, "lon": LON, "tags": t}


ELEMENTS = [
    el(1, "One Km Pharmacy", 0.009, {"amenity": "pharmacy"}),
    el(2, "Three Km Hospital", 0.027, {"amenity": "hospital", "addr:street": "Nile St", "addr:housenumber": "5", "addr:city": "Cairo"}),
    el(3, "Far Clinic", 0.225, {"amenity": "clinic"}),                    # about 25 km
    el(4, None, 0.001, {"amenity": "clinic"}),                            # nameless: dropped
    {"type": "way", "id": 9, "center": {"lat": LAT + 0.018, "lon": LON}, "tags": {"name": "Way Lab", "amenity": "laboratory"}},
    el(5, "Imaging <b>Centre</b>", 0.012, {"healthcare": "radiology"}),
]


class Fake:
    """One Overpass-like server. mode: ok | down | empty-remark."""
    def __init__(self, mode="ok", elements=ELEMENTS):
        self.mode, self.elements, self.calls = mode, elements, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _send(self, code, payload):
                data = json.dumps(payload).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

            def do_GET(self):  # Nominatim
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                outer.calls.append({"kind": "geocode", "q": q.get("q", [""])[0], "ua": self.headers.get("User-Agent", "")})
                name = q.get("q", [""])[0].lower()
                if "nowhere" in name: return self._send(200, [])
                if "geofail" in name: return self._send(500, {"error": "boom"})
                self._send(200, [{"lat": str(LAT), "lon": str(LON), "display_name": name}])

            def do_POST(self):  # Overpass
                body = urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
                outer.calls.append({"kind": "overpass", "data": body.get("data", [""])[0], "ua": self.headers.get("User-Agent", "")})
                if outer.mode == "down": return self._send(504, {"error": "gateway timeout"})
                if outer.mode == "remark": return self._send(200, {"elements": [], "remark": "runtime error: Query timed out in \"query\""})
                self._send(200, {"elements": outer.elements})

        self.port = free_port()
        self.httpd = HTTPServer(("127.0.0.1", self.port), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def geo_url(self): return f"http://127.0.0.1:{self.port}/search"
    @property
    def op_url(self): return f"http://127.0.0.1:{self.port}/api/interpreter"
    def overpass_calls(self): return [c for c in self.calls if c["kind"] == "overpass"]


def start_backend(geo, overpass_urls, per_ip=1000, fresh=None):
    data = tempfile.mkdtemp()
    env = {**os.environ, "MEDIMAGING_DATA": data, "PYTHONPATH": str(ROOT), "MEDIMAGING_NOMINATIM_URL": geo,
           "MEDIMAGING_OVERPASS_URLS": ",".join(overpass_urls), "MEDIMAGING_NEARBY_PER_IP_PER_MINUTE": str(per_ip)}
    if fresh is not None: env["MEDIMAGING_NEARBY_FRESH_SECONDS"] = str(fresh)
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app", "--port", str(port), "--log-level", "warning"], cwd=ROOT, env=env)
    base = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try: urllib.request.urlopen(base + "/api/health", timeout=1); break
        except Exception: time.sleep(0.25)
    return base, proc


def get(base, path, params=None):
    url = base + path + ("?" + urllib.parse.urlencode(params) if params else "")
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            raw = r.read(); return r.status, json.loads(raw), raw.decode()
    except urllib.error.HTTPError as e:
        raw = e.read(); return e.code, json.loads(raw), raw.decode()


@pytest.fixture(scope="module")
def env():
    fake = Fake()
    base, proc = start_backend(fake.geo_url, [fake.op_url])
    yield fake, base
    proc.terminate()


def test_location_search_filters_sorts_categorizes_and_links(env):
    fake, base = env
    s, d, raw = get(base, "/api/nearby/providers", {"lat": LAT, "lon": LON, "radius": 10})
    assert s == 200 and d["source"] == "OpenStreetMap"
    names = [p["name"] for p in d["providers"]]
    assert names == ["One Km Pharmacy", "Imaging <b>Centre</b>", "Way Lab", "Three Km Hospital"]  # sorted; far and nameless removed
    by = {p["name"]: p for p in d["providers"]}
    assert by["One Km Pharmacy"]["distance_km"] == pytest.approx(1.0, abs=0.05)
    assert by["One Km Pharmacy"]["category"] == "Pharmacies" and by["Three Km Hospital"]["category"] == "Hospitals"
    assert by["Way Lab"]["category"] == "Medical laboratories & blood testing"      # way with "center"
    assert by["Imaging <b>Centre</b>"]["category"] == "Diagnostic imaging & radiology"
    assert by["Three Km Hospital"]["address"] == "5 Nile St, Cairo"
    assert by["One Km Pharmacy"]["address"] == "Address not listed in OpenStreetMap"
    for p in d["providers"]:
        assert p["maps_url"].startswith("https://www.openstreetmap.org/")
        assert p["google_maps_url"].startswith("https://www.google.com/maps/search/?api=1&query=")
        assert p["google_directions_url"].startswith("https://www.google.com/maps/dir/?api=1&destination=")
    assert "AIza" not in raw and "key=" not in raw


def test_overpass_query_and_user_agent(env):
    fake, base = env
    get(base, "/api/nearby/providers", {"lat": "31.5", "lon": "29.9", "radius": 5})
    call = fake.overpass_calls()[-1]
    assert "around:5000,31.5,29.9" in call["data"] and "[out:json]" in call["data"] and "MedImaging" in call["ua"]


def test_area_search_geocodes_and_caches_geocode(env):
    fake, base = env
    s, d, _ = get(base, "/api/nearby/providers", {"area": "Giza"})
    assert s == 200 and d["center"] == {"lat": LAT, "lon": LON} and d["count"] == 4
    n = len([c for c in fake.calls if c["kind"] == "geocode"])
    get(base, "/api/nearby/providers", {"area": "giza"})
    assert len([c for c in fake.calls if c["kind"] == "geocode"]) == n   # same place name: no second Nominatim call


def test_place_not_found_and_geocoder_down(env):
    fake, base = env
    s, d, _ = get(base, "/api/nearby/providers", {"area": "nowhere land"})
    assert s == 404 and "not found" in d["error"].lower()
    s, d, _ = get(base, "/api/nearby/providers", {"area": "geofail town"})
    assert s == 503


@pytest.mark.parametrize("params", [{}, {"lat": "30"}, {"lon": "31"}, {"lat": "91", "lon": "0"}, {"lat": "0", "lon": "181"},
                                    {"lat": "nan", "lon": "1"}, {"lat": "abc", "lon": "1"}, {"area": "x"}, {"area": "  "},
                                    {"lat": "1", "lon": "1", "radius": "abc"}])
def test_input_validation(env, params):
    fake, base = env
    before = len(fake.calls)
    assert get(base, "/api/nearby/providers", params)[0] == 400
    assert len(fake.calls) == before  # invalid requests never reach the free servers


def test_radius_is_clamped(env):
    fake, base = env
    get(base, "/api/nearby/providers", {"lat": "10", "lon": "10", "radius": "500"})
    assert "around:30000," in fake.overpass_calls()[-1]["data"]


def test_identical_searches_are_cached(env):
    fake, base = env
    params = {"lat": "29.9", "lon": "31.1", "radius": 5}
    a = get(base, "/api/nearby/providers", params)[1]
    n = len(fake.overpass_calls())
    b = get(base, "/api/nearby/providers", params)[1]
    assert a["cached"] is False and b["cached"] is True and len(fake.overpass_calls()) == n and a["providers"] == b["providers"]


def test_falls_back_to_next_overpass_server_and_handles_timeout_remark():
    bad, slow, good = Fake("down"), Fake("remark"), Fake()
    base, proc = start_backend(good.geo_url, [bad.op_url, slow.op_url, good.op_url])
    try:
        s, d, _ = get(base, "/api/nearby/providers", {"lat": LAT, "lon": LON})
        assert s == 200 and d["count"] == 4 and d["stale"] is False
        assert len(bad.overpass_calls()) == 1 and len(slow.overpass_calls()) == 1 and len(good.overpass_calls()) == 1
    finally:
        proc.terminate()


def test_all_servers_down_gives_503_without_internal_detail():
    bad = Fake("down")
    base, proc = start_backend(bad.geo_url, [bad.op_url, f"http://127.0.0.1:{free_port()}/api/interpreter"])
    try:
        s, d, raw = get(base, "/api/nearby/providers", {"lat": LAT, "lon": LON})
        assert s == 503 and "busy or unreachable" in d["error"] and "127.0.0.1" not in raw and "Traceback" not in raw
    finally:
        proc.terminate()


def test_saved_results_are_served_when_servers_go_down():
    fake = Fake()
    base, proc = start_backend(fake.geo_url, [fake.op_url], fresh=0)   # nothing counts as fresh, so it must retry upstream
    try:
        a = get(base, "/api/nearby/providers", {"lat": LAT, "lon": LON})[1]
        assert a["count"] == 4 and a["stale"] is False
        fake.mode = "down"
        time.sleep(1.1)
        s, b, _ = get(base, "/api/nearby/providers", {"lat": LAT, "lon": LON})
        assert s == 200 and b["stale"] is True and b["count"] == 4 and "saved results" in b["notice"].lower()
    finally:
        proc.terminate()


def test_per_ip_rate_limit():
    fake = Fake()
    base, proc = start_backend(fake.geo_url, [fake.op_url], per_ip=12)
    try:
        codes = [get(base, "/api/nearby/providers", {"lat": LAT, "lon": LON})[0] for _ in range(14)]
        assert codes[:12] == [200] * 12 and codes[12:] == [429, 429]
        assert len(fake.overpass_calls()) == 1
    finally:
        proc.terminate()


def test_no_google_key_or_paid_api_anywhere():
    banned = ("googleapis", "places:searchtext", "x-goog-api-key", "google_maps_api_key", "maps.google.com/maps/api")
    for f in list((ROOT / "backend").rglob("*.py")) + list((ROOT / "frontend").rglob("*.js")) + [ROOT / "frontend" / "index.html", ROOT / "render.yaml"]:
        text = f.read_text().lower()
        assert not any(b in text for b in banned), f


def test_csp_allows_only_the_free_map_hosts():
    main_py = (ROOT / "backend" / "app" / "main.py").read_text()
    assert "tiles.openfreemap.org" in main_py and "unpkg.com" in main_py
    assert "google" not in main_py.lower()
