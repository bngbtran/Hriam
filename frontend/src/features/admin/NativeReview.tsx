// Trang duyệt của người bản ngữ: clip giọng nói, đề xuất từ, câu hỏi trợ lý chuyển tới. Mỗi mục: Đúng / Sai / Sửa.
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { EdeKeyboard } from "../../components/EdeKeyboard";
import { Badge, Empty, ErrorBox, LoadMore, PageHead, Spinner } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";

interface Clip { id: string; text: string | null; text_suggested: string; text_vi: string | null; seconds: number; source_video: string; start_s: number; status: string }
interface Suggestion { id: string; vi_word: string; vi_origin: string | null; candidate_ede: string; source_url: string | null; source_entry_id: string | null; status: string }
interface Question { id: string; question: string; answer: string | null; status: string }
interface Summary { suggestions: { pending: number; reviewed: number; rate: number | null }; clips: Record<string, number>; questions_open: number }
type Decision = { decision: "correct" | "wrong" | "corrected"; correction?: string };

const TABS = [["clips", "Giọng nói"], ["suggestions", "Từ, câu mới"], ["questions", "Câu hỏi"]] as const;

function usePages<T>(path: string) {
  return useInfiniteQuery({
    queryKey: ["review", path], initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => api.page<T[]>(`/review/${path}`, { cursor: pageParam }),
    getNextPageParam: (last) => last.meta.next_cursor ?? null,
  });
}

export function NativeReview() {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("clips");
  const s = useQuery({ queryKey: ["review", "summary"], queryFn: () => api.get<Summary>("/review/summary") });
  const counts = { clips: s.data?.clips.pending ?? 0, suggestions: s.data?.suggestions.pending ?? 0, questions: s.data?.questions_open ?? 0 };
  return (
    <>
      <PageHead eyebrow="Quản trị" title="Duyệt của người bản ngữ">
        Chọn Đúng, Sai hoặc Sửa. Mục đã duyệt đi thẳng vào từ điển, giọng đọc và dữ liệu huấn luyện.
      </PageHead>
      <div className="chips">
        {TABS.map(([key, label]) => <button key={key} className={tab === key ? "on" : ""} onClick={() => setTab(key)}>{label} ({counts[key]})</button>)}
      </div>
      {tab === "clips" ? <Clips /> : tab === "suggestions" ? <Suggestions rate={s.data?.suggestions.rate ?? null} /> : <Questions />}
    </>
  );
}

function ReviewActions({ path, initial, children }: { path: string; initial: string; children?: ReactNode }) {
  const qc = useQueryClient();
  const { can } = useAuth();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(initial);
  const input = useRef<HTMLTextAreaElement>(null);
  const send = useMutation({ mutationFn: (d: Decision) => api.post(`/review/${path}`, d), onSuccess: () => qc.invalidateQueries({ queryKey: ["review"] }) });
  if (!can("lexicon.approve")) return <p className="muted small">Bạn xem được nhưng chưa có quyền duyệt.</p>;
  return (
    <div className="review-actions">
      <div className="row">
        {children}
        <button className="btn primary" disabled={send.isPending} onClick={() => send.mutate({ decision: "correct" })}>Đúng</button>
        <button className="btn ghost" disabled={send.isPending} onClick={() => send.mutate({ decision: "wrong" })}>Sai</button>
        <button className="btn ghost" aria-expanded={editing} onClick={() => setEditing(!editing)}>Sửa</button>
      </div>
      {editing && (
        <div className="form">
          <label>Chữ Ê Đê đúng<textarea ref={input} rows={2} lang="rad" value={text} onChange={(e) => setText(e.target.value)} /></label>
          <EdeKeyboard target={input} onChange={setText} compact />
          <button className="btn primary" disabled={!text.trim() || send.isPending} onClick={() => send.mutate({ decision: "corrected", correction: text })}>Lưu bản sửa</button>
        </div>
      )}
      <ErrorBox error={send.error} />
    </div>
  );
}

