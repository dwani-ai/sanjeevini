import React, { useState, useRef, useEffect } from "react";
import {
  Mic, MicOff, UserPlus, CheckCircle2, AlertCircle, Loader2,
} from "lucide-react";
import { chatWithAgent, enrollPatient, LANGUAGES, Language, PatientEnrollmentResult } from "../api";
import styles from "./Tab.module.css";

interface Message { role: "user" | "assistant"; text: string; }

export default function EnrollmentTab() {
  const [language, setLanguage] = useState<Language>("kannada");
  const [messages, setMessages] = useState<Message[]>([
    { role: "assistant", text: "Welcome to Sanjeevini. I'll help you register as a patient. May I start by asking your name?" },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [recording, setRecording] = useState(false);
  const [result, setResult] = useState<PatientEnrollmentResult | null>(null);
  const [error, setError] = useState("");
  const sessionId = useRef(`enroll-${Date.now()}`);
  const mediaRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);

  const sendText = async (text: string) => {
    if (!text.trim()) return;
    setMessages((m) => [...m, { role: "user", text }]);
    setInput("");
    setLoading(true);
    setError("");
    try {
      const res = await chatWithAgent(text, "enrollment_agent", sessionId.current);
      setMessages((m) => [...m, { role: "assistant", text: res.reply }]);
      // Detect if enrollment succeeded by checking for FHIR IDs in the reply
      if (res.reply.toLowerCase().includes("patient id") || res.reply.toLowerCase().includes("enrolled")) {
        try {
          // The enrollment agent stores the result; we surface a confirmation card
          setResult({ patient_id: "see-fhir", fhir_patient_id: "–", name: text, message: res.reply });
        } catch (_) { /* non-fatal */ }
      }
    } catch (e: any) {
      setError(e.message || "Error contacting enrollment agent");
    } finally {
      setLoading(false);
    }
  };

  const startRecording = async () => {
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream);
      chunksRef.current = [];
      mr.ondataavailable = (e) => chunksRef.current.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: "audio/wav" });
        // For voice — we use speech_to_speech which handles ASR + agent routing
        const form = new FormData();
        form.append("file", blob, "enrollment.wav");
        const headers: Record<string, string> = { "X-Session-ID": sessionId.current };
        setLoading(true);
        try {
          const r = await fetch(
            `/v1/speech_to_speech?language=${language}&mode=agent&agent_name=enrollment_agent&format=json`,
            { method: "POST", headers, body: form }
          );
          if (!r.ok) throw new Error(await r.text());
          const data = await r.json();
          setMessages((m) => [
            ...m,
            { role: "user", text: `🎙 ${data.transcription}` },
            { role: "assistant", text: data.reply },
          ]);
          if (data.audio_base64) {
            const audio = new Audio(`data:audio/mp3;base64,${data.audio_base64}`);
            audio.play();
          }
        } catch (e: any) {
          setError(e.message);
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

  const stopRecording = () => {
    mediaRef.current?.stop();
    setRecording(false);
  };

  return (
    <div className={styles.tab}>
      <div className={styles.header}>
        <UserPlus size={20} className={styles.icon} />
        <h2>Patient Enrollment</h2>
        <select value={language} onChange={(e) => setLanguage(e.target.value as Language)} className={styles.langSelect}>
          {LANGUAGES.map((l) => <option key={l} value={l}>{l.charAt(0).toUpperCase() + l.slice(1)}</option>)}
        </select>
      </div>

      <div className={styles.chatWindow}>
        {messages.map((m, i) => (
          <div key={i} className={`${styles.bubble} ${m.role === "user" ? styles.user : styles.assistant}`}>
            {m.text}
          </div>
        ))}
        {loading && (
          <div className={`${styles.bubble} ${styles.assistant}`}>
            <Loader2 size={16} className={styles.spin} /> Thinking…
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {error && (
        <div className={styles.errorBanner}>
          <AlertCircle size={14} /> {error}
        </div>
      )}

      {result && (
        <div className={styles.resultCard}>
          <CheckCircle2 size={18} className={styles.successIcon} />
          <strong>Enrollment confirmed</strong>
          <p>{result.message}</p>
        </div>
      )}

      <div className={styles.inputRow}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendText(input); } }}
          placeholder="Type your response or use the microphone…"
          disabled={loading}
          style={{ flex: 1 }}
        />
        <button
          onClick={recording ? stopRecording : startRecording}
          disabled={loading}
          className={recording ? styles.btnDanger : styles.btnPrimary}
          title={recording ? "Stop recording" : "Start voice input"}
        >
          {recording ? <MicOff size={16} /> : <Mic size={16} />}
        </button>
        <button onClick={() => sendText(input)} disabled={loading || !input.trim()} className={styles.btnPrimary}>
          Send
        </button>
      </div>
    </div>
  );
}
