"use client";

import { useState, useRef, useEffect } from "react";
import AppShell from "@/components/layout/AppShell";
import { chatWithContracts } from "@/lib/api";
import toast from "react-hot-toast";
import ReactMarkdown from "react-markdown";
import Link from "next/link";

interface Message {
  role: "user" | "assistant";
  content: string;
  citations?: any[];
  retrieval_confidence?: number;
}

export default function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [contractId, setContractId] = useState("");
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || loading) return;

    const userMessage: Message = { role: "user", content: input };
    setMessages((prev) => [...prev, userMessage]);
    setInput("");
    setLoading(true);

    try {
      const history = messages.map((m) => ({
        role: m.role,
        content: m.content,
      }));

      const res = await chatWithContracts(
        input,
        contractId || undefined,
        history
      );

      const assistantMessage: Message = {
        role: "assistant",
        content: res.answer,
        citations: res.citations,
        retrieval_confidence: res.retrieval_confidence,
      };
      setMessages((prev) => [...prev, assistantMessage]);
    } catch (err: any) {
      toast.error(err.message);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: "Sorry, I encountered an error. Please try again.",
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <AppShell>
      <div className="flex flex-col h-[calc(100vh-8rem)]">
        <div className="flex items-center justify-between mb-4">
          <h1 className="text-2xl font-bold text-gray-900">Contract Chat</h1>
          <div className="flex items-center gap-2">
            <label className="text-sm text-gray-500">Scope to contract:</label>
            <input
              type="text"
              value={contractId}
              onChange={(e) => setContractId(e.target.value)}
              placeholder="Contract ID (optional)"
              className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm w-64"
            />
          </div>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto bg-white rounded-xl shadow-sm p-6 space-y-6">
          {messages.length === 0 && (
            <div className="text-center text-gray-400 py-12">
              <p className="text-lg">Ask questions about your contracts</p>
              <p className="text-sm mt-2">
                Try: &ldquo;What are the payment terms in this contract?&rdquo; or &ldquo;When does this customer agreement expire?&rdquo;
              </p>
            </div>
          )}

          {messages.map((msg, i) => (
            <div
              key={i}
              className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
            >
              <div
                className={`max-w-[80%] rounded-2xl px-4 py-3 ${
                  msg.role === "user"
                    ? "bg-primary-600 text-white"
                    : "bg-gray-100 text-gray-900"
                }`}
              >
                <div className="prose prose-sm max-w-none">
                  <ReactMarkdown>{msg.content}</ReactMarkdown>
                </div>

                {/* Citations */}
                {msg.citations && msg.citations.length > 0 && (
                  <div className="mt-3 pt-3 border-t border-gray-200">
                    <p className="text-xs font-medium text-gray-500 mb-2">Sources:</p>
                    <div className="space-y-1.5">
                      {msg.citations.map((c: any, j: number) => (
                        <div key={j} className="text-xs bg-white rounded-lg p-2 border">
                          <div className="flex items-center gap-2">
                            <span className="font-medium text-primary-600">
                              {c.document_title}
                            </span>
                            {c.page_number && (
                              <span className="text-gray-400">p.{c.page_number}</span>
                            )}
                            <span className="text-gray-300">
                              ({(c.confidence * 100).toFixed(0)}%)
                            </span>
                          </div>
                          <p className="text-gray-500 mt-1 italic">&ldquo;{c.snippet}&rdquo;</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {msg.retrieval_confidence != null && msg.role === "assistant" && (
                  <div className="mt-2 text-xs text-gray-400">
                    Retrieval confidence: {(msg.retrieval_confidence * 100).toFixed(0)}%
                  </div>
                )}
              </div>
            </div>
          ))}

          {loading && (
            <div className="flex justify-start">
              <div className="bg-gray-100 rounded-2xl px-4 py-3">
                <div className="flex items-center gap-2">
                  <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-primary-600" />
                  <span className="text-sm text-gray-500">Searching contracts...</span>
                </div>
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Input */}
        <form onSubmit={handleSend} className="mt-4 flex gap-3">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about your contracts..."
            className="flex-1 rounded-xl border border-gray-300 px-4 py-3 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
            disabled={loading}
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="px-6 py-3 bg-primary-600 text-white rounded-xl hover:bg-primary-700 disabled:opacity-50 font-medium"
          >
            Send
          </button>
        </form>
      </div>
    </AppShell>
  );
}
