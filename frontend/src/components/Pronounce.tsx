// Nút nghe cách đọc chữ Ê Đê (🔊) và dòng "Đọc: cơ-bâu". Giọng máy tiếng Việt, phát âm gần đúng (v0).
import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api, apiUrl } from "../lib/api";

interface Reading { text: string; reading: string; audio_available: boolean; voice: string; version: string }

export function Pronounce({ text, showReading = true }: { text: string; showReading?: boolean }) {
  const clean = text.trim();
  const q = useQuery({
    queryKey: ["pronounce", clean],
    queryFn: () => api.get<Reading>("/speech/pronounce", { text: clean }),
    enabled: showReading && clean.length > 0 && clean.length <= 300,
    staleTime: Infinity,
  });
  const [state, setState] = useState<"idle" | "loading" | "playing" | "error">("idle");
  const audio = useRef<HTMLAudioElement | null>(null);
  if (!clean || clean.length > 300) return null;

  const play = () => {
    audio.current?.pause();
    const a = new Audio(apiUrl("/speech/pronounce.wav", { text: clean }));
    audio.current = a;
    setState("loading");
    a.onplaying = () => setState("playing");
    a.onended = () => setState("idle");
    a.onerror = () => setState("error");
    a.play().catch(() => setState("error"));
  };

  const label = q.data ? `${q.data.voice}. Cách đọc: ${q.data.reading}` : "Nghe cách đọc (giọng máy, gần đúng)";
  return (
    <span className="pronounce">
      {q.data?.audio_available !== false && (
        <button type="button" className="icon" onClick={play} disabled={state === "loading"}
          title={label} aria-label={`Nghe cách đọc: ${clean}`}>
          {state === "loading" ? "…" : state === "playing" ? "🔉" : "🔊"}
        </button>
      )}
      {showReading && q.data && (
        <span className="muted small" title={q.data.voice}>Đọc: <em lang="vi">{q.data.reading}</em></span>
      )}
      {state === "error" && <span className="field-error">Chưa nghe được, thử lại sau.</span>}
    </span>
  );
}
