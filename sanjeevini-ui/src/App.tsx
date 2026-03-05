import React, { useState } from "react";
import { UserPlus, FileAudio, Stethoscope, Activity } from "lucide-react";
import EnrollmentTab from "./components/EnrollmentTab";
import TranscriptionTab from "./components/TranscriptionTab";
import DiagnosticsTab from "./components/DiagnosticsTab";
import "./App.css";

type TabId = "enrollment" | "transcription" | "diagnostics";

const TABS: { id: TabId; label: string; Icon: React.ElementType }[] = [
  { id: "enrollment", label: "Patient Enrollment", Icon: UserPlus },
  { id: "transcription", label: "Transcription", Icon: FileAudio },
  { id: "diagnostics", label: "Diagnostics", Icon: Stethoscope },
];

export default function App() {
  const [active, setActive] = useState<TabId>("enrollment");

  return (
    <div className="app">
      {/* Sidebar */}
      <aside className="sidebar">
        <div className="logo">
          <Activity size={26} className="logo-icon" />
          <div>
            <div className="logo-name">Sanjeevini</div>
            <div className="logo-sub">Medical AI</div>
          </div>
        </div>
        <nav className="nav">
          {TABS.map(({ id, label, Icon }) => (
            <button
              key={id}
              className={`nav-item ${active === id ? "active" : ""}`}
              onClick={() => setActive(id)}
            >
              <Icon size={17} />
              <span>{label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <span>Powered by MedGemma + MedASR</span>
        </div>
      </aside>

      {/* Main content */}
      <main className="main">
        {active === "enrollment" && <EnrollmentTab />}
        {active === "transcription" && <TranscriptionTab />}
        {active === "diagnostics" && <DiagnosticsTab />}
      </main>
    </div>
  );
}
