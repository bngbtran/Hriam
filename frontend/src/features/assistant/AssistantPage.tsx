// Trợ lý Hriăm: tra từ, nghe đọc mẫu, luyện đọc. Từ Ê Đê chỉ lấy từ từ điển đã duyệt.
import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Pronounce } from "../../components/Pronounce";
import { ErrorBox, PageHead } from "../../components/ui";
import { api } from "../../lib/api";

interface Reply {
  trace_id: string; session_id: string; answer: string; route: string; speak: string | null; ticket_id: string | null;
  entries: { ede: string; vi: string; entry_id: string | null }[];
}
interface Message { id: number; question: string; reply?: Reply; vote?: boolean }

const ROUTES: Record<string, string> = { lookup: "Tra từ điển", pronounce: "Đọc mẫu", practice: "Luyện đọc", general: "Trò chuyện", escalate: "Chuyển người bản ngữ" };
const SAMPLES = ["ăn cơm tiếng Ê Đê là gì?", "êsei nghĩa là gì?", "đọc từ êsei", "luyện đọc từ adiê"];

export function AssistantPage() {
  const [text, setText] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const session = useRef<string | undefined>(undefined);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { if (messages.length) end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [messages]);

  const ask = useMutation({
    mutationFn: (m: Message) => api.post<Reply>("/assistant/ask", { question: m.question, session_id: session.current }),
    onSuccess: (reply, m) => {
      session.current = reply.session_id;
      setMessages((all) => all.map((x) => (x.id === m.id ? { ...x, reply } : x)));
    },
    onError: (_, m) => { setMessages((all) => all.filter((x) => x.id !== m.id)); setText(m.question); },
  });
  const vote = useMutation({
    mutationFn: ({ m, helpful }: { m: Message; helpful: boolean }) => api.post("/assistant/feedback", { trace_id: m.reply!.trace_id, helpful }),
    onSuccess: (_, { m, helpful }) => setMessages((all) => all.map((x) => (x.id === m.id ? { ...x, vote: helpful } : x))),
  });
  function send(question: string) {
    const q = question.trim();
    if (!q || ask.isPending) return;
    const m = { id: Date.now(), question: q };
    setMessages((all) => [...all, m]);
    setText("");
    ask.mutate(m);
  }

  return (
    <div className="wrap page narrow">
      <PageHead eyebrow="Trợ lý" title="Hỏi trợ lý Hriăm">
        Tra từ, nghe đọc mẫu và luyện đọc. Từ Ê Đê luôn lấy từ từ điển đã duyệt; câu nào chưa có sẽ được chuyển cho người bản ngữ.
      </PageHead>
      <div className="chat" aria-live="polite">
        {messages.map((m) => (
          <div key={m.id} className="chat-pair">
            <p className="bubble me">{m.question}</p>
            {!m.reply ? <p className="bubble"><span className="spin" /> Đang tìm…</p> : (
              <div className="bubble">
                <p className="muted small">{ROUTES[m.reply.route] ?? m.reply.route}</p>
                <p className="answer">{m.reply.answer}</p>
                {m.reply.speak && <p><Pronounce text={m.reply.speak} /></p>}
                {m.reply.entries.length > 0 && <p className="small">Nguồn: {m.reply.entries.map((e, i) => (
                  <span key={`${e.ede}-${i}`}>{i > 0 && ", "}{e.entry_id ? <Link to={`/dictionary/${e.entry_id}`} lang="rad">{e.ede}</Link>
                    : "câu ví dụ trong từ điển"}</span>))}</p>}
                <p className="row">
                  {([[true, "👍", "Câu trả lời hữu ích"], [false, "👎", "Câu trả lời chưa đúng"]] as const).map(([helpful, icon, label]) => (
                    <button key={icon} className={`icon${m.vote === helpful ? " on" : ""}`} aria-label={label} title={label}
                      aria-pressed={m.vote === helpful} disabled={vote.isPending} onClick={() => vote.mutate({ m, helpful })}>{icon}</button>
                  ))}
                  {m.vote !== undefined && <span className="muted small">Cảm ơn bạn.</span>}
                </p>
              </div>
            )}
          </div>
        ))}
        <div ref={end} />
      </div>
      <ErrorBox error={ask.error ?? vote.error} />
      <form className="chat-form" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <label className="sr-only" htmlFor="ask">Câu hỏi</label>
        <input id="ask" value={text} maxLength={500} onChange={(e) => setText(e.target.value)} placeholder="Ví dụ: ăn cơm tiếng Ê Đê là gì?" autoComplete="off" />
        <button className="btn primary" disabled={!text.trim() || ask.isPending}>Hỏi</button>
      </form>
      <div className="samples chat-samples">{SAMPLES.map((s) => <button key={s} type="button" onClick={() => send(s)}>{s}</button>)}</div>
      <p className="muted small">Câu hỏi được lưu để cải thiện trợ lý. Đừng nhập thông tin cá nhân. <Link to="/privacy">Quyền riêng tư</Link></p>
    </div>
  );
}