function ClipPlayer({ id }: { id: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const load = useMutation({ mutationFn: () => api.blob(`/review/clips/${id}/audio`), onSuccess: (b) => setUrl(URL.createObjectURL(b)) });
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  useEffect(() => { if (url) void audio.current?.play().catch(() => undefined); }, [url]);
  return (
    <>
      <button className="btn ghost" disabled={load.isPending} onClick={() => (url ? void audio.current?.play() : load.mutate())}>▶ Nghe</button>
      {url && <audio ref={audio} src={url} />}
      {load.error && <span className="field-error">Không tải được âm thanh.</span>}
    </>
  );
}

function Clips() {
  const q = usePages<Clip>("clips");
  const rows = q.data?.pages.flatMap((p) => p.data) ?? [];
  if (q.isLoading) return <Spinner />;
  return (
    <>
      <p className="muted small">Nghe mẫu giọng rồi so với chữ. Chữ lấy từ slide bài giảng nên có thể sai dấu; âm thanh có thể bị cắt thiếu.</p>
      <ErrorBox error={q.error} />
      {!rows.length && <Empty motif="than-lan">Không còn mẫu giọng chờ duyệt.</Empty>}
      <ul className="list">
        {rows.map((c) => (
          <li key={c.id} className="list-item">
            <span className="row-between"><b className="review-text" lang="rad">{c.text_suggested}</b>
              <a className="small" href={`${c.source_video}&t=${Math.floor(c.start_s)}s`} target="_blank" rel="noreferrer">Xem trong video</a></span>
            <span className="muted small">{c.text_vi || "Chưa có nghĩa"} · {c.seconds} giây</span>
            <ReviewActions path={`clips/${c.id}`} initial={c.text_suggested}><ClipPlayer id={c.id} /></ReviewActions>
          </li>
        ))}
      </ul>
      <LoadMore hasMore={!!q.hasNextPage} onClick={() => q.fetchNextPage()} loading={q.isFetchingNextPage} />
    </>
  );
}

function Suggestions({ rate }: { rate: number | null }) {
  const qc = useQueryClient();
  const q = usePages<Suggestion>("suggestions");
  const [word, setWord] = useState("");
  const [synonyms, setSynonyms] = useState("");
  const gen = useMutation({
    mutationFn: () => api.post<{ created: unknown[]; skipped: Record<string, number> }>("/review/suggestions/generate",
      { vi_word: word, synonyms: synonyms.split(",").map((s) => s.trim()).filter(Boolean) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["review"] }),
  });
  const rows = q.data?.pages.flatMap((p) => p.data) ?? [];
  return (
    <>
      <form className="card form" onSubmit={(e) => { e.preventDefault(); gen.mutate(); }}>
        <label>Từ tiếng Việt đã có trong từ điển<input value={word} onChange={(e) => setWord(e.target.value)} placeholder="Ví dụ: phòng" required /></label>
        <label>Từ đồng nghĩa, cách nhau bằng dấu phẩy<input value={synonyms} onChange={(e) => setSynonyms(e.target.value)} placeholder="Để trống để AI gợi ý từ tiếng Việt" /></label>
        <div className="row"><button className="btn primary" disabled={!word.trim() || gen.isPending}>{gen.isPending ? "Đang tìm…" : "Tạo đề xuất"}</button>
          {gen.data && <span className="muted small">Đã tạo {gen.data.created.length} đề xuất; {gen.data.skipped.known} đã có; {gen.data.skipped.no_source} không có nguồn Ê Đê.</span>}</div>
        <ErrorBox error={gen.error} />
      </form>
      <p className="muted small">AI chỉ gợi ý từ tiếng Việt. Từ Ê Đê luôn lấy từ từ điển đã duyệt hoặc trang có nguồn.{rate !== null && ` Tỉ lệ chấp nhận: ${Math.round(rate * 100)}%.`}</p>
      <ErrorBox error={q.error} />
      {q.isLoading ? <Spinner /> : !rows.length && <Empty motif="rua">Không có đề xuất chờ duyệt.</Empty>}
      <ul className="list">
        {rows.map((s) => (
          <li key={s.id} className="list-item">
            <span><b>{s.vi_word}</b> = <b className="review-text" lang="rad">{s.candidate_ede}</b></span>
            <span className="muted small">{s.vi_origin ? `Đồng nghĩa với “${s.vi_origin}” · ` : "Từ slide bài giảng, đọc bằng máy · "}Nguồn: {s.source_entry_id ? <Link to={`/dictionary/${s.source_entry_id}`}>mục từ điển</Link>
              : <a href={s.source_url ?? ""} target="_blank" rel="noreferrer">{s.source_url}</a>}</span>
            <ReviewActions path={`suggestions/${s.id}`} initial={s.candidate_ede} />
          </li>
        ))}
      </ul>
      <LoadMore hasMore={!!q.hasNextPage} onClick={() => q.fetchNextPage()} loading={q.isFetchingNextPage} />
    </>
  );
}

function Questions() {
  const q = usePages<Question>("questions");
  const rows = q.data?.pages.flatMap((p) => p.data) ?? [];
  if (q.isLoading) return <Spinner />;
  return (
    <>
      <ErrorBox error={q.error} />
      {!rows.length && <Empty motif="chuon-chuon">Không có câu hỏi nào đang chờ.</Empty>}
      <ul className="list">{rows.map((x) => <QuestionItem key={x.id} item={x} />)}</ul>
      <LoadMore hasMore={!!q.hasNextPage} onClick={() => q.fetchNextPage()} loading={q.isFetchingNextPage} />
    </>
  );
}

function QuestionItem({ item }: { item: Question }) {
  const qc = useQueryClient();
  const { can } = useAuth();
  const [answer, setAnswer] = useState("");
  const send = useMutation({ mutationFn: (text: string | null) => api.post(`/review/questions/${item.id}`, { answer: text }), onSuccess: () => qc.invalidateQueries({ queryKey: ["review"] }) });
  return (
    <li className="list-item">
      <span className="row-between"><b>{item.question}</b><Badge status="pending" /></span>
      {can("lexicon.approve") && (
        <div className="form">
          <label>Trả lời<textarea rows={2} value={answer} onChange={(e) => setAnswer(e.target.value)} /></label>
          <div className="row">
            <button className="btn primary" disabled={!answer.trim() || send.isPending} onClick={() => send.mutate(answer)}>Gửi trả lời</button>
            <button className="btn ghost" disabled={send.isPending} onClick={() => send.mutate(null)}>Bỏ qua</button>
          </div>
          <ErrorBox error={send.error} />
        </div>
      )}
    </li>
  );
}
