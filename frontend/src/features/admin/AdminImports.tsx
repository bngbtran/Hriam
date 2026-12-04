// Trích dữ liệu từ file bài giảng: tải lên, theo dõi xử lý, rồi duyệt từng cặp chữ và đoạn đọc.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { EdeKeyboard } from "../../components/EdeKeyboard";
import { Badge, Empty, ErrorBox, PageHead, Spinner, fmtDate } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Waveform, clock, round, type Span } from "./Waveform";

type ImportStatus = "queued" | "running" | "ready" | "failed" | "cancelled";
interface Import {
  id: string; filename: string; size_bytes: number; source: string | null; license: string | null; consent: boolean; status: ImportStatus;
  step: string | null; progress: number | null; error: string | null; duration_s: number | null; has_audio: boolean; created_at: string;
  counts: Partial<Record<Item["status"], number>>; duplicate?: boolean;
}
interface Item {
  id: string; slide: number | null; ocr_text: string | null; ocr_conf: number | null; pairing: "inline" | "columns" | "stacked" | "none" | "manual";
  hits: (Span & { score: number })[]; ede: string; vi: string; start_s: number | null; end_s: number | null;
  status: "pending" | "approved" | "rejected"; in_voice: boolean; in_dictionary: boolean;
}
interface Detail extends Import { slides: { start: number; end: number; lines: string[] }[]; speech: [number, number][]; items: Item[] }

