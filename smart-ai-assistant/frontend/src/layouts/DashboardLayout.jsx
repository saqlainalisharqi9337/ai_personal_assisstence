import { useCallback, useState } from "react";
import Sidebar from "../components/Sidebar";
import ToastContainer from "../components/ToastContainer";
import Topbar from "../components/Topbar";
import VoiceAssistantModal from "../components/VoiceAssistantModal";
import { getWakeWordPreference, saveWakeWordPreference, useWakeWord } from "../hooks/useWakeWord";

export default function DashboardLayout({
  activePage,
  onNavigate,
  children,
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [wakeEnabled, setWakeEnabled] = useState(() => getWakeWordPreference());
  const [wakeAutoStart, setWakeAutoStart] = useState(false);
  const handleWake = useCallback(() => {
    setWakeAutoStart(true);
    setVoiceOpen(true);
  }, []);
  const closeVoice = useCallback(() => setVoiceOpen(false), []);
  const finishWakeSequence = useCallback(() => setWakeAutoStart(false), []);
  const wakeWord = useWakeWord({
    enabled: wakeEnabled && !voiceOpen,
    onWake: handleWake,
  });
  const updateWakeEnabled = (enabled) => {
    saveWakeWordPreference(enabled);
    setWakeEnabled(enabled);
  };

  return (
    <div className="min-h-screen flex bg-slate-50 dark:bg-navy-950 text-slate-900 dark:text-slate-100 transition-colors">
      <Sidebar
        activePage={activePage}
        onNavigate={onNavigate}
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((c) => !c)}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex-1 flex flex-col min-w-0">
        <Topbar
          activePage={activePage}
          onOpenMobileMenu={() => setMobileOpen(true)}
          onOpenVoice={() => setVoiceOpen(true)}
          wakeEnabled={wakeEnabled}
          wakeListening={wakeWord.isListening}
        />

        <main className="dashboard-main flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto">
          {children}
        </main>
      </div>

      <VoiceAssistantModal
        open={voiceOpen}
        onClose={closeVoice}
        wakeEnabled={wakeEnabled}
        onWakeEnabledChange={updateWakeEnabled}
        wakeListening={wakeWord.isListening}
        wakeError={wakeWord.error}
        autoStartAfterWake={wakeAutoStart}
        onWakeSequenceStarted={finishWakeSequence}
      />
      <ToastContainer />
    </div>
  );
}
