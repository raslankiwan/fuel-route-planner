/* Shared drawing code for the planner page and the /map/<id>/ page. */
(function () {
  "use strict";

  function pin(text, cls) {
    return L.divIcon({ className: "", html: `<div class="pin ${cls}">${text}</div>`, iconSize: [26, 26], iconAnchor: [13, 13] });
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function createMap(elementId) {
    const map = L.map(elementId).setView([39.5, -98.35], 4);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors | Routing &copy; openrouteservice.org',
    }).addTo(map);
    return map;
  }

  function drawPlan(map, plan, layer) {
    layer = layer || L.layerGroup().addTo(map);
    layer.clearLayers();
    const line = L.geoJSON(plan.route.geometry, { style: { color: "#2563eb", weight: 5, opacity: 0.85 } }).addTo(layer);

    L.marker([plan.start.lat, plan.start.lon], { icon: pin("S", "pin-start") })
      .bindPopup(`<b>Start</b><br>${esc(plan.start.label)}`).addTo(layer);
    plan.stops.forEach((s) =>
      L.marker([s.lat, s.lon], { icon: pin(s.order, "pin-stop") })
        .bindPopup(`<b>Stop ${s.order}</b><br>${esc(s.label)}<br>Mile ${s.mile_marker}`).addTo(layer));
    L.marker([plan.finish.lat, plan.finish.lon], { icon: pin("F", "pin-finish") })
      .bindPopup(`<b>Finish</b><br>${esc(plan.finish.label)}`).addTo(layer);
    plan.fuel_stops.forEach((f) =>
      L.marker([f.lat, f.lon], { icon: pin(f.order, "pin-fuel") })
        .bindPopup(
          `<b>Fuel stop ${f.order}: ${esc(f.name)}</b><br>${esc(f.address)}, ${esc(f.city)}, ${esc(f.state)}` +
          `<br>Mile ${f.mile_marker} · $${f.price_per_gallon.toFixed(3)}/gal` +
          `<br>Buy ${f.gallons} gal = <b>$${f.cost.toFixed(2)}</b> (tank ${f.fuel_on_arrival_pct}% on arrival)`
        ).addTo(layer));

    map.fitBounds(line.getBounds(), { padding: [30, 30] });
    return layer;
  }

  function summaryHtml(plan) {
    const s = plan.summary;
    return `<div class="stats">
      <div><span>Distance</span><b>${plan.route.distance_miles.toLocaleString()} mi</b></div>
      <div><span>Drive time</span><b>${plan.route.duration_hours} h</b></div>
      <div><span>Fuel stops</span><b>${s.num_fuel_stops}</b></div>
      <div><span>Fuel bought</span><b>${s.total_gallons} gal</b></div>
      <div><span>Total cost</span><b>$${s.total_cost.toFixed(2)}</b></div>
      <div><span>Avg price</span><b>${s.avg_price_per_gallon ? "$" + s.avg_price_per_gallon.toFixed(3) : "–"}</b></div>
    </div>`;
  }

  function stopsTableHtml(plan) {
    if (!plan.fuel_stops.length) return `<p class="muted">No fuel needed: the tank already covers this trip.</p>`;
    const rows = plan.fuel_stops.map((f) => `<tr>
      <td>${f.order}</td><td>${esc(f.name)}<div class="muted">${esc(f.city)}, ${esc(f.state)}</div></td>
      <td>${f.mile_marker}</td><td>${f.fuel_on_arrival_pct}%</td><td>$${f.price_per_gallon.toFixed(3)}</td>
      <td>${f.gallons}</td><td>$${f.cost.toFixed(2)}</td></tr>`).join("");
    return `<table><thead><tr><th>#</th><th>Station</th><th>Mile</th><th>Tank on arrival</th><th>Price</th><th>Gallons</th><th>Cost</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  window.FuelMap = { createMap, drawPlan, summaryHtml, stopsTableHtml, esc };
})();
