import React, { useState } from "react";
import {
  Stethoscope, FlaskConical, AlertTriangle, Loader2,
  AlertCircle, ChevronDown, ChevronUp,
} from "lucide-react";
import { diagnoseTranscript, DiagnosticResult } from "../api";
import styles from "./Tab.module.css";

const URGENCY_COLORS: Record<string, string> = {
  emergency: "#ef4444",
  urgent: "#f59e0b",
  routine: "#10b981",
};

export default function DiagnosticsTab() {
  const [transcript, setTranscript] = useState("");
  const [patientId, setPatientId] = useState("");
  const [result, setResult] = useState<DiagnosticResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [soapExpanded, setSoapExpanded] = useState(true);

  const runDiagnosis = async () => {
    if (!transcript.trim()) { setError("Transcript is required"); return; }
    setError(""); setResult(null); setLoading(true);
    try {
      const res = await diagnoseTranscript(transcript.trim(), patientId || undefined);
      setResult(res);
    } catch (e: any) {
      setError(e.message || "Diagnostics failed");
    } finally {
      setLoading(false);
    }
  };

  const topConfidence = result?.icd10_codes?.[0]?.confidence;
  const isCritical = (topConfidence === undefined ? false : false) &&
    result?.icd10_codes?.some((c) =>
      ["I21", "I63", "J96", "R57"].some((p) => c.code.startsWith(p))
    );

  return (
    <div className={styles.tab}>
      <div className={styles.header}>
        <Stethoscope size={20} className={styles.icon} />
        <h2>MedGemma Diagnostics</h2>
      </div>
      <p className={styles.description}>
        Paste a clinical encounter transcript below. MedGemma will generate a SOAP note,
        ICD-10 differential diagnoses, and investigation recommendations.
      </p>

      <div className={styles.fieldGroup}>
        <label>Clinical Transcript *</label>
        <textarea
          value={transcript}
          onChange={(e) => setTranscript(e.target.value)}
          placeholder="Patient presents with…"
          rows={6}
          style={{ width: "100%", resize: "vertical" }}
          disabled={loading}
        />
      </div>

      <div className={styles.fieldGroup} style={{ maxWidth: 340 }}>
        <label>Patient FHIR ID (optional — links FHIR records)</label>
        <input
          value={patientId}
          onChange={(e) => setPatientId(e.target.value)}
          placeholder="e.g. 550e8400-e29b-41d4-a716-…"
          disabled={loading}
        />
      </div>

      <button onClick={runDiagnosis} disabled={loading || !transcript.trim()} className={styles.btnPrimary}>
        {loading ? <><Loader2 size={15} className={styles.spin} /> Analysing…</> : "Run Diagnostics"}
      </button>

      {error && <div className={styles.errorBanner}><AlertCircle size={14} /> {error}</div>}

      {result && (
        <div className={styles.diagResults}>
          {/* Critical alert */}
          {isCritical && (
            <div className={styles.criticalAlert}>
              <AlertTriangle size={18} />
              <strong>Critical findings detected — immediate clinical review required</strong>
            </div>
          )}

          {/* SOAP Note */}
          <div className={styles.section}>
            <button className={styles.sectionToggle} onClick={() => setSoapExpanded((v) => !v)}>
              <span>SOAP Note</span>
              {soapExpanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
            </button>
            {soapExpanded && (
              <div className={styles.soapGrid}>
                {(["subjective", "objective", "assessment", "plan"] as const).map((key) => (
                  <div key={key} className={styles.soapSection}>
                    <div className={styles.soapLabel}>{key.charAt(0).toUpperCase() + key.slice(1)}</div>
                    <p>{result.soap_note[key] || "—"}</p>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* ICD-10 Codes */}
          {result.icd10_codes.length > 0 && (
            <div className={styles.section}>
              <h3>Differential Diagnoses (ICD-10)</h3>
              <div className={styles.codeList}>
                {result.icd10_codes.map((c, i) => (
                  <div key={i} className={styles.codeRow}>
                    <span className={styles.icdCode}>{c.code}</span>
                    <span className={styles.icdDesc}>{c.description}</span>
                    {c.confidence != null && (
                      <span className={styles.confidence} style={{
                        color: c.confidence >= 0.75 ? "#10b981" : c.confidence >= 0.5 ? "#f59e0b" : "#ef4444"
                      }}>
                        {Math.round(c.confidence * 100)}%
                      </span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Investigations */}
          {result.investigations.length > 0 && (
            <div className={styles.section}>
              <h3><FlaskConical size={15} style={{ display: "inline", marginRight: 6 }} />Investigations</h3>
              <div className={styles.invList}>
                {result.investigations.map((inv, i) => (
                  <div key={i} className={styles.invRow}>
                    <span className={styles.invType}>{inv.type.toUpperCase()}</span>
                    <div>
                      <strong>{inv.name}</strong>
                      {inv.rationale && <p className={styles.meta}>{inv.rationale}</p>}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Symptoms & Medications */}
          {(result.symptoms.length > 0 || result.medications_mentioned.length > 0) && (
            <div className={styles.section}>
              <h3>Extracted Clinical Data</h3>
              <div className={styles.tagsGrid}>
                {result.symptoms.length > 0 && (
                  <div>
                    <div className={styles.tagsLabel}>Symptoms</div>
                    <div className={styles.tagList}>
                      {result.symptoms.map((s, i) => <span key={i} className={styles.tag}>{s}</span>)}
                    </div>
                  </div>
                )}
                {result.medications_mentioned.length > 0 && (
                  <div>
                    <div className={styles.tagsLabel}>Medications</div>
                    <div className={styles.tagList}>
                      {result.medications_mentioned.map((m, i) => <span key={i} className={`${styles.tag} ${styles.tagMed}`}>{m}</span>)}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Summary */}
          {result.summary && (
            <div className={styles.section}>
              <h3>Clinical Summary</h3>
              <p className={styles.summaryText}>{result.summary}</p>
            </div>
          )}

          {result.fhir_encounter_id && (
            <div className={styles.fhirMeta}>
              <span>FHIR Encounter: <code>{result.fhir_encounter_id}</code></span>
              {result.fhir_condition_ids?.length > 0 && (
                <span> · {result.fhir_condition_ids.length} Condition(s) stored</span>
              )}
            </div>
          )}

          <p className={styles.disclaimer}>
            ⚠ AI-generated results. Must be reviewed by a licensed medical professional before clinical use.
          </p>
        </div>
      )}
    </div>
  );
}
