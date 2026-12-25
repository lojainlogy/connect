"""Nearby healthcare discovery. 100% free: no API key, no billing.

Data: OpenStreetMap, through two free public services
  * Nominatim  - turns a typed place name into coordinates
  * Overpass   - lists healthcare places around a point (tries several public servers)
Both are community-run, so this module is deliberately polite and tolerant:
  * a per-visitor rate limit, one geocode per ~1.1 s, and at most 2 simultaneous Overpass requests
  * several Overpass servers tried in turn, with generous time limits
  * an in-memory cache: fresh for 15 minutes, and served as "saved results" (up to 24 h) if every server is down
Every result also gets plain Google Maps links. Those are ordinary web links (no API, no key, no cost).
"""
import json
import logging
import math
import os
import threading
import time
import urllib.parse
import urllib.request

from .security import limiter
from .web import ApiError, client_ip, route

logger = logging.getLogger(__name__)

NOMINATIM_URL = os.getenv("MEDIMAGING_NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
_DEFAULT_OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
# Optional operator override (comma separated). Never built from user input.
OVERPASS_URLS = tuple(u.strip() for u in os.getenv("MEDIMAGING_OVERPASS_URLS", "").split(",") if u.strip()) or _DEFAULT_OVERPASS_URLS

USER_AGENT = "MedImaging-Educational-Healthcare-Directory/1.1 (student capstone project)"
GEOCODE_TIMEOUT_SECONDS = 12
OVERPASS_QUERY_TIMEOUT = 25          # seconds the Overpass server may spend on the query
OVERPASS_HTTP_TIMEOUT = 28           # seconds we wait for each server to answer
OVERPASS_TOTAL_BUDGET = 50           # stop trying more servers after this many seconds in total
OVERPASS_MAX_ELEMENTS = 1000
CACHE_FRESH_SECONDS = int(os.getenv("MEDIMAGING_NEARBY_FRESH_SECONDS", str(15 * 60)))
CACHE_STALE_SECONDS = 24 * 60 * 60
CACHE_MAX_ENTRIES = 300
PER_IP_PER_MINUTE = int(os.getenv("MEDIMAGING_NEARBY_PER_IP_PER_MINUTE", "12"))

_geocode_cache = {}
_geocode_lock = threading.Lock()
_last_geocode = 0.0
_search_cache = {}                     # key -> {"data": parsed Overpass JSON, "saved_at": monotonic seconds}
_search_cache_lock = threading.Lock()
_upstream_slots = threading.BoundedSemaphore(2)   # be gentle with the free public Overpass servers


def _get_json(url, timeout=20):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _geocode(area):
    global _last_geocode
    key = area.casefold().strip()
    if key in _geocode_cache:
        return _geocode_cache[key]
    with _geocode_lock:
        if key in _geocode_cache:
            return _geocode_cache[key]
        delay = 1.1 - (time.monotonic() - _last_geocode)   # Nominatim's policy: at most one request per second
        if delay > 0:
            time.sleep(delay)
        params = urllib.parse.urlencode({"q": area, "format": "jsonv2", "limit": 1, "accept-language": "en"})
        try:
            results = _get_json(NOMINATIM_URL + "?" + params, timeout=GEOCODE_TIMEOUT_SECONDS)
        except Exception as exc:
            logger.warning("Nominatim lookup failed: %s", exc)
            raise ApiError(503, "Location lookup is temporarily unavailable. You can try again or use your device location.")
        finally:
            _last_geocode = time.monotonic()
        if not isinstance(results, list) or not results:
            raise ApiError(404, "Location not found. Try a more specific city, town, village or district name.")
        try:
            point = (float(results[0]["lat"]), float(results[0]["lon"]))
        except (KeyError, TypeError, ValueError):
            raise ApiError(502, "Location lookup returned an unexpected answer. Please try again.")
        if len(_geocode_cache) > 2000:
            _geocode_cache.clear()
        _geocode_cache[key] = point
        return point


def _distance_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _category(tags):
    amenity = tags.get("amenity", "").lower()
    healthcare = tags.get("healthcare", "").lower()
    emergency = tags.get("emergency", "").lower()
    specialty = (tags.get("healthcare:speciality", "") + " " + tags.get("healthcare:specialty", "")).lower()
    if amenity == "hospital" or healthcare == "hospital":
        return "Hospitals"
    if amenity == "pharmacy" or healthcare == "pharmacy":
        return "Pharmacies"
    if amenity == "dentist" or healthcare == "dentist":
        return "Dentists & dental clinics"
    if amenity in ("blood_bank", "blood_donation") or healthcare in ("blood_bank", "blood_donation"):
        return "Blood banks & donation centres"
    if amenity == "laboratory" or healthcare in ("laboratory", "sample_collection", "blood_test", "pathology"):
        return "Medical laboratories & blood testing"
    if healthcare in ("radiology", "diagnostic_radiology") or "radiology" in specialty or "medical_imaging" in specialty:
        return "Diagnostic imaging & radiology"
    if healthcare in ("optometrist", "optician", "ophthalmologist") or any(x in specialty for x in ("eye", "ophthalm")):
        return "Eye care & opticians"
    if healthcare in ("physiotherapist", "physical_therapy"):
        return "Physiotherapy"
    if healthcare == "rehabilitation":
        return "Rehabilitation centres"
    if healthcare in ("psychotherapist", "psychiatrist", "mental_health"):
        return "Mental health services"
    if healthcare == "dialysis":
        return "Dialysis centres"
    if healthcare in ("midwife", "maternity"):
        return "Maternity & midwifery"
    if healthcare in ("nurse", "nursing"):
        return "Nursing services"
    if healthcare == "vaccination":
        return "Vaccination services"
    if healthcare in ("doctor", "doctors", "general") or amenity == "doctors":
        return "Doctors & GPs"
    if healthcare == "specialist":
        return "Specialist doctors"
    if amenity == "clinic" or healthcare in ("clinic", "health_centre", "health_center", "centre", "center"):
        return "Clinics & medical centres"
    if emergency == "ambulance_station":
        return "Emergency & ambulance services"
    return "Other healthcare services"


def _address(tags):
    parts = []
    number, street = tags.get("addr:housenumber", ""), tags.get("addr:street", "")
    if street:
        parts.append((number + " " + street).strip())
    for key in ("addr:neighbourhood", "addr:suburb", "addr:quarter", "addr:city", "addr:town", "addr:village", "addr:state", "addr:postcode"):
        value = tags.get(key)
        if value and value not in parts:
            parts.append(value)
    return ", ".join(parts) if parts else "Address not listed in OpenStreetMap"


def _query(lat, lon, radius_m):
    selectors = [
        'nwr(around:{r},{lat},{lon})["healthcare"];',
        'nwr(around:{r},{lat},{lon})["healthcare:speciality"];',
        'nwr(around:{r},{lat},{lon})["healthcare:specialty"];',
        'nwr(around:{r},{lat},{lon})["amenity"~"^(hospital|clinic|doctors|dentist|pharmacy|laboratory|blood_bank|blood_donation)$"];',
        'nwr(around:{r},{lat},{lon})["emergency"="ambulance_station"];',
    ]
    body = "".join(s.format(r=radius_m, lat=lat, lon=lon) for s in selectors)
    return f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT}];(" + body + f");out center tags {OVERPASS_MAX_ELEMENTS};"


