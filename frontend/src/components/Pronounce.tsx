// Nút nghe tiếng Ê Đê và dòng gợi ý cách đọc. Có bản ghi người thật thì phát bản đó (ghi rõ nếu chưa duyệt), không thì giọng máy.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, apiUrl } from "../lib/api";

interface Reading { text: string; reading: string; audio_available: boolean; human: boolean; voice: string }

export function Pronounce({ text, showReading = true }: { text: string; showReading?: boolean }) {
  const clean = text.trim();
  const usable = clean.length > 0 && clean.length <= 300;
  const q = useQuery({
    queryKey: ["pronounce", clean], enabled: showReading && usable, staleTime: 60_000,
    queryFn: () => api.get<Reading>("/speech/pronounce", { text: clean }),
  });
  const [state, setState] = useState<"idle" | "loading" | "playing" | "error">("idle");
  const audio = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => audio.current?.pause(), []);
  if (!usable) return null;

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

  return (
    <span className="pronounce">
      {q.data?.audio_available !== false && (
        <button type="button" className="icon" onClick={play} disabled={state === "loading"}
          title={q.data?.voice ?? "Nghe đọc (giọng máy chỉ gần đúng)"} aria-label={`Nghe đọc: ${clean}`}>
          {state === "loading" ? "…" : state === "playing" ? "🔉" : "🔊"}
        </button>
      )}
      {showReading && q.data && (
        <span className="muted small">Đọc gần như: <em lang="vi">{q.data.reading}</em> · {q.data.voice}</span>
      )}
      {state === "error" && <span className="field-error" role="status">Chưa nghe được, thử lại sau.</span>}
    </span>
  );
}
