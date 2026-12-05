// Trợ lý Hriăm dạng trò chuyện: hiểu các câu trước, dịch theo ngữ cảnh, gặp từ đồng âm chưa rõ nghĩa thì đưa lựa chọn.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Pronounce } from "../../components/Pronounce";
import { ErrorBox } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";

interface Sense { word: string; pick: number | null; options: { meaning: string; ede: string | null }[] }
interface Turn {
  trace_id: string; session_id: string; question: string; answer: string; route: string; speak: string | null; score: number | null;
  entries: { ede: string; vi: string; entry_id: string | null }[]; senses: Sense[];
  translation: { source_text: string; text: string; source: string; target: string; machine: boolean; notes: string[] } | null;
  router: string; model?: { choice: Model | null; used: string | null; failed: boolean } | null;
}
interface Choice { trace_id: string; at: number; index: number }
interface Sent { question: string; choice?: Choice }
interface Chat { session_id: string; title: string }
type Model = "gemini" | "hriam";
interface ModelState { available: boolean; model: string | null; reason: string | null }
interface Models { default: Model | null; gemini: ModelState; hriam: ModelState }

const MODEL_KEY = "hriam.assistant-model";
const MODEL_NAMES: Record<Model, string> = { gemini: "Gemini", hriam: "Mô hình Hriăm" };

const SAMPLES = ["ba tiếng Ê Đê là gì?", "dịch: Ba mua ba con bò", "êsei nghĩa là gì?", "luyện đọc từ adiê"];
// Khách không có danh sách trên máy chủ: trình duyệt tự nhớ mã các cuộc trò chuyện
const GUEST = "hriam-chats";
const guestChats = (): Chat[] => {
  try { return JSON.parse(localStorage.getItem(GUEST) ?? "[]") as Chat[]; } catch { return []; }
};
const saveGuest = (chats: Chat[]) => { try { localStorage.setItem(GUEST, JSON.stringify(chats.slice(0, 30))); } catch { /* chế độ riêng tư */ } };

