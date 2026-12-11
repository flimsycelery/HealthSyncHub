import { useCallback, useEffect, useState } from "react";
import api from "../api/client";
import { formatDateTime } from "../utils/formatDate";
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

const PANEL = {
  background: "#0f1623",
  border: "1px solid rgba(255,255,255,0.07)",
  borderRadius: 12,
  padding: 20,
};

function percent(value) {
  return `${(Number(value || 0) * 100).toFixed(1)}%`;
}

export default function Reliability({ canRecompute = false }) {
  const [data, setData] = useState([]);
  const [error, setError] = useState("");
  const [learning, setLearning] = useState(null);
  const [history, setHistory] = useState([]);
  const [learningError, setLearningError] = useState("");
  const [recomputing, setRecomputing] = useState(false);

  const loadLearning = useCallback(async () => {
    try {
      const [latest, versions] = await Promise.all([
        api.get("/reliability/learning"),
        api.get("/reliability/learning/history", { params: { limit: 5 } }),
      ]);
      setLearning(latest.data);
      setHistory(versions.data.versions || []);
      setLearningError("");
    } catch {
      setLearningError("Learned source weights could not be loaded.");
    }
  }, []);

  useEffect(() => {
    api.get("/reliability/")
      .then(response => setData(response.data.sort((a, b) => b.source_reliability - a.source_reliability)))
      .catch(() => setError("Source weights could not be loaded."));
    loadLearning();
  }, [loadLearning]);

  const recompute = async () => {
    setRecomputing(true);
    setLearningError("");
    try {
      await api.post("/reliability/learning/recompute", {
        note: "Recomputed from the Source Reliability page",
      });
      await loadLearning();
    } catch (requestError) {
      const detail = requestError.response?.data?.detail;
      setLearningError(typeof detail === "string" ? detail : "Recomputation failed.");
    } finally {
      setRecomputing(false);
    }
  };

  if (error) return <p role="alert" style={{ color: "#fca5a5", padding: 30 }}>{error}</p>;

  const learnedRows = learning?.rows || [];

  return (
    <div style={{ display: "grid", gap: 18 }}>
      <header>
        <h1 style={{ color: "white", fontSize: 22, marginBottom: 5 }}>Source weighting</h1>
        <p style={{ color: "#94a3b8", fontSize: 13 }}>
          Mean source-reliability weights recorded in the loaded dataset, grouped by cadre. These are model inputs—not measured accuracy, quality rankings, or clinical validation.
        </p>
      </header>
      {data.length === 0 && !error
        ? <p role="status" style={{ color: "#94a3b8" }}>Loading source weights…</p>
        : <>
          <section aria-label="Mean source weight by cadre" style={PANEL}>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={data} margin={{ top: 8, right: 12, bottom: 8, left: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="cadre" tick={{ fill: "#94a3b8", fontSize: 12 }} />
                <YAxis domain={[0, 1]} tickFormatter={value => `${Math.round(value * 100)}%`} tick={{ fill: "#94a3b8", fontSize: 12 }} />
                <Tooltip formatter={value => [`${(value * 100).toFixed(1)}%`, "Mean assigned weight"]} />
                <Bar dataKey="source_reliability" name="Mean assigned weight" fill="#60a5fa" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </section>
          <div style={{ overflowX: "auto", background: "#0f1623", border: "1px solid rgba(255,255,255,0.07)", borderRadius: 12 }}>
            <table style={{ width: "100%", borderCollapse: "collapse", color: "#cbd5e1", fontSize: 13, minWidth: 420 }}>
              <thead><tr style={{ textAlign: "left", color: "#94a3b8" }}>
                <th scope="col" style={{ padding: 14 }}>Source cadre</th>
                <th scope="col" style={{ padding: 14 }}>Mean assigned weight</th>
                <th scope="col" style={{ padding: 14 }}>Records</th>
              </tr></thead>
              <tbody>{data.map(item => (
                <tr key={item.cadre} style={{ borderTop: "1px solid rgba(255,255,255,0.07)" }}>
                  <th scope="row" style={{ padding: 14, textAlign: "left", fontWeight: 600 }}>{item.cadre}</th>
                  <td style={{ padding: 14 }}>{(item.source_reliability * 100).toFixed(1)}%</td>
                  <td style={{ padding: 14 }}>{item.records.toLocaleString()}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </>}

      <section style={{ ...PANEL, display: "grid", gap: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "start" }}>
          <div>
            <h2 style={{ color: "white", fontSize: 16, margin: 0 }}>Learned from confirmed reviews</h2>
            <p style={{ color: "#64748b", fontSize: 12, margin: "5px 0 0", maxWidth: 720 }}>
              Prior-shrunk estimates learned only from recorded human review decisions. Manual corrections take precedence over accepted proposals. These are learned model inputs—not measured source accuracy.
            </p>
          </div>
          {canRecompute && (
            <button
              type="button"
              onClick={recompute}
              disabled={recomputing}
              style={{
                background: recomputing ? "#1e293b" : "#2563eb",
                color: recomputing ? "#64748b" : "white",
                border: "none",
                borderRadius: 8,
                padding: "10px 14px",
                cursor: recomputing ? "not-allowed" : "pointer",
                fontSize: 12,
                fontWeight: 600,
              }}
            >
              {recomputing ? "Recomputing…" : "Recompute from confirmed reviews"}
            </button>
          )}
        </div>

        {learningError && <p role="alert" style={{ color: "#fca5a5", fontSize: 13, margin: 0 }}>{learningError}</p>}
        {!learningError && !learning && <p role="status" style={{ color: "#94a3b8", fontSize: 13, margin: 0 }}>Loading learned weights…</p>}
        {!learningError && learning && !learning.version_id && (
          <p style={{ color: "#94a3b8", fontSize: 13, margin: 0 }}>
            {learning.message || "No reliability recomputation has been run yet."}
          </p>
        )}

        {learning?.version_id && (
          <>
            <div style={{ display: "flex", gap: 18, flexWrap: "wrap", color: "#94a3b8", fontSize: 12 }}>
              <span>Version <strong style={{ color: "white" }}>{learning.version_id}</strong></span>
              <span>Evidence items <strong style={{ color: "white" }}>{Number(learning.evidence_count || 0).toLocaleString()}</strong></span>
              <span>Supported rows <strong style={{ color: "white" }}>{learning.supported_rows || 0}</strong></span>
              <span>Generated <strong style={{ color: "white" }}>{formatDateTime(learning.created_at)}</strong></span>
            </div>

            <div style={{ overflowX: "auto", border: "1px solid rgba(255,255,255,0.07)", borderRadius: 10 }}>
              <table style={{ width: "100%", borderCollapse: "collapse", color: "#cbd5e1", fontSize: 12, minWidth: 820 }}>
                <thead>
                  <tr style={{ textAlign: "left", color: "#94a3b8" }}>
                    <th scope="col" style={{ padding: 10 }}>Cadre</th>
                    <th scope="col" style={{ padding: 10 }}>Domain</th>
                    <th scope="col" style={{ padding: 10 }}>Prior</th>
                    <th scope="col" style={{ padding: 10 }}>Learned</th>
                    <th scope="col" style={{ padding: 10 }}>Successes</th>
                    <th scope="col" style={{ padding: 10 }}>Failures</th>
                    <th scope="col" style={{ padding: 10 }}>Evidence</th>
                    <th scope="col" style={{ padding: 10 }}>Confidence</th>
                  </tr>
                </thead>
                <tbody>
                  {learnedRows.map(row => (
                    <tr key={`${row.cadre}-${row.domain}`} style={{ borderTop: "1px solid rgba(255,255,255,0.06)" }}>
                      <th scope="row" style={{ padding: 10, textAlign: "left", fontWeight: 600 }}>{row.cadre}</th>
                      <td style={{ padding: 10 }}>{row.domain}</td>
                      <td style={{ padding: 10 }}>{percent(row.prior_weight)}</td>
                      <td style={{ padding: 10, color: row.supported ? "#6ee7b7" : "#cbd5e1", fontWeight: 600 }}>{percent(row.learned_weight)}</td>
                      <td style={{ padding: 10 }}>{row.successes}</td>
                      <td style={{ padding: 10 }}>{row.failures}</td>
                      <td style={{ padding: 10 }}>{row.evidence_count}</td>
                      <td style={{ padding: 10 }}>
                        <span style={{
                          color: row.supported ? "#6ee7b7" : "#fcd34d",
                          background: row.supported ? "rgba(16,185,129,0.1)" : "rgba(245,158,11,0.1)",
                          border: `1px solid ${row.supported ? "rgba(16,185,129,0.25)" : "rgba(245,158,11,0.25)"}`,
                          borderRadius: 20,
                          padding: "3px 8px",
                          fontSize: 10,
                          fontWeight: 700,
                        }}>
                          {row.supported ? row.confidence : "insufficient evidence"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p style={{ color: "#64748b", fontSize: 11, margin: 0 }}>
              Estimates with fewer than {learning.min_evidence || 5} evidence items are shown as insufficient. Learned weights are not applied to conflict proposals in this implementation.
            </p>

            {history.length > 0 && (
              <div>
                <h3 style={{ color: "white", fontSize: 13, margin: "6px 0 8px" }}>Version history</h3>
                <div style={{ display: "grid", gap: 6 }}>
                  {history.map(version => (
                    <div key={version.version_id} style={{ color: "#94a3b8", fontSize: 12 }}>
                      Version <strong style={{ color: "#cbd5e1" }}>{version.version_id}</strong>
                      {` · ${formatDateTime(version.created_at)} · ${version.created_by} · ${Number(version.evidence_count || 0).toLocaleString()} evidence items`}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}
