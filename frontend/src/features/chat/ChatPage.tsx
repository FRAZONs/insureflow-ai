import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import {
  agentApi,
  streamMessage,
  type ChatMessage,
  type PendingAction,
  type ToolStatusEvent,
} from '../../api/agent';
import { ApiError } from '../../api/client';
import { EASE } from '../../components/fx/motion';
import { PageHeader } from '../../components/ui';
import { Icon } from '../../components/ui/Icon';
import { CardView } from './Cards';
import { ConfirmationCard } from './Confirmation';

type UiMessage = ChatMessage & { steps?: ToolStatusEvent[] };

function upsertStep(steps: ToolStatusEvent[], next: ToolStatusEvent): ToolStatusEvent[] {
  const i = steps.findIndex((s) => s.id === next.id);
  if (i === -1) return [...steps, next];
  const copy = steps.slice();
  copy[i] = next;
  return copy;
}

function StepChips({ steps, live = false }: { steps: ToolStatusEvent[]; live?: boolean }) {
  if (steps.length === 0) return null;
  return (
    <ul className="mb-2 flex flex-wrap gap-1.5" aria-label={live ? 'Assistant is working' : 'Tools used'}>
      {steps.map((s) => (
        <motion.li
          key={s.id}
          layout
          initial={{ opacity: 0, scale: 0.9 }}
          animate={{ opacity: 1, scale: 1 }}
          className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${
            s.state === 'error'
              ? 'border-rose-400/30 bg-rose-400/10 text-rose-200'
              : 'border-white/10 bg-white/[0.05] text-fg-muted'
          }`}
        >
          {s.state === 'running' ? (
            <span className="h-3 w-3 animate-spin rounded-full border-2 border-white/20 border-t-accent" aria-hidden />
          ) : s.state === 'done' ? (
            <Icon name="check" className="h-3 w-3 text-emerald-300" />
          ) : (
            <Icon name="close" className="h-3 w-3" />
          )}
          <span>{s.label}</span>
          {s.state !== 'running' && s.summary && <span className="text-fg-faint">· {s.summary}</span>}
        </motion.li>
      ))}
    </ul>
  );
}

function Avatar({ role }: { role: 'user' | 'assistant' }) {
  return role === 'assistant' ? (
    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-500 text-white shadow-glow">
      <Icon name="sparkle" className="h-4 w-4" />
    </span>
  ) : (
    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-white/10 text-fg-soft">
      <Icon name="profile" className="h-4 w-4" />
    </span>
  );
}

function Bubble({ message }: { message: UiMessage }) {
  const mine = message.role === 'user';
  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, ease: EASE }}
      className={`flex gap-3 ${mine ? 'flex-row-reverse' : ''}`}
    >
      <Avatar role={message.role} />
      <div className={`min-w-0 max-w-[88%] ${mine ? 'text-right' : ''}`}>
        {!mine && message.steps && <StepChips steps={message.steps} />}
        {message.content && (
          <div
            className={`inline-block whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-left text-sm leading-relaxed ${
              mine
                ? 'rounded-tr-md bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-glow'
                : 'rounded-tl-md border border-white/10 bg-white/[0.05] text-fg'
            }`}
          >
            {message.content}
          </div>
        )}
        {message.cards && message.cards.length > 0 && (
          <div className="mt-3 space-y-3 text-left">
            {message.cards.map((c, i) => (
              <CardView key={i} card={c} />
            ))}
          </div>
        )}
        {message.disclaimer && <p className="mt-2 text-left text-[11px] italic text-fg-faint">{message.disclaimer}</p>}
      </div>
    </motion.div>
  );
}

function Typing() {
  return (
    <div className="flex items-center gap-1.5 rounded-2xl rounded-tl-md border border-white/10 bg-white/[0.05] px-4 py-3" aria-label="Assistant is typing">
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="h-1.5 w-1.5 rounded-full bg-accent"
          animate={{ opacity: [0.25, 1, 0.25], y: [0, -3, 0] }}
          transition={{ duration: 1, repeat: Infinity, delay: i * 0.15 }}
        />
      ))}
    </div>
  );
}

export function ChatPage() {
  const qc = useQueryClient();
  const info = useQuery({ queryKey: ['agent', 'info'], queryFn: agentApi.info, staleTime: Infinity });
  const conversations = useQuery({ queryKey: ['agent', 'conversations'], queryFn: () => agentApi.conversations({ per_page: 30 }) });

  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [pending, setPending] = useState<PendingAction[]>([]);
  const [live, setLive] = useState<ToolStatusEvent[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  // Cancel any in-flight stream when leaving the page.
  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    endRef.current?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'end' });
  }, [messages, live, pending, busy]);

  const refreshList = useCallback(() => qc.invalidateQueries({ queryKey: ['agent', 'conversations'] }), [qc]);

  function errorText(e: unknown): string {
    if (e instanceof ApiError && e.status === 429) return 'You are sending requests too quickly. Please wait a moment and try again.';
    return e instanceof ApiError ? e.message : 'Something went wrong. Please try again.';
  }

  async function openConversation(id: string) {
    setShowHistory(false);
    setError(null);
    try {
      const c = await agentApi.conversation(id);
      setActiveId(c.id);
      setMessages(c.messages);
      setPending(c.pending_actions);
    } catch (e) {
      setError(errorText(e));
    }
  }

  function newChat() {
    abortRef.current?.abort();
    setActiveId(null);
    setMessages([]);
    setPending([]);
    setLive([]);
    setError(null);
    setShowHistory(false);
  }

  async function removeConversation(id: string) {
    try {
      await agentApi.deleteConversation(id);
      if (id === activeId) newChat();
      refreshList();
    } catch (e) {
      setError(errorText(e));
    }
  }

  async function send(text: string) {
    const content = text.trim();
    if (!content || busy) return;
    setError(null);
    setBusy(true);
    setInput('');
    setMessages((m) => [...m, { id: `local-${Date.now()}`, role: 'user', content }]);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    let steps: ToolStatusEvent[] = [];
    try {
      let id = activeId;
      if (!id) {
        id = (await agentApi.createConversation()).id;
        setActiveId(id);
      }
      for await (const ev of streamMessage(id, content, ctrl.signal)) {
        if (ev.event === 'tool_status') {
          steps = upsertStep(steps, ev.data);
          setLive(steps);
        } else if (ev.event === 'confirmation_required') {
          setPending((p) => (p.some((x) => x.action_id === ev.data.action_id) ? p : [...p, ev.data]));
        } else if (ev.event === 'message') {
          const done = steps;
          steps = [];
          setLive([]);
          setMessages((m) => [...m, { ...ev.data, role: 'assistant', steps: done }]);
        } else if (ev.event === 'error') {
          setError(ev.data.message);
        }
      }
    } catch (e) {
      if (!(e instanceof DOMException && e.name === 'AbortError')) setError(errorText(e));
    } finally {
      setBusy(false);
      setLive([]);
      abortRef.current = null;
      refreshList();
    }
  }

  async function confirm(a: PendingAction) {
    setActionBusy(a.action_id);
    setError(null);
    try {
      const res = await agentApi.confirm(a.action_id);
      setPending((p) => p.filter((x) => x.action_id !== a.action_id));
      setMessages((m) => [...m, { ...res.message, role: 'assistant' }]);
    } catch (e) {
      setError(errorText(e));
      setPending((p) => p.filter((x) => x.action_id !== a.action_id));
    } finally {
      setActionBusy(null);
    }
  }

  async function reject(a: PendingAction) {
    setActionBusy(a.action_id);
    try {
      await agentApi.reject(a.action_id);
      setPending((p) => p.filter((x) => x.action_id !== a.action_id));
      setMessages((m) => [
        ...m,
        { id: `local-${Date.now()}`, role: 'assistant', content: 'Okay, I cancelled that. Nothing was submitted.' },
      ]);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setActionBusy(null);
    }
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void send(input);
    }
  }

  const empty = messages.length === 0 && !busy;

  return (
    <div>
      <PageHeader
        eyebrow="AI assistant"
        title="Ask anything about your cover"
        subtitle="Compare plans, get a quote, check a claim or file one. I only act with your permission."
      />

      <div className="relative flex h-[calc(100dvh-14rem)] min-h-[30rem] flex-col overflow-hidden rounded-3xl border border-white/10 bg-ink-900/70 shadow-glass">
        {/* Toolbar */}
        <div className="flex items-center justify-between gap-2 border-b border-white/[0.07] px-4 py-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowHistory((s) => !s)}
              aria-expanded={showHistory}
              className="btn btn-secondary btn-sm"
            >
              <Icon name="history" className="h-4 w-4" />
              History
            </button>
            <button type="button" onClick={newChat} className="btn btn-secondary btn-sm">
              <Icon name="plus" className="h-4 w-4" />
              New chat
            </button>
          </div>
          {info.data && (
            <span
              className="flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1 text-xs text-fg-muted"
              title={info.data.mode === 'demo' ? 'No LLM key configured: using the built-in demo assistant' : `Model: ${info.data.model}`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${info.data.mode === 'demo' ? 'bg-amber-400' : 'bg-emerald-400'}`} />
              {info.data.mode === 'demo' ? 'Demo mode' : `Live · ${info.data.model ?? info.data.provider}`}
            </span>
          )}
        </div>

        {/* History drawer */}
        <AnimatePresence>
          {showHistory && (
            <motion.div
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ duration: 0.28, ease: EASE }}
              className="absolute inset-y-0 left-0 z-20 w-72 max-w-[85%] border-r border-white/10 bg-ink-900 p-3 pt-16"
            >
              <p className="mb-2 px-2 text-xs font-medium uppercase tracking-wider text-fg-muted">Conversations</p>
              {conversations.data && conversations.data.items.length === 0 && (
                <p className="px-2 text-sm text-fg-muted">No conversations yet.</p>
              )}
              <ul className="space-y-1 overflow-y-auto">
                {conversations.data?.items.map((c) => (
                  <li key={c.id} className="group flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => void openConversation(c.id)}
                      className={`min-w-0 flex-1 truncate rounded-lg px-3 py-2 text-left text-sm transition-colors ${
                        c.id === activeId ? 'bg-indigo-400/15 text-fg' : 'text-fg-soft hover:bg-white/[0.06]'
                      }`}
                    >
                      {c.title ?? 'New conversation'}
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete conversation ${c.title ?? ''}`}
                      onClick={() => void removeConversation(c.id)}
                      className="grid h-8 w-8 place-items-center rounded-lg text-fg-faint opacity-0 transition hover:bg-rose-400/10 hover:text-rose-300 group-hover:opacity-100 focus-visible:opacity-100"
                    >
                      <Icon name="trash" className="h-4 w-4" />
                    </button>
                  </li>
                ))}
              </ul>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Thread */}
        <div className="flex-1 space-y-5 overflow-y-auto px-4 py-5 sm:px-6" aria-live="polite">
          {empty && (
            <div className="mx-auto flex h-full max-w-xl flex-col items-center justify-center text-center">
              <motion.span
                initial={{ scale: 0.8, opacity: 0 }}
                animate={{ scale: 1, opacity: 1 }}
                transition={{ duration: 0.5, ease: EASE }}
                className="grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-500 text-white shadow-glow-lg"
              >
                <Icon name="sparkle" className="h-8 w-8" />
              </motion.span>
              <h2 className="mt-5 font-display text-2xl font-semibold tracking-tight text-fg">How can I help today?</h2>
              <p className="mt-1 text-sm text-fg-muted">Try one of these, or type your own question.</p>
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {(info.data?.suggested_prompts ?? []).map((p, i) => (
                  <motion.button
                    key={p}
                    type="button"
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.15 + i * 0.05 }}
                    onClick={() => void send(p)}
                    className="rounded-full border border-white/10 bg-white/[0.04] px-4 py-2 text-sm text-fg-soft transition hover:-translate-y-px hover:border-indigo-300/40 hover:bg-indigo-400/10 hover:text-fg"
                  >
                    {p}
                  </motion.button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m) => (
            <Bubble key={m.id} message={m} />
          ))}

          {busy && (
            <div className="flex gap-3">
              <Avatar role="assistant" />
              <div>
                <StepChips steps={live} live />
                {live.length === 0 || live.every((s) => s.state !== 'running') ? <Typing /> : null}
              </div>
            </div>
          )}

          {pending.map((a) => (
            <ConfirmationCard
              key={a.action_id}
              action={a}
              busy={actionBusy === a.action_id}
              onConfirm={() => void confirm(a)}
              onReject={() => void reject(a)}
            />
          ))}

          {error && (
            <div role="alert" className="rounded-xl border border-rose-400/25 bg-rose-400/[0.08] px-4 py-3 text-sm text-rose-100">
              {error}
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void send(input);
          }}
          className="border-t border-white/[0.07] p-3 sm:p-4"
        >
          <div className="flex items-end gap-2 rounded-2xl border border-white/10 bg-white/[0.04] p-2 transition focus-within:border-indigo-400/60 focus-within:ring-4 focus-within:ring-indigo-500/15">
            <label htmlFor="chat-input" className="sr-only">
              Message the assistant
            </label>
            <textarea
              id="chat-input"
              rows={1}
              maxLength={2000}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKey}
              placeholder="Ask about plans, quotes, claims…"
              className="max-h-32 min-h-[2.5rem] flex-1 resize-none bg-transparent px-2 py-2 text-sm text-fg placeholder-fg-faint focus:outline-none"
            />
            {busy ? (
              <button type="button" onClick={() => abortRef.current?.abort()} className="btn btn-secondary" aria-label="Stop">
                <Icon name="stop" className="h-4 w-4" />
              </button>
            ) : (
              <button type="submit" disabled={!input.trim()} className="btn btn-primary" aria-label="Send message">
                <Icon name="send" className="h-4 w-4" />
              </button>
            )}
          </div>
          <p className="mt-2 text-center text-[11px] text-fg-faint">
            Quotes are demonstration pricing, not actuarial advice. Enter to send, Shift+Enter for a new line.
          </p>
        </form>
      </div>
    </div>
  );
}