const STEPS: Record<string, string> = { audio: "Tách âm thanh", slides: "Tìm các slide", ocr: "Đọc chữ trên slide", align: "Dò đoạn đọc trong âm thanh", done: "Lưu kết quả" };
const PAIRING: Record<Item["pairing"], string> = { inline: "hai thứ tiếng cùng dòng", columns: "hai cột", stacked: "nghĩa ở dòng dưới", none: "chưa ghép được nghĩa", manual: "thêm bằng tay" };
const busy = (i?: Import) => i?.status === "queued" || i?.status === "running";
const size = (n: number) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.ceil(n / 1024)} KB`);
const total = (i: Import) => Object.values(i.counts).reduce((a, b) => a + (b ?? 0), 0);

function Progress({ row }: { row: Import }) {
  if (row.status === "queued") return <span className="muted small"><span className="spin" /> Đang chờ tới lượt. Mỗi lần xử lý một file.</span>;
  if (row.status === "running") return (
    <span className="import-progress small"><span>{STEPS[row.step ?? ""] ?? "Đang chuẩn bị"}{row.progress !== null && ` ${Math.round(row.progress * 100)}%`}</span>
      <progress max={1} value={row.progress ?? undefined} aria-label="Tiến độ" /></span>
  );
  if (row.status === "failed") return <span className="field-error">{row.error}</span>;
  if (row.status === "cancelled") return <span className="muted small">Đã huỷ</span>;
  return <span className="muted small">{total(row)} mục: {row.counts.pending ?? 0} chờ duyệt, {row.counts.approved ?? 0} đã duyệt, {row.counts.rejected ?? 0} đã bỏ</span>;
}

export function AdminImports() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const { can } = useAuth();
  const file = useRef<HTMLInputElement>(null);
  const [picked, setPicked] = useState<File | null>(null);
  const [source, setSource] = useState("");
  const [license, setLicense] = useState("");
  const [consent, setConsent] = useState(false);
  const q = useQuery({
    queryKey: ["imports"], queryFn: () => api.page<Import[]>("/admin/imports"),
    refetchInterval: (s) => (s.state.data?.data.some(busy) ? 2500 : false),
  });
  const meta = q.data?.meta as { available?: boolean; max_mb?: number; extensions?: string[] } | undefined;
  const upload = useMutation({
    mutationFn: (f: File) => {
      const p = new URLSearchParams({ filename: f.name, source, license, consent: String(consent) });
      return api.upload<Import>(`/admin/imports?${p}`, new Blob([f], { type: "application/octet-stream" }));
    },
    onSuccess: (row) => {
      setPicked(null); setSource(""); setLicense(""); setConsent(false);
      if (file.current) file.current.value = "";
      void qc.invalidateQueries({ queryKey: ["imports"] });
      if (row.duplicate) nav(`/admin/imports/${row.id}`);
    },
  });
  const rows = q.data?.data ?? [];
  const tooBig = !!picked && !!meta?.max_mb && picked.size > meta.max_mb * 1048576;
  return (
    <>
      <PageHead eyebrow="Quản trị" title="Trích dữ liệu từ file">
        Tải video bài giảng lên. Hệ thống đọc chữ trên slide, ghép cặp Ê Đê và Việt, rồi tìm đoạn giáo viên đọc. Bạn duyệt xong thì mục đó mới vào từ điển và kho giọng đọc.
      </PageHead>
      {can("lexicon.approve") && (meta?.available === false
        ? <p className="alert warn">Máy chủ này chưa cài phần xử lý video, nên chưa tải file lên được.</p>
        : (
          <form className="card form" onSubmit={(e) => { e.preventDefault(); if (picked) upload.mutate(picked); }}>
            <label>File video hoặc âm thanh
              <input ref={file} type="file" required accept={meta?.extensions?.map((x) => `.${x}`).join(",")} disabled={upload.isPending}
                onChange={(e) => setPicked(e.target.files?.[0] ?? null)} />
            </label>
            <p className="muted small">Tối đa {meta?.max_mb ?? "…"} MB. File chỉ xử lý trên máy chủ này, không gửi đi đâu. File âm thanh không có slide nên bạn tự gõ chữ cho từng đoạn.</p>
            {tooBig && <p className="field-error">File này nặng {size(picked.size)}, quá mức cho phép.</p>}
            <label>Nguồn (không bắt buộc)<input value={source} maxLength={500} onChange={(e) => setSource(e.target.value)} placeholder="Link video hoặc tên bài giảng" /></label>
            <label>Giấy phép (không bắt buộc)<input value={license} maxLength={120} onChange={(e) => setLicense(e.target.value)} placeholder="Ví dụ: Chủ kênh cho phép, dùng trong môn học" /></label>
            <label className="check"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} /> Người nói cho phép dùng giọng để huấn luyện</label>
            <div className="row"><button className="btn primary" disabled={!picked || tooBig || upload.isPending}>{upload.isPending ? "Đang tải lên…" : "Tải lên và xử lý"}</button></div>
            <ErrorBox error={upload.error} />
          </form>
        ))}
      <ErrorBox error={q.error} />
      {q.isLoading ? <Spinner /> : !rows.length && <Empty>Chưa có file nào.</Empty>}
      <ul className="list mt">
        {rows.map((r) => (
          <li key={r.id} className="list-item">
            <span className="row-between"><Link to={`/admin/imports/${r.id}`}><b>{r.filename}</b></Link>
              <span className="muted small">{r.duration_s ? `${clock(r.duration_s).slice(0, -3)} · ` : ""}{size(r.size_bytes)} · {fmtDate(r.created_at)}</span></span>
            <Progress row={r} />
          </li>
        ))}
      </ul>
    </>
  );
}

export function AdminImportDetail() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { can } = useAuth();
  const [filter, setFilter] = useState<Item["status"] | "all">("pending");
  const [current, setCurrent] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["import", id], queryFn: () => api.get<Detail>(`/admin/imports/${id}`),
    refetchInterval: (s) => (busy(s.state.data) ? 2500 : false),
  });
  const refresh = () => Promise.all([qc.invalidateQueries({ queryKey: ["import", id] }), qc.invalidateQueries({ queryKey: ["imports"] })]);
  const act = useMutation({ mutationFn: (what: "cancel" | "retry") => api.post(`/admin/imports/${id}/${what}`), onSuccess: refresh });
  const remove = useMutation({
    mutationFn: () => api.del(`/admin/imports/${id}`),
    onSuccess: () => { qc.removeQueries({ queryKey: ["import", id] }); void qc.invalidateQueries({ queryKey: ["imports"] }); nav("/admin/imports"); },
  });
  const add = useMutation({
    mutationFn: (slide: number | null) => api.post<Item>(`/admin/imports/${id}/items`, { slide }),
    onSuccess: async (item) => { await refresh(); setFilter("pending"); setCurrent(item.id); },
  });
  const download = useMutation({
    mutationFn: async (kind: "csv" | "zip") => {
      const url = URL.createObjectURL(await api.blob(`/admin/imports/${id}/export.${kind}`));
      const a = Object.assign(document.createElement("a"), { href: url, download: `${q.data!.filename.replace(/\.\w+$/, "")}.${kind}` });
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    },
  });
  const d = q.data;
  if (!d) return q.error ? <ErrorBox error={q.error} /> : <Spinner />;
  const items = d.items.filter((i) => filter === "all" || i.status === filter);
  const item = items.find((i) => i.id === current) ?? items[0];
  const approve = can("lexicon.approve");
  const next = async () => {
    const at = items.findIndex((i) => i.id === item?.id);
    setCurrent((items[at + 1] ?? items[at - 1])?.id ?? null);
    await refresh();
  };
  return (
    <>
      <p className="small"><Link to="/admin/imports">← Tất cả file</Link></p>
      <PageHead eyebrow="Trích dữ liệu từ file" title={d.filename}>
        {d.duration_s ? `${clock(d.duration_s).slice(0, -3)} phút · ` : ""}{size(d.size_bytes)}{d.source && ` · Nguồn: ${d.source}`}{d.license && ` · Giấy phép: ${d.license}`}
      </PageHead>
      <div className="row wrap-row mb">
        {d.status !== "ready" && <Progress row={d} />}
        {approve && busy(d) && <button className="btn ghost" disabled={act.isPending} onClick={() => act.mutate("cancel")}>Huỷ xử lý</button>}
        {approve && (d.status === "failed" || d.status === "cancelled") && <button className="btn primary" disabled={act.isPending} onClick={() => act.mutate("retry")}>Chạy tiếp</button>}
        {d.status === "ready" && <>
          <button className="btn ghost" disabled={download.isPending} onClick={() => download.mutate("csv")}>Tải bảng CSV</button>
          <button className="btn ghost" disabled={download.isPending || !d.counts.approved} title={d.counts.approved ? undefined : "Chưa có mục nào được duyệt"}
            onClick={() => download.mutate("zip")}>Tải dataset đã duyệt (ZIP)</button></>}
        {approve && <button className="btn ghost" disabled={remove.isPending}
          onClick={() => { if (window.confirm("Xoá file này và các mục chưa duyệt? Từ và mẫu giọng đã duyệt vẫn giữ.")) remove.mutate(); }}>Xoá file</button>}
      </div>
      <ErrorBox error={act.error ?? remove.error ?? add.error ?? download.error} />
      {d.status === "ready" && <>
        <div className="chips">
          {([["pending", "Chờ duyệt"], ["approved", "Đã duyệt"], ["rejected", "Đã bỏ"], ["all", "Tất cả"]] as const).map(([k, label]) => (
            <button key={k} className={filter === k ? "on" : ""} onClick={() => { setFilter(k); setCurrent(null); }}>{label} ({k === "all" ? d.items.length : d.counts[k] ?? 0})</button>
          ))}
        </div>
        <div className="import-studio">
          <div>
            <ul className="list selectable import-queue">
              {items.map((i) => (
                <li key={i.id}><button type="button" className={`list-item${i.id === item?.id ? " on" : ""}`} aria-pressed={i.id === item?.id} onClick={() => setCurrent(i.id)}>
                  <b lang="rad">{i.ede || "(chưa có chữ)"}</b>
                  <span className="muted small">{i.vi || "chưa có nghĩa"}</span>
                  <span className="muted small">{i.start_s !== null ? `♪ ${clock(i.start_s)}` : "chưa có đoạn đọc"}{i.slide !== null && ` · slide ${i.slide + 1}`}</span>
                </button></li>
              ))}
            </ul>
            {!items.length && <Empty>{d.items.length ? "Không có mục nào ở đây." : "Không đọc được cặp chữ nào. Bạn có thể tự thêm mục."}</Empty>}
            {approve && <button className="btn ghost mt" disabled={add.isPending} onClick={() => add.mutate(item?.slide ?? null)}>+ Thêm mục bằng tay</button>}
          </div>
          {item && <Editor key={item.id} file={d} item={item} canApprove={approve} onDone={next} onChanged={refresh} />}
        </div>
      </>}
    </>
  );
}

function SlideImage({ importId, index, lines }: { importId: string; index: number; lines: string[] }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true, made: string | null = null;
    setUrl(null); setFailed(false);
    api.blob(`/admin/imports/${importId}/slides/${index}`).then((b) => { if (alive) { made = URL.createObjectURL(b); setUrl(made); } }).catch(() => alive && setFailed(true));
    return () => { alive = false; if (made) URL.revokeObjectURL(made); };
  }, [importId, index]);
  return (
    <figure className="import-slide">
      {url ? <a href={url} target="_blank" rel="noreferrer" title="Mở ảnh lớn"><img src={url} alt={`Slide ${index + 1}`} /></a> : failed ? <p className="field-error">Không tải được ảnh slide.</p> : <Spinner />}
      <details><summary className="small">Chữ máy đọc được trên slide {index + 1}</summary><p className="small import-lines">{lines.join("\n") || "Không có chữ"}</p></details>
    </figure>
  );
}

/** Khúc sóng âm mở ra lúc đầu: quanh đoạn đã có, không thì đầu slide. */
function firstView(d: Detail, item: Item): Span {
  const duration = d.duration_s ?? 0, slide = item.slide !== null ? d.slides[item.slide] : null;
  const start = item.start_s !== null ? item.start_s - 3 : slide?.start ?? 0;
  const end = item.end_s !== null ? item.end_s + 3 : Math.min(start + 20, slide?.end ?? Infinity);
  return { start: round(Math.max(0, start)), end: round(Math.min(duration, Math.max(end, start + 2))) };
}

function Editor({ file, item, canApprove, onDone, onChanged }: { file: Detail; item: Item; canApprove: boolean; onDone: () => Promise<void>; onChanged: () => Promise<unknown> }) {
  const [ede, setEde] = useState(item.ede);
  const [vi, setVi] = useState(item.vi);
  const [span, setSpan] = useState<Span | null>(item.start_s !== null && item.end_s !== null ? { start: item.start_s, end: item.end_s } : null);
  const [view, setView] = useState(() => firstView(file, item));
  const [saveText, setSaveText] = useState(true);
  const [saveVoice, setSaveVoice] = useState(true);
  const input = useRef<HTMLTextAreaElement>(null);
  const open = item.status === "pending" && canApprove;
  const edit = { ede, vi, start_s: span?.start ?? null, end_s: span?.end ?? null };
  const dirty = ede !== item.ede || vi !== item.vi || edit.start_s !== item.start_s || edit.end_s !== item.end_s;
  const text = saveText && !!vi.trim(), voice = saveVoice && !!span;
  const path = `/admin/imports/${file.id}/items/${item.id}`;
  const save = useMutation({ mutationFn: () => api.put<Item>(path, edit), onSuccess: (saved) => { setEde(saved.ede); setVi(saved.vi); return onChanged(); } });
  const decide = useMutation({
    mutationFn: (action: "approve" | "reject" | "reopen") => api.post(path, { action, save_text: text, save_voice: voice, edit: action === "approve" ? edit : null }),
    onSuccess: onDone,
  });
  const pending = save.isPending || decide.isPending;
  function choose(s: Span) {
    setSpan({ start: s.start, end: s.end });
    setView({ start: round(Math.max(0, s.start - 3)), end: round(Math.min(file.duration_s ?? s.end, s.end + 3)) });
  }
  return (
    <section className="card import-editor" aria-label="Duyệt mục đang chọn">
      <span className="row-between"><span className="muted small">{PAIRING[item.pairing]}{item.ocr_conf !== null && ` · máy tự tin ${Math.round(item.ocr_conf * 100)}% khi đọc chữ`}</span><Badge status={item.status} /></span>
      {item.slide !== null && <SlideImage importId={file.id} index={item.slide} lines={file.slides[item.slide].lines} />}
      <div className="form">
        <label>Chữ Ê Đê<textarea ref={input} rows={1} lang="rad" value={ede} maxLength={500} disabled={!open} onChange={(e) => setEde(e.target.value)} /></label>
        {open && <EdeKeyboard target={input} onChange={setEde} compact />}
        <label>Nghĩa tiếng Việt<textarea rows={1} value={vi} maxLength={500} disabled={!open} onChange={(e) => setVi(e.target.value)} /></label>
        {item.ocr_text && <p className="muted small">Máy đọc nguyên văn: “{item.ocr_text}”</p>}
      </div>
      {file.has_audio ? <>
        <Waveform importId={file.id} duration={file.duration_s ?? 0} view={view} onView={setView} span={span} onSpan={setSpan} speech={file.speech} disabled={!open} />
        {item.hits.length > 1 && <div className="chips small">{item.hits.map((h, n) => (
          <button type="button" key={h.start} disabled={!open} className={span?.start === h.start && span.end === h.end ? "on" : ""} onClick={() => choose(h)}>Lần đọc {n + 1} · {clock(h.start)}</button>
        ))}</div>}
        <p className="muted small">{!span && "Máy chưa tìm ra đoạn đọc. "}Kéo hai mốc để chỉnh, kéo trên nền để chọn lại, hoặc bấm vào chỗ có vạch dưới đáy để chọn cả vùng có tiếng.</p>
      </> : <p className="muted small">File này không có âm thanh, chỉ duyệt được chữ.</p>}
      {open && <>
        <div className="row wrap-row">
          <label className="check"><input type="checkbox" checked={text} disabled={!vi.trim()} onChange={(e) => setSaveText(e.target.checked)} /> Đưa vào từ điển</label>
          <label className="check"><input type="checkbox" checked={voice} disabled={!span} onChange={(e) => setSaveVoice(e.target.checked)} /> Đưa vào kho giọng đọc</label>
        </div>
        <div className="row wrap-row">
          <button className="btn primary" disabled={pending || !ede.trim() || (!text && !voice)} onClick={() => decide.mutate("approve")}>Duyệt</button>
          <button className="btn ghost" disabled={pending} onClick={() => decide.mutate("reject")}>Bỏ</button>
          <button className="btn ghost" disabled={pending || !dirty} onClick={() => save.mutate()}>Lưu, duyệt sau</button>
        </div>
      </>}
      {item.status === "approved" && <p className="alert ok">Đã duyệt{item.in_dictionary ? ", đã vào từ điển" : ""}{item.in_voice ? ", đã vào kho giọng đọc" : ""}.{!item.in_dictionary && !item.in_voice && " Từ điển đã có sẵn cặp này."}</p>}
      {item.status === "rejected" && canApprove && <button className="btn ghost" disabled={pending} onClick={() => decide.mutate("reopen")}>Mở lại để duyệt</button>}
      <ErrorBox error={save.error ?? decide.error} />
    </section>
  );
}
