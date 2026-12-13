import { useEffect, useRef, useState } from "react";
import { CheckCheck, Loader2, MessageCircle, RotateCcw, Send, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, apiGet, apiPost, formatApiError, type Message, type Simulation } from "@/lib/api";

const suggestions = ["Menu dikhao", "Delivery available hai?", "Table book karni hai"];
export default function Simulator() {
  const [phone, setPhone] = useState("923001234567");
  const [messages, setMessages] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    apiGet<Simulation>(`/simulator/messages?phone=${encodeURIComponent(phone)}`)
      .then(result => { if (active) setMessages(result.messages); })
      .catch(err => { if (active) setError(err instanceof ApiError ? formatApiError(err.body) : "Could not load this chat. Please try again."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [phone, retry]);
  useEffect(() => { scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" }); }, [messages, sending]);
  const send = async () => {
    const value = text.trim();
    if (!value || sending || loading) return;
    setSending(true); setError("");
    try {
      const result = await apiPost<Simulation>("/simulator/message", { phone, name: "Test Customer", text: value });
      setMessages(result.messages); setText("");
    } catch (err) { setError(err instanceof ApiError ? formatApiError(err.body) : "Message could not be sent. Your draft is saved below."); }
    finally { setSending(false); requestAnimationFrame(() => inputRef.current?.focus()); }
  };
  const reset = () => {
    if (text.trim() && !window.confirm("Start a new chat and discard your draft?")) return;
    setPhone(`9230${Math.floor(10000000 + Math.random() * 89999999)}`);
    setMessages([]); setText(""); setError("");
  };
  return <section data-testid="simulator" aria-label="Test simulator" className="mx-auto flex h-[min(680px,78dvh)] min-h-[440px] w-full max-w-4xl flex-col overflow-hidden rounded-3xl border border-border bg-card shadow-xl shadow-black/5">
    <header className="flex shrink-0 items-center gap-3 border-b border-border bg-card px-4 py-4 sm:px-6">
      <div className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-emerald-600 text-white"><MessageCircle size={23}/></div>
      <div className="min-w-0 flex-1"><h2 className="font-heading text-base font-bold sm:text-lg">Test your assistant</h2><p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted-foreground"><span className="h-1.5 w-1.5 rounded-full bg-emerald-500"/>Simulated customer chat</p></div>
      <Button data-testid="simulator-reset-button" onClick={reset} disabled={sending || loading} variant="outline" className="h-10 gap-2 rounded-xl px-3 text-xs"><RotateCcw size={14}/><span>New chat</span></Button>
    </header>
    <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border/60 bg-muted/30 px-4 py-2.5 text-[11px] text-muted-foreground sm:px-6"><span>Test Customer <span className="mx-1.5 opacity-40">/</span><span data-testid="simulator-phone" className="font-mono">+{phone}</span></span><span className="rounded-md bg-emerald-500/10 px-2 py-1 font-semibold text-emerald-700 dark:text-emerald-400">Test mode</span></div>
    <div ref={scrollRef} data-testid="simulator-messages" role="log" aria-label="Chat messages" aria-live="polite" aria-busy={loading || sending} className="subtle-scrollbar min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain bg-muted/20 p-4 sm:p-6">
      {loading ? <div role="status" className="flex h-full items-center justify-center gap-2 text-sm text-muted-foreground"><Loader2 size={18} className="animate-spin"/>Loading conversation…</div> : !messages.length && <div data-testid="simulator-empty" className="flex h-full min-h-52 flex-col items-center justify-center text-center"><div className="mb-4 grid h-16 w-16 place-items-center rounded-3xl border border-emerald-500/15 bg-emerald-500/10 text-emerald-600"><Sparkles size={28}/></div><h3 className="font-heading text-xl font-bold">A little chat. A full test.</h3><p className="mt-2 max-w-xs text-sm leading-6 text-muted-foreground">Try your menu, delivery questions or a reservation from a customer's point of view.</p><div className="mt-5 flex flex-wrap justify-center gap-2">{suggestions.map(value => <button key={value} onClick={() => { setText(value); inputRef.current?.focus(); }} className="rounded-full border border-border bg-card px-3 py-2 text-xs font-medium transition-colors hover:border-emerald-500/50 hover:bg-emerald-500/5">{value}</button>)}</div></div>}
      {messages.map(message => <div data-testid={`sim-message-${message.id}`} key={message.id} className={`flex ${message.direction === "in" ? "justify-end" : "justify-start"}`}><div className={`max-w-[88%] whitespace-pre-wrap break-words rounded-2xl px-4 py-3 text-sm leading-6 shadow-sm sm:max-w-[75%] ${message.direction === "in" ? "rounded-br-md bg-emerald-600 text-white" : "rounded-bl-md border border-border bg-card text-card-foreground"}`}><p className={`mb-1 text-[10px] font-bold uppercase tracking-wider ${message.direction === "in" ? "text-emerald-100" : "text-muted-foreground"}`}>{message.direction === "in" ? "You" : "Assistant"}</p>{message.text}<div className={`mt-1 flex items-center justify-end gap-1 text-[10px] ${message.direction === "in" ? "text-emerald-100" : "text-muted-foreground"}`}>{new Date(message.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}{message.direction === "in" && <CheckCheck size={13}/>}</div></div></div>)}
      {sending && <div data-testid="simulator-thinking" className="flex w-fit items-center gap-2 rounded-2xl border border-border bg-card px-4 py-3 text-xs text-muted-foreground"><Loader2 size={14} className="animate-spin"/>Assistant is thinking…</div>}
    </div>
    {error && <div role="alert" className="flex shrink-0 items-center justify-between gap-3 border-t border-rose-500/20 bg-rose-500/5 px-4 py-3 text-xs text-rose-600 dark:text-rose-400"><span>{error}</span><button onClick={() => setRetry(value => value + 1)} disabled={sending || loading} className="shrink-0 font-semibold underline">Reload chat</button></div>}
    <form onSubmit={event => { event.preventDefault(); void send(); }} className="shrink-0 border-t border-border bg-card p-3 sm:p-4"><div className="flex items-center gap-2 rounded-2xl border border-border bg-muted/30 p-1.5 focus-within:border-emerald-500/60"><Input ref={inputRef} aria-label="Message to test assistant" data-testid="simulator-message-input" value={text} disabled={sending || loading} onChange={event => setText(event.target.value)} placeholder="Type a message…" className="h-11 min-w-0 border-0 bg-transparent shadow-none focus-visible:ring-0"/><Button type="submit" aria-label="Send message" data-testid="simulator-send-button" disabled={sending || loading || !text.trim()} size="icon" className="h-11 w-11 shrink-0 rounded-xl bg-emerald-600 text-white hover:bg-emerald-700">{sending ? <Loader2 size={18} className="animate-spin"/> : <Send size={18}/>}</Button></div><p className="mt-2 text-center text-[10px] text-muted-foreground">Test activity can create orders and reservations in your workspace.</p></form>
  </section>;
}
