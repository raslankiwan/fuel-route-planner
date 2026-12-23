/* Planner page: builds a request for the public API and draws the result. */
(function () {
  "use strict";
  const MAX_STOPS = 10;
  const $ = (id) => document.getElementById(id);
  const map = FuelMap.createMap("map");
  const draftLayer = L.layerGroup().addTo(map);
  let planLayer = null;
  let clickMode = "start";
  // Points chosen on the map are sent as {lat, lon}; typed text is sent as "City, ST".
  const picked = new WeakMap();

  // ---- Inputs -------------------------------------------------------------
  function stopInputs() { return Array.from(document.querySelectorAll("#stops input")); }

  function addStop(value) {
    if (stopInputs().length >= MAX_STOPS) return null;
    const row = document.createElement("div");
    row.className = "row";
    row.innerHTML = `<input type="text" list="places" autocomplete="off" placeholder="Stop, e.g. Omaha, NE">
      <button type="button" title="Remove stop">✕</button>`;
    row.querySelector("button").onclick = () => { row.remove(); renumberStops(); drawDraft(); };
    $("stops").appendChild(row);
    renumberStops();
    const input = row.querySelector("input");
    wireInput(input);
    if (value) input.value = value;
    return input;
  }

  function renumberStops() {
    stopInputs().forEach((input, i) => (input.placeholder = `Stop ${i + 1}, e.g. Omaha, NE`));
    $("add-stop").disabled = stopInputs().length >= MAX_STOPS;
  }

  let searchTimer = null;
  function wireInput(input) {
    input.addEventListener("input", () => {
      picked.delete(input);
      clearTimeout(searchTimer);
      const q = input.value.trim();
      if (q.length < 2) return;
      searchTimer = setTimeout(async () => {
        const res = await fetch(`/api/v1/places/?q=${encodeURIComponent(q)}&limit=10`);
        if (!res.ok) return;
        const data = await res.json();
        $("places").innerHTML = data.results.map((p) => `<option value="${FuelMap.esc(p.label)}">`).join("");
      }, 150);
    });
    input.addEventListener("change", drawDraft);
  }
  wireInput($("start"));
  wireInput($("finish"));
  $("add-stop").onclick = () => addStop()?.focus();
  $("fuel").oninput = () => ($("fuel-value").textContent = $("fuel").value);

  // ---- Map clicks ---------------------------------------------------------
  document.querySelectorAll("#click-mode button").forEach((btn) => {
    btn.onclick = () => {
      clickMode = btn.dataset.mode;
      document.querySelectorAll("#click-mode button").forEach((b) => b.classList.toggle("on", b === btn));
    };
  });

  map.on("click", async (e) => {
    const lat = +e.latlng.lat.toFixed(5), lon = +e.latlng.lng.toFixed(5);
    const res = await fetch(`/api/v1/places/nearest/?lat=${lat}&lon=${lon}`);
    const data = await res.json();
    if (!res.ok) { showAlert(data.detail || "That point is outside the USA."); return; }
    showAlert("");
    let input;
    if (clickMode === "start") input = $("start");
    else if (clickMode === "finish") input = $("finish");
    else input = addStop();
    if (!input) { showAlert(`At most ${MAX_STOPS} stops.`); return; }
    input.value = data.label;
    picked.set(input, { lat, lon });
    drawDraft();
  });

  function drawDraft() {
    draftLayer.clearLayers();
    const pts = [["start", $("start")], ...stopInputs().map((i) => ["stop", i]), ["finish", $("finish")]];
    pts.forEach(([kind, input], i) => {
      const p = picked.get(input);
      if (p) L.circleMarker([p.lat, p.lon], { radius: 7, color: kind === "start" ? "#16a34a" : kind === "finish" ? "#dc2626" : "#7c3aed" })
        .bindTooltip(input.value).addTo(draftLayer);
    });
  }

  // ---- Submit -------------------------------------------------------------
  function locationValue(input) { return picked.get(input) || input.value.trim(); }

  function showAlert(msg) { $("alert").innerHTML = msg ? `<div class="alert">${FuelMap.esc(msg)}</div>` : ""; }

  function showFieldErrors(detail) {
    document.querySelectorAll("[data-error]").forEach((el) => (el.textContent = ""));
    if (typeof detail !== "object" || detail === null) { showAlert(String(detail)); return; }
    Object.entries(detail).forEach(([field, msgs]) => {
      const el = document.querySelector(`[data-error="${field}"]`);
      const text = Array.isArray(msgs) ? msgs.flat(Infinity).join(" ")
        : typeof msgs === "object" ? Object.entries(msgs).map(([i, m]) => `Stop ${+i + 1}: ${[].concat(m).join(" ")}`).join(" ")
        : String(msgs);
      if (el) el.textContent = text; else showAlert(text);
    });
  }

  $("plan-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    showAlert("");
    showFieldErrors({});
    const body = {
      start: locationValue($("start")),
      finish: locationValue($("finish")),
      stops: stopInputs().map(locationValue).filter((v) => v !== ""),
      current_fuel_pct: +$("fuel").value,
      corridor_miles: +$("corridor").value,
      stop_cost: +$("stop-cost").value,
    };
    $("submit").disabled = true;
    $("submit").textContent = "Planning…";
    try {
      const res = await fetch("/api/v1/route-plan/", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) {
        if (data.error === "invalid_request") showFieldErrors(data.detail);
        else showAlert(data.detail || `Request failed (${res.status}).`);
        $("results").innerHTML = "";
        return;
      }
      draftLayer.clearLayers();
      planLayer = FuelMap.drawPlan(map, data, planLayer);
      const m = data.meta;
      $("results").innerHTML = FuelMap.summaryHtml(data) +
        `<div class="meta">${m.elapsed_ms} ms · routing API calls: ${m.routing_api_calls} · cache hit: ${m.cache_hit} · DB queries: ${m.db_queries}
         · <a href="${FuelMap.esc(data.map_url)}" target="_blank">shareable map</a></div>` +
        FuelMap.stopsTableHtml(data);
    } catch (err) {
      showAlert("Could not reach the API.");
    } finally {
      $("submit").disabled = false;
      $("submit").textContent = "Plan route";
    }
  });
})();