export function AssistantPage() {
  const { user, ready } = useAuth();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const session = params.get("c") ?? undefined;
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [waiting, setWaiting] = useState<string | null>(null);
  const [guests, setGuests] = useState(guestChats);
  const [listOpen, setListOpen] = useState(false);
  const shown = useRef<string | undefined>(undefined); // cuộc trò chuyện đang hiện trong `turns`
  const current = useRef(session);
  current.current = session;
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  const models = useQuery({ queryKey: ["assistant-models"], queryFn: () => api.get<Models>("/assistant/models"), staleTime: 30_000 });
  const [chosen, setChosen] = useState<Model | null>(() => {
    try { const v = localStorage.getItem(MODEL_KEY); return v === "gemini" || v === "hriam" ? v : null; } catch { return null; }
  });
  // đã chọn mà mô hình đó đang không chạy thì dùng mô hình mặc định, nhưng vẫn nhớ lựa chọn cho lần sau
  const model: Model | null = chosen && models.data?.[chosen].available ? chosen : models.data?.default ?? null;
  function pick(m: Model) {
    setChosen(m);
    try { localStorage.setItem(MODEL_KEY, m); } catch { /* chế độ riêng tư: bỏ qua */ }
    box.current?.focus();
  }

  const mine = useQuery({ queryKey: ["chats", user?.id], enabled: !!user, queryFn: () => api.get<Chat[]>("/assistant/sessions") });
  const chats = user ? mine.data ?? [] : guests;
  const history = useQuery({
    queryKey: ["chat", session, user?.id], enabled: ready && !!session && shown.current !== session, gcTime: 0,
    queryFn: () => api.get<Turn[]>(`/assistant/sessions/${session}`),
  });
  useEffect(() => {
    if (!session) { shown.current = undefined; setTurns([]); } else if (history.data && shown.current !== session) {
      shown.current = session;
      setTurns(history.data);
    }
  }, [session, history.data]);
  useEffect(() => { if (turns.length || waiting) end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [turns, waiting]);
  useEffect(() => {
    const el = box.current;
    if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 180)}px`; }
  }, [text]);

  const ask = useMutation({
    mutationFn: (m: Sent & { from?: string; model?: Model | null }) => api.post<Turn>("/assistant/ask", { question: m.question, choice: m.choice, session_id: m.from, model: m.model ?? undefined }),
    onSuccess: (turn, m) => {
      if (current.current === m.from) { // người dùng chưa mở cuộc trò chuyện khác
        shown.current = turn.session_id;
        setTurns((all) => [...all, turn]);
        if (!m.from) setParams({ c: turn.session_id }, { replace: true });
      }
      if (user) void qc.invalidateQueries({ queryKey: ["chats"] });
      else {
        const old = guestChats();
        const title = old.find((c) => c.session_id === turn.session_id)?.title ?? m.question.slice(0, 80);
        const next = [{ session_id: turn.session_id, title }, ...old.filter((c) => c.session_id !== turn.session_id)];
        saveGuest(next);
        setGuests(next);
      }
    },
    onError: (_, m) => { if (!m.choice) setText((t) => t || m.question); },
    onSettled: () => setWaiting(null),
  });
  const vote = useMutation({
    mutationFn: ({ turn, helpful }: { turn: Turn; helpful: boolean }) => api.post("/assistant/feedback", { trace_id: turn.trace_id, helpful }),
    onSuccess: (_, { turn, helpful }) => setTurns((all) => all.map((t) => (t.trace_id === turn.trace_id ? { ...t, score: Number(helpful) } : t))),
  });

  function send(m: Sent) {
    const question = m.question.trim();
    if (!question || ask.isPending) return;
    setWaiting(question);
    if (!m.choice) setText("");
    ask.mutate({ ...m, question, from: session, model });
    box.current?.focus();
  }
  function open(id?: string) {
    setListOpen(false);
    ask.reset();
    if (id !== session) { setTurns([]); setParams(id ? { c: id } : {}); }
    box.current?.focus();
  }
  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter khi bộ gõ tiếng Việt còn đang ghép chữ thì không gửi
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send({ question: text }); }
  }

  const empty = !turns.length && !waiting && !history.isFetching;
  return (
    <div className="wrap assistant">
      <aside className={`chat-list${listOpen ? " open" : ""}`} aria-label="Các cuộc trò chuyện">
        <button type="button" className="btn primary" onClick={() => open()}>+ Trò chuyện mới</button>
        <nav>
          {chats.map((c) => (
            <button type="button" key={c.session_id} className={c.session_id === session ? "on" : ""} title={c.title}
              aria-current={c.session_id === session ? "page" : undefined} onClick={() => open(c.session_id)}>{c.title}</button>
          ))}
          {!chats.length && <p className="muted small">Các cuộc trò chuyện sẽ hiện ở đây.</p>}
        </nav>
        {!user && <p className="muted small"><Link to="/login">Đăng nhập</Link> để xem lại trên máy khác.</p>}
      </aside>

      <section className="chat-main" aria-label="Trợ lý Hriăm">
        <button type="button" className="btn chat-list-toggle" aria-expanded={listOpen} onClick={() => setListOpen((o) => !o)}>☰ Các cuộc trò chuyện</button>
        {empty && (
          <div className="chat-empty">
            <h1>Bạn muốn dịch hay học gì hôm nay?</h1>
            <p className="muted">Nhắn từ, câu cần dịch hoặc hỏi tiếp câu trước. Từ có nhiều nghĩa như “ba”, mình sẽ dựa vào ngữ cảnh;
              chưa rõ thì mình hỏi lại chứ không đoán.</p>
            <div className="samples chat-samples">{SAMPLES.map((s) => <button key={s} type="button" onClick={() => send({ question: s })}>{s}</button>)}</div>
          </div>
        )}
        <div className="chat" aria-live="polite">
          {history.isFetching && <p className="muted"><span className="spin" /> Đang mở cuộc trò chuyện…</p>}
          {turns.map((t, i) => (
            <div key={t.trace_id} className="chat-pair">
              <p className="bubble me">{t.question}</p>
              <Answer turn={t} last={i === turns.length - 1} busy={ask.isPending} onChoose={(choice, meaning) => send({ question: meaning, choice })}
                onVote={(helpful) => vote.mutate({ turn: t, helpful })} voting={vote.isPending} />
            </div>
          ))}
          {waiting && (
            <div className="chat-pair">
              <p className="bubble me">{waiting}</p>
              <p className="reply muted"><span className="spin" /> Đang xem ngữ cảnh và dịch…</p>
            </div>
          )}
          <div ref={end} className="chat-end" />
        </div>
        <div className="composer">
          <ErrorBox error={ask.error ?? vote.error ?? history.error} />
          {models.data && <ModelSwitch models={models.data} model={model} onPick={pick} />}
          <form className="chat-form" onSubmit={(e) => { e.preventDefault(); send({ question: text }); }}>
            <label className="sr-only" htmlFor="ask">Tin nhắn</label>
            <textarea id="ask" ref={box} rows={1} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} onKeyDown={onKey}
              placeholder="Nhắn từ hoặc câu cần dịch…" />
            <button className="btn primary" disabled={!text.trim() || ask.isPending}>Gửi</button>
          </form>
          <p className="muted small">Câu hỏi được lưu để cải thiện trợ lý. Đừng nhập thông tin cá nhân. <Link to="/privacy">Quyền riêng tư</Link></p>
        </div>
      </section>
    </div>
  );
}

function Answer({ turn, last, busy, onChoose, onVote, voting }: {
  turn: Turn; last: boolean; busy: boolean; voting: boolean; onChoose: (c: Choice, meaning: string) => void; onVote: (helpful: boolean) => void;
}) {
  const [copied, setCopied] = useState(false);
  const tr = turn.translation;
  const asking = turn.senses.findIndex((s) => s.pick === null);
  const choose = (at: number, index: number) => onChoose({ trace_id: turn.trace_id, at, index }, turn.senses[at].options[index].meaning);
  async function copy() {
    try { await navigator.clipboard.writeText(tr?.text ?? turn.answer); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* bị chặn */ }
  }
  return (
    <div className="reply">
      {tr ? (
        <div className="reply-translation">
          <p className="big" lang={tr.target === "ede" ? "rad" : "vi"}>{tr.text}</p>
          {tr.machine && <p className="muted small">Bản dịch máy của nhóm Hriăm, chưa được người bản ngữ kiểm chứng.</p>}
          {tr.notes.length > 0 && <p className="answer">{tr.notes.join("\n")}</p>}
        </div>
      ) : <p className="answer">{turn.answer}</p>}

      {turn.route === "clarify" && asking >= 0 && (
        <div className="sense-options" role="group" aria-label={`Chọn nghĩa của “${turn.senses[asking].word}”`}>
          {turn.senses[asking].options.map((o, i) => (
            <button type="button" key={o.meaning} disabled={busy} onClick={() => choose(asking, i)}>
              <strong>{o.meaning}</strong>
              {o.ede ? <span lang="rad">{o.ede}</span> : <span className="muted">từ điển chưa có</span>}
            </button>
          ))}
        </div>
      )}
      {turn.route !== "clarify" && last && turn.senses.map((s, at) => s.options.map((o, i) => (i === s.pick ? null : (
        <button type="button" key={`${at}-${o.meaning}`} className="sense-change" disabled={busy} onClick={() => choose(at, i)}>
          “{s.word}” là {o.meaning}?
        </button>
      ))))}

      {turn.speak && <p><Pronounce text={turn.speak} /></p>}
      {turn.entries.length > 0 && <p className="small muted">Nguồn: {turn.entries.map((e, i) => (
        <span key={`${e.ede}-${i}`}>{i > 0 && ", "}{e.entry_id ? <Link to={`/dictionary/${e.entry_id}`} lang="rad">{e.ede}</Link>
          : "câu ví dụ trong từ điển"}</span>))}</p>}
      <ModelUsed turn={turn} />
      <p className="reply-tools">
        <button type="button" className="icon" onClick={copy} aria-label="Sao chép" title="Sao chép">{copied ? "✓" : "⧉"}</button>
        {([[true, "👍", "Câu trả lời hữu ích"], [false, "👎", "Câu trả lời chưa đúng"]] as const).map(([helpful, icon, label]) => (
          <button type="button" key={icon} className={`icon${turn.score === Number(helpful) ? " on" : ""}`} aria-label={label} title={label}
            aria-pressed={turn.score === Number(helpful)} disabled={voting} onClick={() => onVote(helpful)}>{icon}</button>
        ))}
      </p>
    </div>
  );
}

function ModelSwitch({ models, model, onPick }: { models: Models; model: Model | null; onPick: (m: Model) => void }) {
  const down = (["gemini", "hriam"] as const).filter((m) => !models[m].available);
  return (
    <div className="engine-switch assistant-model" role="group" aria-label="Mô hình trả lời" aria-describedby="model-note">
      <span className="engine-label">Trả lời bằng</span>
      {(["gemini", "hriam"] as const).map((m) => (
        <button type="button" key={m} aria-pressed={model === m} className={model === m ? "on" : ""} disabled={!models[m].available}
          title={models[m].reason ?? models[m].model ?? undefined} onClick={() => onPick(m)}>{MODEL_NAMES[m]}</button>
      ))}
      <span className="engine-note" id="model-note">
        {model === "gemini" ? "Câu hỏi của bạn được gửi tới Google (Gemini) để hiểu ý. Chữ Ê Đê vẫn chỉ lấy từ từ điển."
          : model === "hriam" ? "Chạy trên máy chủ dự án, không gửi câu hỏi ra ngoài."
            : "Chưa có mô hình nào chạy: trợ lý trả lời bằng bộ luật, không gửi câu hỏi ra ngoài."}
        {down.map((m) => <span key={m} className="model-down"> {MODEL_NAMES[m]} chưa dùng được: {models[m].reason}</span>)}
      </span>
    </div>
  );
}

function ModelUsed({ turn }: { turn: Turn }) {
  const m = turn.model;
  if (!m) return null; // câu trả lời cũ, từ trước khi có nút chọn mô hình
  const name = m.choice ? MODEL_NAMES[m.choice] : "LLM";
  const text = m.used ? `Trả lời bằng ${name} (${m.used})`
    : turn.router === "choice" ? "Theo nghĩa bạn chọn, không cần mô hình"
      : m.failed ? `${name} không phản hồi nên trả lời bằng bộ luật` : "Trả lời bằng bộ luật";
  return <p className="model-used muted small">{text}</p>;
}
