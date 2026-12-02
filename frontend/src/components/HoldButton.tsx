// Nút "nhấn giữ để nói" dùng chung. Nghe lúc thả trên cả cửa sổ, không chỉ trên nút: khi bắt đầu nghe, giao diện thay đổi
// có thể đẩy nút ra khỏi con trỏ, và người dùng hay trượt tay ra ngoài trước khi thả.
import { useCallback, useEffect, useRef } from "react";

interface Props {
  live: boolean; busy: boolean; disabled?: boolean; title?: string;
  idleText: string; liveText: string; busyText: string;
  onStart: () => void; onStop: () => void;
}

export function HoldButton({ live, busy, disabled, title, idleText, liveText, busyText, onStart, onStop }: Props) {
  const held = useRef(false);
  const stopRef = useRef(onStop);
  stopRef.current = onStop;

  const release = useCallback(() => {
    if (!held.current) return;
    held.current = false;
    stopRef.current();
  }, []);

  useEffect(() => {
    const hidden = () => { if (document.hidden) release(); };
    const events = ["pointerup", "pointercancel", "blur"] as const;
    events.forEach((e) => window.addEventListener(e, release));
    document.addEventListener("visibilitychange", hidden);
    return () => {
      events.forEach((e) => window.removeEventListener(e, release));
      document.removeEventListener("visibilitychange", hidden);
      release();
    };
  }, [release]);

  const press = () => {
    if (held.current || disabled || busy) return;
    held.current = true;
    onStart();
  };

  return (
    <button type="button" className={`btn mic${live ? " live" : ""}`} disabled={disabled || busy} title={title}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        e.currentTarget.setPointerCapture(e.pointerId); // thả ngoài cửa sổ trình duyệt vẫn nhận được
        press();
      }}
      onLostPointerCapture={release}
      onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat) press(); } }}
      onKeyUp={(e) => { if (e.key === " " || e.key === "Enter") release(); }}
      onBlur={release}>
      <span className="mic-dot" aria-hidden />
      {busy ? busyText : live ? liveText : idleText}
    </button>
  );
}
