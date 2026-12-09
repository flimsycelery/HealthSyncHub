import React, { useEffect, useMemo, useState } from "react";
import api from "../api/client";

const PANEL = {
  background: "#0f1623",
  border: "1px solid rgba(255,255,255,0.07)",
  borderRadius: 12,
  padding: 20,
};

const VIEW_W = 620;
const VIEW_H = 720;
const PAD = 26;

const BINS = [
  { color: "#16202e", label: "No unresolved workload" },
  { color: "#1d4ed8", label: "Low relative workload" },
  { color: "#f59e0b", label: "Moderate relative workload" },
  { color: "#f97316", label: "High relative workload" },
  { color: "#ef4444", label: "Highest relative workload" },
];

function buildProjection(features) {
  let minLon = Infinity;
  let maxLon = -Infinity;
  let minLat = Infinity;
  let maxLat = -Infinity;

  const visit = coordinate => {
    if (!Array.isArray(coordinate) || coordinate.length < 2) return;
    const [lon, lat] = coordinate;
    if (typeof lon !== "number" || typeof lat !== "number") return;
    minLon = Math.min(minLon, lon);
    maxLon = Math.max(maxLon, lon);
    minLat = Math.min(minLat, lat);
    maxLat = Math.max(maxLat, lat);
  };

  const walk = value => {
    if (!Array.isArray(value)) return;
    if (typeof value[0] === "number") {
      visit(value);
      return;
    }
    value.forEach(walk);
  };

  features.forEach(feature => walk(feature?.geometry?.coordinates));
  if (!Number.isFinite(minLon)) return null;

  const meanLat = ((minLat + maxLat) / 2) * (Math.PI / 180);
  const lonScale = Math.cos(meanLat) || 1;
  const minX = minLon * lonScale;
  const maxX = maxLon * lonScale;
  const xSpan = Math.max(maxX - minX, 1e-9);
  const ySpan = Math.max(maxLat - minLat, 1e-9);
  const scale = Math.min((VIEW_W - PAD * 2) / xSpan, (VIEW_H - PAD * 2) / ySpan);

  return (lon, lat) => [
    PAD + (lon * lonScale - minX) * scale,
    PAD + (maxLat - lat) * scale,
  ];
}

function ringPath(ring, project) {
  if (!Array.isArray(ring) || ring.length === 0) return "";
  return ring.map((coordinate, index) => {
    const [lon, lat] = coordinate;
    const [x, y] = project(lon, lat);
    return `${index === 0 ? "M" : "L"}${x.toFixed(2)},${y.toFixed(2)}`;
  }).join(" ") + " Z";
}

function geometryPath(geometry, project) {
  if (!geometry) return "";
  if (geometry.type === "Polygon") {
    return geometry.coordinates.map(ring => ringPath(ring, project)).join(" ");
  }
  if (geometry.type === "MultiPolygon") {
    return geometry.coordinates
      .map(polygon => polygon.map(ring => ringPath(ring, project)).join(" "))
      .join(" ");
  }
  return "";
}

function binIndex(count, max) {
  if (!count) return 0;
  if (!max) return 1;
  const ratio = count / max;
  if (ratio <= 0.25) return 1;
  if (ratio <= 0.5) return 2;
  if (ratio <= 0.75) return 3;
  return 4;
}

function rangeLabels(max) {
  if (!max) return ["0", "0", "0", "0", "0"];
  const first = Math.max(1, Math.ceil(max * 0.25));
  const second = Math.max(first + 1, Math.ceil(max * 0.5));
  const third = Math.max(second + 1, Math.ceil(max * 0.75));
  return ["0", `1–${first}`, `${first + 1}–${second}`, `${second + 1}–${third}`, `${third + 1}+`];
}

function ConflictList({ district }) {
  if (!district || !district.conflict_types?.length) {
    return <p style={{ color: "#64748b", fontSize: 12, margin: 0 }}>No unresolved conflict types in this district.</p>;
  }
  return (
    <div style={{ display: "grid", gap: 5 }}>
      {district.conflict_types.map(item => (
        <div key={item.conflict_type} style={{ display: "flex", justifyContent: "space-between", gap: 8, color: "#cbd5e1", fontSize: 11 }}>
          <span>{item.label}</span>
          <strong>{item.count}</strong>
        </div>
      ))}
    </div>
  );
}

