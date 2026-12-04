// Nhận dạng giọng nói bằng Web Speech API của trình duyệt (Chrome, Edge, Safari).
// Chỉ có tiếng Kinh (vi-VN): trình duyệt chưa có tiếng Ê Đê. Trên Chrome, âm thanh được gửi tới dịch vụ của Google
// để nhận dạng (docs/08 §6: phải báo rõ cho người dùng). Hriăm không lưu âm thanh.
import { useCallback, useEffect, useRef, useState } from "react";

type Recognition = {
  lang: string; continuous: boolean; interimResults: boolean;
  start: () => void; stop: () => void; abort: () => void;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
};

function factory(): (new () => Recognition) | null {
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export const SPEECH_LANGS: Record<string, string | null> = { vi: "vi-VN", ede: null };
export const SPEECH_NOTICE = "Giọng nói tiếng Kinh được nhận dạng bằng dịch vụ của trình duyệt (Chrome gửi âm thanh tới Google). Hriăm không lưu âm thanh.";

const ERRORS: Record<string, string> = {
  "not-allowed": "Trình duyệt chưa cho phép dùng micro.",
  "service-not-allowed": "Trình duyệt chưa cho phép dùng micro.",
  "no-speech": "Không nghe thấy giọng nói, hãy thử lại.",
  "audio-capture": "Không tìm thấy micro.",
  network: "Không kết nối được dịch vụ nhận dạng giọng nói.",
};

const FINISH_MS = 1500; // sau khi thả nút, chờ trình duyệt chốt câu tối đa chừng này rồi dùng chữ đã nghe được

/** Nhấn giữ để nói: start() khi nhấn, stop() khi thả. Thả là ngừng nghe ngay; onFinal nhận câu cuối cùng đúng một lần. */
export function useSpeechToText(onFinal: (text: string) => void) {
  const Ctor = typeof window !== "undefined" ? factory() : null;
  const rec = useRef<Recognition | null>(null);
  const finish = useRef<(() => void) | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const [listening, setListening] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [interim, setInterim] = useState("");
  const [error, setError] = useState<string | null>(null);
  const onFinalRef = useRef(onFinal);
  onFinalRef.current = onFinal;

  useEffect(() => () => {
    clearTimeout(timer.current);
    finish.current = null;
    const r = rec.current;
    rec.current = null;
    if (r) { r.onend = r.onresult = r.onerror = null; r.abort(); }
  }, []);

  const start = useCallback((lang: string) => {
    const code = SPEECH_LANGS[lang];
    if (!Ctor || !code || rec.current) return;
    const r = new Ctor();
    r.lang = code;
    r.continuous = true;
    r.interimResults = true;
    let heard = "";
    let failed = false;
    setInterim("");
    setError(null);
    r.onresult = (e) => {
      // giữ cả phần chưa chốt: trình duyệt có thể không kịp chốt sau khi thả nút
      heard = Array.from({ length: e.results.length }, (_, i) => e.results[i][0].transcript).join("").trim();
      setInterim(heard);
    };
    r.onerror = (e) => {
      if (e.error === "aborted") return;
      failed = true;
      setError(ERRORS[e.error] ?? "Lỗi nhận dạng giọng nói.");
    };
    const done = () => {
      if (rec.current !== r) return;
      clearTimeout(timer.current);
      rec.current = null;
      finish.current = null;
      r.onend = r.onresult = r.onerror = null;
      try { r.abort(); } catch { /* đã dừng */ }
      setListening(false);
      setProcessing(false);
      setInterim("");
      if (heard) onFinalRef.current(heard);
      else if (!failed) setError(ERRORS["no-speech"]);
    };
    r.onend = done;
    finish.current = done;
    rec.current = r;
    try {
      r.start();
      setListening(true);
    } catch {
      rec.current = null;
      finish.current = null;
      setError("Lỗi nhận dạng giọng nói.");
    }
  }, [Ctor]);

  const stop = useCallback(() => {
    if (!rec.current || !finish.current) return;
    setListening(false);
    setProcessing(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(finish.current, FINISH_MS);
    try { rec.current.stop(); } catch { finish.current(); }
  }, []);

  return { supported: !!Ctor, listening, processing, interim, error, start, stop };
}
