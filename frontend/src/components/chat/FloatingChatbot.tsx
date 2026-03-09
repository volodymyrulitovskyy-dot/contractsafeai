"use client";

import { useEffect, useRef, useState } from "react";
import { BotMessageSquare, Send, X, Sparkles } from "lucide-react";
import ReactMarkdown from "react-markdown";
import toast from "react-hot-toast";
import { chatWithContracts } from "@/lib/api";
import { cn } from "@/lib/utils";

type ChatMessage = {
  role: "user" | "assistant";
  content: string;
  citations?: Array<{
    document_title?: string;
    page_number?: number | null;
    confidence?: number;
    snippet?: string;
  }>;
  retrieval_confidence?: number;
};

type FloatingChatbotProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  suggestedContractId?: string;
};

const SUGGESTIONS = [
  "What are the payment terms?",
  "When does this contract expire?",
  "List key obligations and due dates.",
];

export default function FloatingChatbot({
  open,
  onOpenChange,
  suggestedContractId = "",
}: FloatingChatbotProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [contractId, setContractId] = useState("");
  const [scopeTouched, setScopeTouched] = useState(false);
  const endRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    if (endRef.current) endRef.current.scrollIntoView({ behavior: "smooth" });
  }, [messages, open]);

  useEffect(() => {
    if (!open) return;
    const timeout = window.setTimeout(() => inputRef.current?.focus(), 100);
    return () => window.clearTimeout(timeout);
  }, [open]);

  useEffect(() => {
    if (scopeTouched) return;
    if (!suggestedContractId) return;
    setContractId(suggestedContractId);
  }, [scopeTouched, suggestedContractId]);

  useEffect(() => {
    if (!open) return;
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") onOpenChange(false);
    };
    window.addEventListener("keydown", onEscape);
    return () => window.removeEventListener("keydown", onEscape);
  }, [onOpenChange, open]);

  const sendMessage = async (message: string) => {
    const normalized = message.trim();
    if (!normalized || loading) return;

    const userMessage: ChatMessage = { role: "user", content: normalized };
    setMessages((prev) => [...prev, userMessage]);
    setInput("");
    setLoading(true);

    try {
      const history = messages.map((m) => ({ role: m.role, content: m.content }));
      const res = await chatWithContracts(normalized, contractId || undefined, history);

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.answer,
          citations: res.citations,
          retrieval_confidence: res.retrieval_confidence,
        },
      ]);
    } catch (err: any) {
      toast.error(err?.message || "Chat failed");
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "I ran into an error. Please try again." },
      ]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      {open && (
        <button
          type="button"
          aria-label="Close AI Chatbot"
          onClick={() => onOpenChange(false)}
          className="fixed inset-0 z-[78] bg-slate-950/30 md:hidden"
        />
      )}

      <section
        className={cn(
          "fixed bottom-[5.5rem] right-4 z-[79] flex h-[72vh] w-[min(420px,calc(100vw-1.5rem))] flex-col overflow-hidden rounded-3xl border border-slate-200/70 bg-white shadow-[0_24px_60px_rgba(15,23,42,0.28)] transition-all duration-220 ease-out will-change-transform md:bottom-24 md:right-6 md:h-[620px] md:w-[420px]",
          open ? "pointer-events-auto translate-y-0 opacity-100" : "pointer-events-none translate-y-5 opacity-0"
        )}
      >
        <header className="flex items-center justify-between border-b border-slate-100 bg-gradient-to-r from-slate-950 via-slate-900 to-slate-800 px-4 py-3 text-white">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-2xl bg-white/10">
              <BotMessageSquare className="h-4 w-4" />
            </span>
            <div>
              <p className="text-sm font-semibold">AI Chatbot</p>
              <p className="text-[11px] text-white/70">Citations-grounded answers</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => onOpenChange(false)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-white/10 text-white/80 hover:bg-white/20 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="border-b border-slate-100 bg-slate-50 px-4 py-2">
          <label className="mb-1 block text-[11px] font-medium uppercase tracking-[0.12em] text-slate-500">
            Optional Contract Scope
          </label>
          <input
            type="text"
            value={contractId}
            onChange={(event) => {
              setContractId(event.target.value);
              setScopeTouched(true);
            }}
            placeholder="Contract ID (optional)"
            className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700 outline-none ring-primary-500 transition focus:ring-1"
          />
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto bg-slate-50/40 px-4 py-4">
          {messages.length === 0 && (
            <div className="rounded-2xl border border-dashed border-slate-200 bg-white p-4 text-sm text-slate-600">
              <p className="mb-3 flex items-center gap-1 font-medium text-slate-800">
                <Sparkles className="h-4 w-4 text-primary-600" />
                Ask anything about your contracts
              </p>
              <div className="flex flex-wrap gap-2">
                {SUGGESTIONS.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => sendMessage(suggestion)}
                    className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-700 hover:border-primary-300 hover:bg-primary-50"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((message, index) => (
            <div
              key={`${message.role}-${index}`}
              className={cn("flex", message.role === "user" ? "justify-end" : "justify-start")}
            >
              <div
                className={cn(
                  "max-w-[88%] rounded-2xl px-3 py-2 text-sm",
                  message.role === "user"
                    ? "bg-primary-600 text-white"
                    : "border border-slate-200 bg-white text-slate-800"
                )}
              >
                <div className="prose prose-sm max-w-none prose-p:my-1 prose-li:my-0.5">
                  <ReactMarkdown>{message.content}</ReactMarkdown>
                </div>

                {message.citations && message.citations.length > 0 && (
                  <div className="mt-2 space-y-1.5 border-t border-slate-200 pt-2">
                    {message.citations.slice(0, 3).map((citation, citationIndex) => (
                      <div key={citationIndex} className="rounded-lg bg-slate-50 p-2 text-[11px] text-slate-600">
                        <span className="font-medium text-slate-800">{citation.document_title || "Document"}</span>
                        {citation.page_number ? ` - p.${citation.page_number}` : ""}
                        {typeof citation.confidence === "number"
                          ? ` (${Math.round(citation.confidence * 100)}%)`
                          : ""}
                      </div>
                    ))}
                  </div>
                )}

                {message.role === "assistant" && message.retrieval_confidence != null && (
                  <p className="mt-1 text-[11px] text-slate-400">
                    Confidence {Math.round(message.retrieval_confidence * 100)}%
                  </p>
                )}
              </div>
            </div>
          ))}

          {loading && (
            <div className="flex justify-start">
              <div className="rounded-2xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-500">
                Searching contracts...
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            void sendMessage(input);
          }}
          className="border-t border-slate-100 bg-white p-3"
        >
          <div className="flex items-center gap-2 rounded-2xl border border-slate-200 bg-slate-50 px-2 py-1.5">
            <input
              ref={inputRef}
              type="text"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Ask about terms, dates, obligations..."
              className="w-full bg-transparent px-1 text-sm text-slate-700 outline-none placeholder:text-slate-400"
              disabled={loading}
            />
            <button
              type="submit"
              disabled={loading || !input.trim()}
              className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-primary-600 text-white disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </form>
      </section>
    </>
  );
}
