const BASE = "/v1";

export const LANGUAGES = [
  "kannada", "hindi", "tamil", "telugu", "malayalam",
  "marathi", "bengali", "gujarati", "punjabi", "english",
] as const;
export type Language = (typeof LANGUAGES)[number];

export interface TranscriptionResult {
  transcript: string;
  language: string;
  duration_seconds?: number;
}

export interface SOAPNote {
  subjective: string;
  objective: string;
  assessment: string;
  plan: string;
}

export interface ICD10Code {
  code: string;
  description: string;
  confidence?: number;
}

export interface InvestigationRecommendation {
  type: string;
  name: string;
  rationale?: string;
}

export interface DiagnosticResult {
  soap_note: SOAPNote;
  icd10_codes: ICD10Code[];
  symptoms: string[];
  medications_mentioned: string[];
  investigations: InvestigationRecommendation[];
  summary: string;
  fhir_encounter_id?: string;
  fhir_condition_ids?: string[];
}

export interface PatientEnrollmentResult {
  patient_id: string;
  fhir_patient_id: string;
  name: string;
  encounter_id?: string;
  message: string;
}

export interface ChatResponse {
  user: string;
  reply: string;
}

export interface SpeechToSpeechJsonResponse {
  transcription: string;
  reply: string;
  audio_base64: string;
}

// ─── API calls ────────────────────────────────────────────────────────────────

export async function transcribeAudio(
  audioBlob: Blob,
  language: Language,
  filename = "recording.wav"
): Promise<TranscriptionResult> {
  const form = new FormData();
  form.append("file", audioBlob, filename);
  const res = await fetch(`${BASE}/transcribe?language=${language}`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function diagnoseTranscript(
  transcript: string,
  patientId?: string,
  encounterId?: string
): Promise<DiagnosticResult> {
  const res = await fetch(`${BASE}/diagnose`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ transcript, patient_id: patientId, encounter_id: encounterId }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function enrollPatient(data: {
  name: string;
  age: number;
  gender: string;
  language: string;
  phone?: string;
  chief_complaint?: string;
  medical_history?: string;
  current_medications?: string[];
  allergies?: string[];
}): Promise<PatientEnrollmentResult> {
  const res = await fetch(`${BASE}/enroll`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function chatWithAgent(
  message: string,
  agentName = "medical_orchestrator",
  sessionId?: string
): Promise<ChatResponse> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (sessionId) headers["X-Session-ID"] = sessionId;
  const res = await fetch(`${BASE}/chat`, {
    method: "POST",
    headers,
    body: JSON.stringify({ text: message, mode: "agent", agent_name: agentName }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function speechToSpeechJson(
  audioBlob: Blob,
  language: Language,
  agentName = "medical_orchestrator",
  sessionId?: string,
  filename = "recording.wav"
): Promise<SpeechToSpeechJsonResponse> {
  const form = new FormData();
  form.append("file", audioBlob, filename);
  const headers: Record<string, string> = {};
  if (sessionId) headers["X-Session-ID"] = sessionId;
  const res = await fetch(
    `${BASE}/speech_to_speech?language=${language}&mode=agent&agent_name=${agentName}&format=json`,
    { method: "POST", headers, body: form }
  );
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}
