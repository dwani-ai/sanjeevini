import React, { useState, useRef } from "react";
import { FileAudio, Mic, MicOff, ClipboardList, Loader2, AlertCircle, CheckCircle2 } from "lucide-react";
import { transcribeAudio, LANGUAGES, Language, TranscriptionResult } from "../api";
import styles from "./Tab.module.css";

export default function TranscriptionTab() {
  const [language, setLanguage] = useState<Language>("kannada");
  const [recording, setRecording] = useState(false);
  const [transcript, setTranscript] = useState<TranscriptionResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const mediaRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const handleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(""); setTranscript(null); setLoading(true);
    try {
      const res = await transcribeAudio(file, language, file.name);
      setTranscript(res);
    } catch (err: any) {
      setError(err.message || "Transcription failed");
    } finally {
      setLoading(false);
    }
  };

  const startRecording = async () => {
    setError(""); setTranscript(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream);
      chunksRef.current = [];
      mr.ondataavailable = (e) => chunksRef.current.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: "audio/wav" });
        setLoading(true);
        try {
          const res = await transcribeAudio(blob, language);
          setTranscript(res);
        } catch (err: any) {
          setError(err.message || "Transcription failed");
        } finally {
          setLoading(false);
        }
      };
      mr.start();
      mediaRef.current = mr;
      setRecording(true);
    } catch (e: any) {
      setError("Microphone access denied: " + e.message);
    }
  };

  const stopRecording = () => { mediaRef.current?.stop(); setRecording(false); };

  const copyTranscript = () => {
    if (!transcript) return;
    navigator.clipboard.writeText(transcript.transcript);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className={styles.tab}>
      <div className={styles.header}>
        <FileAudio size={20} className={styles.icon} />
        <h2>Medical Transcription</h2>
        <select value={language} onChange={(e) => setLanguage(e.target.value as Language)} className={styles.langSelect}>
          {LANGUAGES.map((l) => <option key={l} value={l}>{l.charAt(0).toUpperCase() + l.slice(1)}</option>)}
        </select>
      </div>

      <p className={styles.description}>
        Upload a clinical encounter audio file or record directly. MedASR will transcribe it with medical accuracy.
      </p>

      <div className={styles.actionRow}>
        <label className={styles.fileLabel}>
          <input type="file" accept="audio/*" onChange={handleFile} style={{ display: "none" }} disabled={loading} />
          <span className={styles.btnSecondary}>Upload Audio</span>
        </label>

        <button
          onClick={recording ? stopRecording : startRecording}
          disabled={loading}
          className={recording ? styles.btnDanger : styles.btnPrimary}
        >
          {recording ? <><MicOff size={15} /> Stop</> : <><Mic size={15} /> Record</>}
        </button>
      </div>

      {loading && (
        <div className={styles.loadingBox}>
          <Loader2 size={22} className={styles.spin} />
          <span>Transcribing with MedASR…</span>
        </div>
      )}

      {error && (
        <div className={styles.errorBanner}>
          <AlertCircle size={14} /> {error}
        </div>
      )}

      {transcript && (
        <div className={styles.resultCard}>
          <div className={styles.resultHeader}>
            <div>
              <CheckCircle2 size={16} className={styles.successIcon} />
              <strong>Transcription Complete</strong>
              {transcript.duration_seconds && (
                <span className={styles.meta}> · {transcript.duration_seconds.toFixed(1)}s</span>
              )}
            </div>
            <button onClick={copyTranscript} className={styles.btnGhost}>
              {copied ? <><CheckCircle2 size={14} /> Copied</> : <><ClipboardList size={14} /> Copy</>}
            </button>
          </div>
          <div className={styles.transcriptBox}>
            <p>{transcript.transcript}</p>
          </div>
          <p className={styles.meta}>Language: {transcript.language}</p>
        </div>
      )}
    </div>
  );
}
