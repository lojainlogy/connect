// Healthcare directory: free map (MapLibre + OpenFreeMap) and free OpenStreetMap search results.
// No API key, no billing. Each result also links to Google Maps through ordinary web links.
import { h, clear, icon } from "./core.js";

const CATEGORIES = [
  "All healthcare services", "Doctors & GPs", "Specialist doctors",
  "Clinics & medical centres", "Hospitals", "Emergency & ambulance services",
  "Medical laboratories & blood testing", "Diagnostic imaging & radiology",
  "Pharmacies", "Blood banks & donation centres", "Dentists & dental clinics",
  "Eye care & opticians", "Physiotherapy", "Rehabilitation centres",
  "Mental health services", "Dialysis centres", "Maternity & midwifery",
  "Nursing services", "Vaccination services", "Other healthcare services"
];

// Only follow https links to OpenStreetMap or Google Maps, even though the server builds them itself.
function safeUrl(url) {
  try {
    const u = new URL(url), host = u.hostname.toLowerCase();
    const ok = host === "openstreetmap.org" || host.endsWith(".openstreetmap.org") || host === "google.com" || host.endsWith(".google.com");
    return u.protocol === "https:" && ok ? u.href : null;
  } catch { return null; }
}

export function nearbyFinder({ patient = false, hospital = false } = {}) {
  const root = h("section", { class: "card nearby-card", style: { margin: "1rem 0" } });
  const area = h("input", { type: "search", maxlength: 160, placeholder: "Enter a city, town, village or district", "aria-label": "Search location",
    onkeydown: (e) => { if (e.key === "Enter") areaSearch(); } });
  const radius = h("select", { "aria-label": "Search radius" }, [3, 5, 10, 20, 30].map((k) => h("option", { value: k, selected: k === 10 }, `${k} km radius`)));
  const category = h("select", { "aria-label": "Category" }, CATEGORIES.map((name, i) => h("option", { value: i === 0 ? "" : name }, name)));
  const status = h("div", { class: "muted small", style: { margin: ".75rem 0" }, role: "status", "aria-live": "polite" });
  const mapNote = h("div", { class: "muted small hide" });
  const mapBox = h("div", { class: "hide", style: { width: "100%", height: "390px", minHeight: "300px", borderRadius: "12px", margin: "1rem 0", background: "#e8eef0", overflow: "hidden" } });
  const results = h("div", { class: "grid g2" });
  const locate = h("button", { class: "btn teal sm", type: "button", onclick: geoSearch }, icon("map-pin"), "Use my location");
  const search = h("button", { class: "btn primary sm", type: "button", onclick: areaSearch }, icon("search"), "Search area");
  root.append(
    h("h3", null, hospital ? "Discover nearby healthcare providers" : "Find nearby healthcare providers"),
    h("p", { class: "muted small" }, "Search named healthcare services in cities, towns, villages and districts. Free OpenStreetMap listings, not verified by MedImaging."),
    h("div", { class: "row" }, area, radius, category, search, locate),
    h("p", { class: "muted small", style: { margin: ".4rem 0 0" } },
      "\"Use my location\" sends your approximate position (about 100 m) to this server and to the free OpenStreetMap search services. MedImaging does not save it."),
    status, mapNote, mapBox, h("h3", null, "Healthcare search results"), results
  );

  let map = null, markers = [], lastItems = [], lastSearch = null, seq = 0;

  function initMap(center) {
    if (!window.maplibregl) {
      mapNote.textContent = "The map could not be loaded (check your internet connection). The results list below still works.";
      mapNote.classList.remove("hide"); mapBox.classList.add("hide");
      return false;
    }
    mapNote.classList.add("hide"); mapBox.classList.remove("hide");
    if (!map) {
      map = new window.maplibregl.Map({
        container: mapBox, style: "https://tiles.openfreemap.org/styles/liberty",
        center: [center.lon, center.lat], zoom: 12, attributionControl: true
      });
      map.addControl(new window.maplibregl.NavigationControl(), "top-right");
      map.on("error", () => { mapNote.textContent = "The map provider had a problem. The results list below is not affected."; mapNote.classList.remove("hide"); });
    } else {
      map.jumpTo({ center: [center.lon, center.lat], zoom: 12 });
      requestAnimationFrame(() => map.resize());
    }
    return true;
  }

  function clearMarkers() { markers.forEach((m) => m.remove()); markers = []; }

  function link(label, url, cls = "btn sm", withIcon = false) {
    const href = safeUrl(url);
    return href ? h("a", { class: cls, href, target: "_blank", rel: "noopener noreferrer" }, withIcon ? icon("map-pin") : null, label) : null;
  }

  function popupContent(item) {
    const box = document.createElement("div");
    const name = document.createElement("strong"); name.textContent = item.name;
    const type = document.createElement("div"); type.textContent = item.category;
    const address = document.createElement("div"); address.textContent = item.address;
    const distance = document.createElement("div"); distance.textContent = `${item.distance_km} km away`;
    box.append(name, type, address, distance);
    const gm = safeUrl(item.google_maps_url);
    if (gm) { const a = document.createElement("a"); a.href = gm; a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = "Open in Google Maps"; box.append(a); }
    return box;
  }

  function renderResults() {
    clear(results); clearMarkers();
    const selected = category.value;
    const visible = selected ? lastItems.filter((x) => x.category === selected) : lastItems;
    if (!visible.length) {
      results.append(h("p", { class: "muted" }, lastItems.length ? "No results in this category." : "No named listings found. Try a wider radius or another nearby area."));
      return;
    }
    visible.forEach((item) => {
      if (map && window.maplibregl && item.lat != null && item.lon != null) {
        markers.push(new window.maplibregl.Marker({ color: "#0d9488" }).setLngLat([item.lon, item.lat])
          .setPopup(new window.maplibregl.Popup({ offset: 24 }).setDOMContent(popupContent(item))).addTo(map));
      }
      results.append(h("div", { class: "card" },
        h("h4", null, item.name), h("span", { class: "badge b-teal" }, item.category),
        h("p", { class: "muted small" }, item.address), h("p", { class: "muted small" }, `${item.distance_km} km away`),
        h("div", { class: "row", style: { marginTop: ".5rem" } },
          link("Open in Google Maps", item.google_maps_url, "btn sm", true), link("Directions", item.google_directions_url, "btn sm ghost"),
          link("OpenStreetMap", item.maps_url, "btn sm ghost"))));
    });
    if (map && window.maplibregl && visible.length) {
      if (visible.length === 1) map.flyTo({ center: [visible[0].lon, visible[0].lat], zoom: 14 });
      else {
        const bounds = new window.maplibregl.LngLatBounds();
        visible.forEach((x) => bounds.extend([x.lon, x.lat]));
        map.fitBounds(bounds, { padding: 45, maxZoom: 14, duration: 400 });
      }
    }
  }

  async function run(params, label) {
    const mine = ++seq;
    lastSearch = params;
    status.textContent = `Searching healthcare providers near ${label}... this can take up to a minute on the free servers.`;
    search.disabled = locate.disabled = true;
    try {
      const query = new URLSearchParams({ ...params, radius: radius.value });
      const response = await fetch(`/api/nearby/providers?${query.toString()}`, { credentials: "same-origin" });
      let data = null;
      try { data = await response.json(); } catch { /* non-JSON error page */ }
      if (mine !== seq) return;   // a newer search replaced this one
      if (!response.ok) throw new Error((data && data.error) || `Search failed (${response.status}).`);
      lastItems = data.providers || [];
      initMap(data.center);
      renderResults();
      status.textContent = `${data.stale ? "Showing saved results. " : ""}Found ${data.count} named listing(s) within ${radius.value} km. ${data.notice || ""}`;
    } catch (error) {
      if (mine !== seq) return;
      status.textContent = error.message || "Could not retrieve healthcare listings. Please try again.";
    } finally {
      if (mine === seq) search.disabled = locate.disabled = false;
    }
  }

  function areaSearch() {
    const place = area.value.trim();
    if (place.length < 2) { status.textContent = "Enter a city, town, village or district, or use your location."; return; }
    run({ area: place }, place);
  }

  function geoSearch() {
    if (!navigator.geolocation) { status.textContent = "Location access is unavailable. Search by area instead."; return; }
    status.textContent = "Waiting for location permission...";
    navigator.geolocation.getCurrentPosition(
      (p) => run({ lat: p.coords.latitude.toFixed(3), lon: p.coords.longitude.toFixed(3) }, "your location"),   // ~100 m precision
      (e) => { status.textContent = e.code === 1 ? "Location permission denied. Enter an area manually." : "Could not get your location. Search by area instead."; },
      { enableHighAccuracy: false, timeout: 12000, maximumAge: 60000 }
    );
  }

  category.addEventListener("change", renderResults);
  radius.addEventListener("change", () => { if (lastSearch) run(lastSearch, lastSearch.area || "your location"); });
  return root;
}

export function page(role) {
  return h("div", { class: "page" }, h("div", null,
    h("h1", null, "Nearby healthcare providers"),
    h("p", { class: "muted" }, role === "hospital" ? "Discover nearby providers; invite registered doctors through your hospital tools." : "Browse external healthcare listings. External listings cannot receive MedImaging cases until they register."),
    nearbyFinder({ hospital: role === "hospital" })
  ));
}
