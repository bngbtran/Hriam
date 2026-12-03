// Sóng âm của một khúc file: kéo hai mốc để chọn đoạn, kéo trên nền để chọn lại, bấm để nghe đoạn đã chọn hoặc lặp lại.
import { useEffect, useRef, useState, type PointerEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";

export interface Span { start: number; end: number }

const HEIGHT = 120;
const MIN = 0.1;
export const round = (t: number) => Math.round(t * 100) / 100;
export const clock = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(2).padStart(5, "0")}`;

export function Waveform({ importId, duration, view, onView, span, onSpan, speech, disabled }: {
  importId: string; duration: number; view: Span; onView: (v: Span) => void; span: Span | null; onSpan: (s: Span) => void;
  speech: [number, number][]; disabled?: boolean;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const drag = useRef<{ kind: "start" | "end" | "new"; from: number } | null>(null);
  const request = useRef(0);
  const url = useRef<{ key: string; url: string } | null>(null);
  const [width, setWidth] = useState(600);
  const [loop, setLoop] = useState(false);
  const [playing, setPlaying] = useState<{ cleaned: boolean; start: number } | null>(null);
  const [head, setHead] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);
  const length = view.end - view.start;
  const x = (t: number) => ((t - view.start) / length) * width;

  const peaks = useQuery({
    queryKey: ["peaks", importId, view.start, view.end], staleTime: Infinity, placeholderData: undefined,
    queryFn: () => api.get<number[]>(`/admin/imports/${importId}/peaks`, { start: view.start, end: view.end }),
  });

  useEffect(() => {
    const el = canvas.current?.parentElement;
    if (!el) return;
    const watch = new ResizeObserver(() => setWidth(el.clientWidth));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  useEffect(() => {
    const el = canvas.current, g = el?.getContext("2d");
    if (!el || !g) return;
    const ratio = window.devicePixelRatio || 1, css = getComputedStyle(el);
    const color = (name: string) => css.getPropertyValue(name).trim();
    el.width = width * ratio; el.height = HEIGHT * ratio;
    g.scale(ratio, ratio);
    g.clearRect(0, 0, width, HEIGHT);
    g.fillStyle = color("--wave-speech");
    for (const [a, b] of speech) if (b > view.start && a < view.end) g.fillRect(x(a), HEIGHT - 5, Math.max(1, x(b) - x(a)), 5);
    if (span) { g.fillStyle = color("--wave-span"); g.fillRect(x(span.start), 0, x(span.end) - x(span.start), HEIGHT); }
    const data = peaks.data ?? [];
    const top = Math.max(40, ...data.map((v) => v)); // phóng theo khúc đang xem để đoạn nói nhỏ vẫn thấy được
    for (let i = 0; i < width; i += 2) {
      const a = Math.floor((i / width) * data.length), b = Math.max(a + 1, Math.floor(((i + 2) / width) * data.length));
      let peak = 0;
      for (let k = a; k < b && k < data.length; k++) peak = Math.max(peak, data[k]);
      const h = Math.max(1, (peak / top) * (HEIGHT - 24)), t = view.start + (i / width) * length;
      g.fillStyle = color(span && t >= span.start && t <= span.end ? "--wave-on" : "--wave");
      g.fillRect(i, (HEIGHT - 6 - h) / 2, 1.4, h);
    }
    if (span) { g.fillStyle = color("--wave-on"); for (const t of [span.start, span.end]) g.fillRect(x(t) - 1.5, 0, 3, HEIGHT); }
    if (head !== null) { g.fillStyle = color("--wave-head"); g.fillRect(x(head), 0, 1.5, HEIGHT); }
  });

  function stop() {
    request.current += 1;
    audio.current?.pause();
    setPlaying(null);
    setHead(null);
  }
  // đổi đoạn thì dừng, để không nghe nhầm đoạn cũ
  useEffect(() => stop, [importId, span?.start, span?.end]);
  useEffect(() => () => { if (url.current) URL.revokeObjectURL(url.current.url); }, []);
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const tick = () => { const a = audio.current; if (a && !a.paused) setHead(playing.start + a.currentTime); frame = requestAnimationFrame(tick); };
    tick();
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  async function play(s: Span, cleaned = false) {
    stop();
    const mine = ++request.current;
    setError(null);
    try {
      const key = `${importId}:${s.start}:${s.end}:${cleaned}`;
      if (url.current?.key !== key) {
        const blob = await api.blob(`/admin/imports/${importId}/audio?start=${s.start}&end=${s.end}&cleaned=${cleaned}`);
        if (mine !== request.current) return;
        if (url.current) URL.revokeObjectURL(url.current.url);
        url.current = { key, url: URL.createObjectURL(blob) };
        audio.current!.src = url.current.url;
      }
      audio.current!.currentTime = 0;
      setPlaying({ cleaned, start: s.start });
      await audio.current!.play();
    } catch (e) {
      if (mine === request.current && (e as Error).name !== "AbortError") { setPlaying(null); setError(e); }
    }
  }

  const timeAt = (e: PointerEvent) => {
    const box = canvas.current!.getBoundingClientRect();
    return Math.min(view.end, Math.max(view.start, view.start + ((e.clientX - box.left) / box.width) * length));
  };
  function down(e: PointerEvent<HTMLCanvasElement>) {
    if (disabled) return;
    const t = timeAt(e), near = (10 / width) * length;
    const kind = span && Math.abs(t - span.end) < near ? "end" : span && Math.abs(t - span.start) < near ? "start" : "new";
    drag.current = { kind, from: t };
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function move(e: PointerEvent<HTMLCanvasElement>) {
    const d = drag.current;
    if (!d) return;
    const t = timeAt(e);
    if (d.kind === "new") { if (Math.abs(t - d.from) >= MIN) onSpan({ start: round(Math.min(t, d.from)), end: round(Math.max(t, d.from)) }); }
    else if (span) onSpan(d.kind === "start" ? { start: round(Math.min(t, span.end - MIN)), end: span.end } : { start: span.start, end: round(Math.max(t, span.start + MIN)) });
  }
  function up(e: PointerEvent<HTMLCanvasElement>) {
    const d = drag.current;
    drag.current = null;
    if (d?.kind !== "new" || Math.abs(timeAt(e) - d.from) >= MIN) return;
    const hit = speech.find(([a, b]) => d.from >= a && d.from <= b); // bấm một cái: chọn cả vùng có tiếng tại đó
    if (hit) onSpan({ start: round(hit[0]), end: round(hit[1]) });
  }
  function zoom(factor: number) {
    const mid = span ? (span.start + span.end) / 2 : (view.start + view.end) / 2;
    const size = Math.min(duration, Math.max(2, Math.min(120, length * factor)));
    const start = Math.min(Math.max(0, mid - size / 2), duration - size);
    onView({ start: round(start), end: round(start + size) });
  }
  function pan(part: number) {
    const start = Math.min(Math.max(0, view.start + length * part), Math.max(0, duration - length));
    onView({ start: round(start), end: round(start + length) });
  }
  const field = (which: "start" | "end", label: string) => (
    <label className="wave-time">{label}
      <input type="number" step={0.05} min={0} max={round(duration)} disabled={disabled} value={span ? span[which] : ""}
        onChange={(e) => {
          const v = e.target.valueAsNumber;
          if (Number.isNaN(v)) return;
          const s = span ?? { start: v, end: v + 1 };
          const next = { ...s, [which]: round(v) };
          if (next.end - next.start >= MIN) onSpan(next);
        }} />
    </label>
  );

  return (
    <div className="wave">
      <div className="wave-box"><canvas ref={canvas} style={{ height: HEIGHT }} className={disabled ? "" : "on"} onPointerDown={down} onPointerMove={move}
        onPointerUp={up} onPointerCancel={() => { drag.current = null; }} aria-label="Sóng âm. Dùng hai ô giây bên dưới để chỉnh bằng bàn phím." role="img" /></div>
      <div className="row-between small muted"><span>{clock(view.start)}</span>{peaks.isFetching && <span className="spin" />}<span>{clock(view.end)}</span></div>
      <div className="row wrap-row wave-tools">
        <button type="button" className="btn primary" disabled={!span} onClick={() => (playing && !playing.cleaned ? stop() : void play(span!))}>{playing && !playing.cleaned ? "■ Dừng" : "▶ Bản gốc"}</button>
        <button type="button" className="btn ghost" disabled={!span} onClick={() => (playing?.cleaned ? stop() : void play(span!, true))}>{playing?.cleaned ? "■ Dừng" : "▶ Bản lọc ồn"}</button>
        <label className="check"><input type="checkbox" checked={loop} onChange={(e) => setLoop(e.target.checked)} /> Lặp lại</label>
        <span className="wave-nav">
          <button type="button" className="icon" aria-label="Lùi" title="Lùi" onClick={() => pan(-0.5)}>←</button>
          <button type="button" className="icon" aria-label="Phóng to" title="Phóng to" onClick={() => zoom(0.5)}>+</button>
          <button type="button" className="icon" aria-label="Thu nhỏ" title="Thu nhỏ" onClick={() => zoom(2)}>−</button>
          <button type="button" className="icon" aria-label="Tiến" title="Tiến" onClick={() => pan(0.5)}>→</button>
        </span>
      </div>
      <div className="row wrap-row">{field("start", "Đầu (giây)")}{field("end", "Cuối (giây)")}
        {span && <span className="muted small">Dài {(span.end - span.start).toFixed(2)} giây</span>}</div>
      <audio ref={audio} loop={loop} onEnded={() => { setPlaying(null); setHead(null); }} />
      <ErrorBox error={error ?? peaks.error} />
    </div>
  );
}