export default function DistrictMapPage({ onOpenDistrict }) {
  const [payload, setPayload] = useState(null);
  const [geo, setGeo] = useState(null);
  const [activeDistrict, setActiveDistrict] = useState(null);
  const [error, setError] = useState("");
  const [geoError, setGeoError] = useState("");

  useEffect(() => {
    api.get("/conflicts/district-map")
      .then(response => setPayload(response.data))
      .catch(() => setError("District workload could not be loaded."));
    fetch("/geo/karnataka-districts.geojson")
      .then(response => {
        if (!response.ok) throw new Error("boundary asset unavailable");
        return response.json();
      })
      .then(setGeo)
      .catch(() => setGeoError("The licensed district boundary asset could not be loaded. The aggregate table below is the fallback."));
  }, []);

  const byDistrict = useMemo(() => {
    const map = new Map();
    (payload?.districts || []).forEach(item => map.set(item.district, item));
    if (payload?.unmapped) map.set(payload.unmapped.district, payload.unmapped);
    return map;
  }, [payload]);

  const maxCount = useMemo(() => {
    if (!payload) return 0;
    return Math.max(
      ...(payload.districts || []).map(item => item.active_patients || 0),
      payload.unmapped?.active_patients || 0,
      0,
    );
  }, [payload]);

  const features = useMemo(() => {
    if (!geo?.features) return [];
    const projection = buildProjection(geo.features);
    if (!projection) return [];
    return geo.features.map(feature => ({
      name: feature.properties?.CANONICAL || feature.properties?.DISTRICT,
      sourceName: feature.properties?.DISTRICT,
      path: geometryPath(feature.geometry, projection),
    })).filter(feature => feature.name && feature.path);
  }, [geo]);

  const tableRows = useMemo(() => {
    if (!payload) return [];
    return [
      ...(payload.districts || []),
      ...(payload.unmapped ? [payload.unmapped] : []),
    ].sort((a, b) => (b.active_patients - a.active_patients) || a.district.localeCompare(b.district));
  }, [payload]);

  const selected = activeDistrict ? byDistrict.get(activeDistrict) : null;
  const labels = rangeLabels(maxCount);

  if (error) return <p role="alert" style={{ color: "#fca5a5", padding: 30 }}>{error}</p>;

  return (
    <div style={{ display: "grid", gap: 18 }}>
      <header>
        <h1 style={{ color: "white", fontSize: 22, marginBottom: 5 }}>District conflict map</h1>
        <p style={{ color: "#94a3b8", fontSize: 13, margin: 0, maxWidth: 900 }}>
          Distinct patients with unresolved conflicts, grouped by canonical district. This is review workload—not disease incidence, prevalence, or clinical risk. Reviewed patients are excluded.
        </p>
      </header>

      {!payload && !error && <p role="status" style={{ color: "#94a3b8" }}>Loading district workload…</p>}

      {payload && (
        <>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 10 }}>
            <article style={{ ...PANEL, padding: 14 }}>
              <p style={{ color: "#94a3b8", fontSize: 10, letterSpacing: 1, margin: 0 }}>UNRESOLVED PATIENTS</p>
              <strong style={{ display: "block", color: "white", fontSize: 24, margin: "6px 0 2px" }}>{payload.totals?.active_patients?.toLocaleString() || 0}</strong>
              <p style={{ color: "#64748b", fontSize: 10, margin: 0 }}>Distinct patients awaiting review</p>
            </article>
            <article style={{ ...PANEL, padding: 14 }}>
              <p style={{ color: "#94a3b8", fontSize: 10, letterSpacing: 1, margin: 0 }}>DISTRICTS WITH WORKLOAD</p>
              <strong style={{ display: "block", color: "white", fontSize: 24, margin: "6px 0 2px" }}>{payload.totals?.districts_with_workload || 0}</strong>
              <p style={{ color: "#64748b", fontSize: 10, margin: 0 }}>Canonical districts with at least one case</p>
            </article>
            <article style={{ ...PANEL, padding: 14 }}>
              <p style={{ color: "#94a3b8", fontSize: 10, letterSpacing: 1, margin: 0 }}>UNMAPPED</p>
              <strong style={{ display: "block", color: payload.unmapped?.active_patients ? "#fca5a5" : "white", fontSize: 24, margin: "6px 0 2px" }}>{payload.unmapped?.active_patients?.toLocaleString() || 0}</strong>
              <p style={{ color: "#64748b", fontSize: 10, margin: 0 }}>District values not in the boundary reference</p>
            </article>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.5fr) minmax(280px, 0.8fr)", gap: 18 }}>
            <section style={PANEL}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "start" }}>
                <div>
                  <h2 style={{ color: "white", fontSize: 16, margin: 0 }}>Unresolved workload by district</h2>
                  <p style={{ color: "#64748b", fontSize: 12, margin: "5px 0 0" }}>
                    Click a district to filter the Conflict Queue. The table below is the accessible fallback.
                  </p>
                </div>
                <span style={{ color: "#64748b", fontSize: 11 }}>{payload.generated_at ? new Date(payload.generated_at).toLocaleString() : ""}</span>
              </div>

              {geoError && <p role="alert" style={{ color: "#fcd34d", fontSize: 12 }}>{geoError}</p>}
              {!geoError && !geo && <p role="status" style={{ color: "#94a3b8", fontSize: 12 }}>Loading local district boundaries…</p>}

              {features.length > 0 && (
                <svg
                  viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
                  role="img"
                  aria-labelledby="district-map-title district-map-desc"
                  style={{ width: "100%", height: "auto", maxHeight: 760, marginTop: 12 }}
                >
                  <title id="district-map-title">Karnataka district unresolved conflict workload map</title>
                  <desc id="district-map-desc">
                    Choropleth of distinct unresolved patients by district. Select a district to open the filtered Conflict Queue. Use the table below for a text alternative.
                  </desc>
                  {features.map(feature => {
                    const item = byDistrict.get(feature.name);
                    const count = item?.active_patients || 0;
                    const bin = BINS[binIndex(count, maxCount)];
                    const isActive = activeDistrict === feature.name;
                    const filterValue = item?.filter_value || feature.name;
                    return (
                      <path
                        key={feature.name}
                        d={feature.path}
                        fill={bin.color}
                        fillRule="evenodd"
                        stroke={isActive ? "#93c5fd" : "#0b1220"}
                        strokeWidth={isActive ? 2.2 : 1}
                        role="button"
                        tabIndex={0}
                        aria-label={`${feature.name}: ${count} unresolved patients. View conflict queue.`}
                        onMouseEnter={() => setActiveDistrict(feature.name)}
                        onFocus={() => setActiveDistrict(feature.name)}
                        onClick={() => onOpenDistrict(filterValue)}
                        onKeyDown={event => {
                          if (event.key === "Enter" || event.key === " ") {
                            event.preventDefault();
                            onOpenDistrict(filterValue);
                          }
                        }}
                        style={{ cursor: "pointer", outline: "none" }}
                      >
                        <title>{`${feature.name}: ${count} unresolved patients`}</title>
                      </path>
                    );
                  })}
                </svg>
              )}

              <div aria-label="Map legend" style={{ display: "flex", gap: 12, flexWrap: "wrap", marginTop: 10 }}>
                {BINS.map((bin, index) => (
                  <span key={bin.label} style={{ display: "inline-flex", gap: 5, alignItems: "center", color: "#94a3b8", fontSize: 10 }}>
                    <span aria-hidden="true" style={{ width: 12, height: 12, borderRadius: 3, background: bin.color, border: "1px solid rgba(255,255,255,0.15)" }} />
                    {index === 0 ? labels[0] : labels[index]} {bin.label}
                  </span>
                ))}
              </div>
              <p style={{ color: "#64748b", fontSize: 10, marginTop: 8 }}>
                Boundaries: Karnataka district boundaries by DataMeet India community, CC BY 4.0. Local asset only; no external tile requests.
              </p>
            </section>

            <aside style={{ display: "grid", gap: 10, alignContent: "start" }}>
              <section style={{ ...PANEL, display: "grid", gap: 8 }}>
                <h2 style={{ color: "white", fontSize: 14, margin: 0 }}>
                  {selected ? selected.district : "District detail"}
                </h2>
                {!selected && <p style={{ color: "#64748b", fontSize: 12, margin: 0 }}>Hover over or focus a district to see its workload breakdown.</p>}
                {selected && (
                  <>
                    <p style={{ color: selected.mapped ? "#93c5fd" : "#fca5a5", fontSize: 12, margin: 0 }}>
                      {selected.mapped ? "Canonical district" : "Unmapped district value"}
                    </p>
                    <p style={{ color: "white", fontSize: 22, fontWeight: 700, margin: 0 }}>
                      {selected.active_patients.toLocaleString()}
                      <span style={{ color: "#94a3b8", fontSize: 12, fontWeight: 400, marginLeft: 6 }}>unresolved patients</span>
                    </p>
                    <ConflictList district={selected} />
                    <button
                      type="button"
                      onClick={() => onOpenDistrict(selected.filter_value || selected.district)}
                      style={{ justifySelf: "start", background: "#2563eb", color: "white", border: "none", borderRadius: 7, padding: "8px 10px", cursor: "pointer", fontSize: 11, fontWeight: 600 }}
                    >
                      Open filtered Conflict Queue
                    </button>
                  </>
                )}
              </section>
              <section style={{ ...PANEL, color: "#94a3b8", fontSize: 11, lineHeight: 1.5 }}>
                Counts are distinct unresolved patients. A patient with several conflicting fields is counted once per district; conflict-type counts can overlap.
              </section>
            </aside>
          </div>

          <section style={PANEL}>
            <h2 style={{ color: "white", fontSize: 15, margin: 0 }}>District workload table</h2>
            <p style={{ color: "#64748b", fontSize: 12, margin: "4px 0 10px" }}>Accessible text fallback for the map. Workload is not disease incidence.</p>
            <div style={{ overflowX: "auto", border: "1px solid rgba(255,255,255,0.07)", borderRadius: 10 }}>
              <table style={{ width: "100%", borderCollapse: "collapse", color: "#cbd5e1", fontSize: 12, minWidth: 620 }}>
                <thead>
                  <tr style={{ textAlign: "left", color: "#94a3b8" }}>
                    <th scope="col" style={{ padding: 10 }}>District</th>
                    <th scope="col" style={{ padding: 10 }}>Unresolved patients</th>
                    <th scope="col" style={{ padding: 10 }}>Conflict types</th>
                    <th scope="col" style={{ padding: 10 }}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {tableRows.map(item => (
                    <tr key={item.district} style={{ borderTop: "1px solid rgba(255,255,255,0.06)" }}>
                      <th scope="row" style={{ padding: 10, textAlign: "left", fontWeight: 600 }}>
                        {item.district}
                        {!item.mapped && <span style={{ color: "#fca5a5", fontWeight: 400 }}> · unmapped</span>}
                      </th>
                      <td style={{ padding: 10, color: item.active_patients ? "#fcd34d" : "#64748b" }}>{item.active_patients.toLocaleString()}</td>
                      <td style={{ padding: 10, color: "#94a3b8" }}>
                        {item.conflict_types?.length
                          ? item.conflict_types.slice(0, 4).map(conflict => `${conflict.label} (${conflict.count})`).join(", ")
                          : "—"}
                      </td>
                      <td style={{ padding: 10 }}>
                        <button type="button" onClick={() => onOpenDistrict(item.filter_value || item.district)} style={{ background: "transparent", color: "#93c5fd", border: "1px solid rgba(147,197,253,0.3)", borderRadius: 6, padding: "5px 8px", cursor: "pointer", fontSize: 10 }}>
                          View queue
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
