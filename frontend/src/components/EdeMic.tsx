// Nói tiếng Ê Đê: thu âm, máy chủ trả vài câu khớp nhất, người nói chọn đúng câu mình vừa nói.
// Máy chỉ nhận ra câu có trong từ điển và câu ví dụ, nên không bao giờ tự gửi đi khi chưa được chọn.
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { useRecorder } from "../lib/record";
import { ErrorBox } from "./ui";

interface Heard { heard: string; candidates: { text: string; vi: string; reviewed: boolean; confidence: number }[] }

export function EdeMic({ onPick, onStart, disabled }: { onPick: (text: string) => void; onStart?: () => void; disabled?: boolean }) {
  const [heard, setHeard] = useState<Heard | null>(null);
  const recognize = useMutation({ mutationFn: (wav: Blob) => api.upload<Heard>("/speech/recognize", wav), onSuccess: setHeard });
  const mic = useRecorder((wav) => recognize.mutate(wav));
  return (
    <div className="ede-mic">
      <button type="button" className={`btn mic${mic.recording ? " live" : ""}`} disabled={disabled || !mic.supported || recognize.isPending}
        title={mic.supported ? "Âm thanh gửi tới máy chủ Hriăm để nhận dạng, không lưu lại" : "Trình duyệt này không thu âm được"}
        onPointerDown={(e) => { e.preventDefault(); setHeard(null); recognize.reset(); onStart?.(); void mic.start(); }}
        onPointerUp={mic.stop} onPointerLeave={() => mic.recording && mic.stop()}>
        <span className="mic-dot" aria-hidden />
        {recognize.isPending ? "Đang nhận dạng…" : mic.recording ? "Đang nghe… thả ra khi nói xong" : "Nhấn giữ để nói tiếng Ê Đê"}
      </button>
      {mic.error && <p className="field-error">{mic.error}</p>}
      <ErrorBox error={recognize.error} />
      {heard && (
        <div className="heard" role="group" aria-label="Chọn câu bạn vừa nói">
          {heard.candidates.length > 0 ? <p className="muted small">Bạn vừa nói câu nào? (thử nghiệm, chỉ nhận ra câu có trong từ điển)</p>
            : <p className="muted small">Chưa nhận ra câu nào. Hãy nói lại hoặc nhập bằng chữ.</p>}
          {heard.candidates.map((c) => (
            <button type="button" key={c.text} className="btn ghost" onClick={() => { onPick(c.text); setHeard(null); }}>
              <span lang="rad"><b>{c.text}</b></span>{(c.vi || !c.reviewed) && <span className="muted small">{[c.vi, !c.reviewed && "chưa duyệt"].filter(Boolean).join(" · ")}</span>}
            </button>
          ))}
          <button type="button" className="link" onClick={() => setHeard(null)}>Không có câu nào đúng</button>
        </div>
      )}
    </div>
  );
}
