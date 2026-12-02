// Thu âm "nhấn giữ để nói" rồi đổi sang WAV 16 kHz mono cho API nghe tiếng Ê Đê. Âm thanh không được lưu lại.
import { useCallback, useEffect, useRef, useState } from "react";

const RATE = 16000;
const MAX_MS = 14000; // máy chủ nhận tối đa 15 giây

function encodeWav(samples: Float32Array): Blob {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at: number, s: string) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); text(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, samples.length * 2, true);
  samples.forEach((v, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 0x7fff, true));
  return new Blob([view], { type: "audio/wav" });
}

async function toWav(blob: Blob): Promise<Blob> {
  const ctx = new AudioContext();
  try {
    const audio = await ctx.decodeAudioData(await blob.arrayBuffer());
    const offline = new OfflineAudioContext(1, Math.max(1, Math.ceil(audio.duration * RATE)), RATE);
    const source = offline.createBufferSource();
    source.buffer = audio;
    source.connect(offline.destination);
    source.start();
    return encodeWav((await offline.startRendering()).getChannelData(0));
  } finally {
    void ctx.close();
  }
}

export function useRecorder(onWav: (wav: Blob) => void) {
  const supported = typeof window !== "undefined" && "MediaRecorder" in window && !!navigator.mediaDevices?.getUserMedia;
  const recorder = useRef<MediaRecorder | null>(null);
  const turn = useRef(0); // mỗi lần nhấn một số; thả nút (hoặc nhấn lại) trước khi micro mở xong thì lần cũ bị bỏ
  const wanted = useRef(false);
  const mounted = useRef(true);
  const callback = useRef(onWav);
  callback.current = onWav;
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const stop = useCallback(() => {
    wanted.current = false;
    if (recorder.current?.state === "recording") recorder.current.stop();
    setRecording(false); // đổi giao diện ngay lúc thả, không chờ trình duyệt
  }, []);

  const start = useCallback(async () => {
    if (!supported || wanted.current) return;
    wanted.current = true;
    const mine = ++turn.current;
    setError(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    } catch {
      if (mine === turn.current) wanted.current = false;
      setError("Không mở được micro. Hãy cho phép trang này dùng micro.");
      return;
    }
    const release = () => stream.getTracks().forEach((t) => t.stop());
    if (!wanted.current || mine !== turn.current) { release(); return; }
    const r = new MediaRecorder(stream);
    const parts: Blob[] = [];
    const timer = setTimeout(stop, MAX_MS);
    r.ondataavailable = (e) => parts.push(e.data);
    r.onstop = async () => {
      clearTimeout(timer);
      release();
      if (recorder.current === r) {
        recorder.current = null;
        setRecording(false);
      }
      if (!mounted.current) return;
      try { callback.current(await toWav(new Blob(parts, { type: r.mimeType }))); }
      catch { setError("Không đọc được đoạn thu âm, hãy nói lại."); }
    };
    recorder.current = r;
    r.start();
    setRecording(true);
  }, [supported, stop]);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; stop(); };
  }, [stop]);
  return { supported, recording, error, start, stop };
}