def _cache_key(lat, lon, radius_m):
    return (round(float(lat), 3), round(float(lon), 3), int(radius_m))   # ~100 m: GPS jitter shares one entry


def _cached_search(key):
    with _search_cache_lock:
        entry = _search_cache.get(key)
        if not entry:
            return None
        return entry["data"], max(0, time.monotonic() - entry["saved_at"])


def _save_search(key, data):
    with _search_cache_lock:
        if len(_search_cache) >= CACHE_MAX_ENTRIES:
            _search_cache.pop(min(_search_cache, key=lambda k: _search_cache[k]["saved_at"]), None)
        _search_cache[key] = {"data": data, "saved_at": time.monotonic()}


def _overpass(lat, lon, radius_m):
    """Return (data, from_cache, cache_age_seconds)."""
    key = _cache_key(lat, lon, radius_m)
    cached = _cached_search(key)
    if cached and cached[1] <= CACHE_FRESH_SECONDS:
        return cached[0], True, int(cached[1])

    payload = urllib.parse.urlencode({"data": _query(lat, lon, radius_m)}).encode("utf-8")
    failures, started = [], time.monotonic()
    if not _upstream_slots.acquire(timeout=20):
        failures.append("too many searches already running")
    else:
        try:
            for index, endpoint in enumerate(OVERPASS_URLS):
                if index and time.monotonic() - started > OVERPASS_TOTAL_BUDGET:
                    failures.append("time budget used up")
                    break
                try:
                    request = urllib.request.Request(endpoint, data=payload, method="POST", headers={
                        "User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
                    with urllib.request.urlopen(request, timeout=OVERPASS_HTTP_TIMEOUT) as response:
                        data = json.loads(response.read().decode("utf-8"))
                    if not isinstance(data, dict) or not isinstance(data.get("elements", []), list):
                        raise ValueError("Unexpected Overpass response format")
                    # Overpass reports a query that ran out of time or memory inside a normally-shaped answer.
                    remark = str(data.get("remark", ""))
                    if remark and ("timed out" in remark.lower() or "out of memory" in remark.lower()):
                        raise ValueError("Overpass remark: " + remark[:120])
                    _save_search(key, data)
                    return data, False, 0
                except Exception as exc:
                    failures.append(f"{endpoint}: {exc}")
                    logger.warning("Overpass endpoint %s failed: %s", endpoint, exc)
        finally:
            _upstream_slots.release()

    # Live servers are down or busy: serve clearly marked saved results if we have any.
    if cached and cached[1] <= CACHE_STALE_SECONDS:
        return cached[0], True, int(cached[1])
    logger.error("All Overpass endpoints failed: %s", "; ".join(failures))
    raise ApiError(503, "The free public map-search servers are busy or unreachable right now. Please retry in a minute, "
                        "or try a smaller radius. If you searched this exact area earlier, saved results are shown automatically.")


def _external_links(lat, lon):
    """Plain web links: no API, no key, no cost."""
    place = urllib.parse.urlencode({"api": 1, "query": f"{lat},{lon}"})
    route_q = urllib.parse.urlencode({"api": 1, "destination": f"{lat},{lon}"})
    return (f"https://www.google.com/maps/search/?{place}", f"https://www.google.com/maps/dir/?{route_q}")


@route("/api/nearby/providers", methods=("GET",), public=True)
def nearby_providers(request, user):
    if not limiter.allow(f"nearby:{client_ip(request)}", PER_IP_PER_MINUTE):
        raise ApiError(429, "Too many searches. Please wait a minute and try again.")
    q = request.query_params
    area = "".join(ch for ch in (q.get("area") or "") if ch.isprintable()).strip()[:160]
    try:
        lat = float(q["lat"]) if q.get("lat") else None
        lon = float(q["lon"]) if q.get("lon") else None
        radius_km = min(30.0, max(1.0, float(q.get("radius", "10"))))
    except ValueError:
        raise ApiError(400, "Invalid location or search radius.")
    if (lat is None) != (lon is None) or (lat is None and len(area) < 2):
        raise ApiError(400, "Enter a city, town, village or district, or allow location access.")
    if lat is None:
        lat, lon = _geocode(area)
    if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180) or not math.isfinite(radius_km):
        raise ApiError(400, "Invalid coordinates.")

    data, from_cache, cache_age = _overpass(lat, lon, int(radius_km * 1000))
    elements = data.get("elements", [])
    found = {}
    for element in elements:
        tags = element.get("tags") or {}
        name = tags.get("name") or tags.get("name:en") or tags.get("official_name")
        if not name:
            continue
        point = element.get("center") or element
        try:
            item_lat, item_lon = float(point["lat"]), float(point["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        distance = _distance_km(lat, lon, item_lat, item_lon)
        if distance > radius_km + 0.1:
            continue
        osm_type, osm_id = element.get("type", "node"), element.get("id")
        google_url, google_directions = _external_links(item_lat, item_lon)
        found[f"{osm_type}/{osm_id}"] = {
            "id": f"{osm_type}/{osm_id}", "name": name, "address": _address(tags), "lat": item_lat, "lon": item_lon,
            "distance_km": round(distance, 2), "category": _category(tags),
            "maps_url": f"https://www.openstreetmap.org/{osm_type}/{osm_id}",
            "directions_url": f"https://www.openstreetmap.org/directions?to={item_lat}%2C{item_lon}",
            "google_maps_url": google_url, "google_directions_url": google_directions, "source": "OpenStreetMap",
        }

    providers = sorted(found.values(), key=lambda item: item["distance_km"])
    notice = ("Listings come from OpenStreetMap volunteers. They are not verified by MedImaging, coverage and addresses may be "
              "incomplete, and a listing is not necessarily a licensed clinician. Confirm details before visiting.")
    if len(elements) >= OVERPASS_MAX_ELEMENTS:
        notice += " This area has a very large number of listings; use a smaller radius to see every nearby place."
    if from_cache and cache_age > CACHE_FRESH_SECONDS:
        notice += f" Showing saved results ({max(1, cache_age // 60)} minute(s) old) because live data could not be refreshed."
    return {
        "source": "OpenStreetMap", "count": len(providers), "providers": providers[:200], "center": {"lat": lat, "lon": lon},
        "cached": from_cache, "cache_age_seconds": cache_age, "stale": bool(from_cache and cache_age > CACHE_FRESH_SECONDS), "notice": notice,
    }
