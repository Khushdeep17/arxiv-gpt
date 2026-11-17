import React, { useState, useEffect, useRef } from "react";
import {
  MessageSquare,
  Send,
  Bot,
  User,
  Sparkles,
  BookOpen,
  Loader2,
  AlertCircle,
  HelpCircle,
} from "lucide-react";
import { sendChatMessage, fetchChatHistory, formatApiError } from "../services/api";

const SUGGESTED_QUESTIONS = [
  "Compare the methodologies across these papers.",
  "What are the primary limitations or open challenges discussed?",
  "Which approach achieved the strongest empirical benchmark results?",
  "Suggest practical enterprise or real-world use cases.",
];

const QUICK_FOLLOW_UPS = [
  "Methodological differences?",
  "Key benchmark results?",
  "Practical limitations?",
  "Which paper is most scalable?",
];

export default function ResearchChat({ searchId, paperCount = 0 }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [initialLoading, setInitialLoading] = useState(false);
  const [error, setError] = useState("");

  const chatContainerRef = useRef(null);
  const inputRef = useRef(null);
  const isUserInteractedRef = useRef(false);

  // Auto-scroll ONLY inside the chat messages box, and only after user interaction
  const scrollToBottom = () => {
    if (chatContainerRef.current && isUserInteractedRef.current) {
      try {
        if (typeof chatContainerRef.current.scrollTo === "function") {
          chatContainerRef.current.scrollTo({
            top: chatContainerRef.current.scrollHeight,
            behavior: "smooth",
          });
        } else {
          chatContainerRef.current.scrollTop = chatContainerRef.current.scrollHeight;
        }
      } catch {
        chatContainerRef.current.scrollTop = chatContainerRef.current.scrollHeight;
      }
    }
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, loading]);

  // Load chat history whenever searchId changes
  useEffect(() => {
    if (!searchId) {
      setMessages([]);
      return;
    }

    let isMounted = true;
    setInitialLoading(true);
    setError("");

    fetchChatHistory(searchId)
      .then((res) => {
        if (isMounted) {
          setMessages((prev) => {
            const fetched = res.data || [];
            if (!prev.length) return fetched;
            const fetchedIds = new Set(fetched.map((m) => m.id));
            const localOnly = prev.filter((m) => !fetchedIds.has(m.id));
            return [...fetched, ...localOnly];
          });
        }
      })
      .catch((err) => {
        if (isMounted) {
          console.warn("Failed to load chat history", err);
        }
      })
      .finally(() => {
        if (isMounted) {
          setInitialLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [searchId]);

  const handleSendMessage = async (textToSend) => {
    const text = (typeof textToSend === "string" ? textToSend : input).trim();
    if (!text || loading || !searchId) return;

    isUserInteractedRef.current = true;
    setError("");
    setInput("");
    setLoading(true);

    // Optimistically append user message
    const tempUserMsg = {
      id: `temp-${Date.now()}`,
      role: "user",
      content: text,
      timestamp: new Date().toISOString(),
      citations: [],
    };
    setMessages((prev) => [...prev, tempUserMsg]);

    try {
      const res = await sendChatMessage(searchId, text);
      const assistantMsg = res.data;
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      setError(formatApiError(err, "Failed to get an answer from the research assistant."));
    } finally {
      setLoading(false);
      inputRef.current?.focus();
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  if (!searchId) {
    return null;
  }

  return (
    <div
      data-testid="research-chat"
      className="bg-dark-card rounded-2xl border border-dark-border shadow-xl overflow-hidden flex flex-col"
    >
      {/* Chat Header */}
      <div className="px-5 py-4 border-b border-dark-border-subtle bg-dark-card/90 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-xl bg-indigo-600/15 border border-indigo-500/30 flex items-center justify-center text-indigo-400">
            <MessageSquare className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-bold text-dark-primary tracking-tight">
                Conversational Research Memory
              </h3>
              <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-dark-subtle border border-dark-border text-dark-muted">
                Grounded Q&A
              </span>
            </div>
            <p className="text-xs text-dark-muted mt-0.5">
              Ask follow-up questions across {paperCount} retrieved {paperCount === 1 ? "paper" : "papers"}.
            </p>
          </div>
        </div>

        <div className="hidden sm:flex items-center gap-1.5 text-xs text-dark-muted">
          <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
          <span>Multi-turn contextual reasoning</span>
        </div>
      </div>

      {/* Suggested Quick Questions (shown initially when thread has no messages) */}
      {messages.length === 0 && !initialLoading && (
        <div className="p-4 sm:p-5 border-b border-dark-border-subtle bg-dark-subtle/30">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-dark-secondary mb-3">
            <HelpCircle className="w-3.5 h-3.5 text-indigo-400" />
            <span>Suggested Deep-Dive Questions</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {SUGGESTED_QUESTIONS.map((q, idx) => (
              <button
                key={idx}
                type="button"
                disabled={loading}
                onClick={() => handleSendMessage(q)}
                className="text-left p-2.5 rounded-xl border border-dark-border bg-dark-card hover:bg-dark-card-hover hover:border-indigo-500/40 transition-colors text-xs text-dark-secondary hover:text-dark-primary flex items-center justify-between gap-2 group cursor-pointer disabled:opacity-50"
              >
                <span className="line-clamp-2">{q}</span>
                <Sparkles className="w-3.5 h-3.5 text-dark-muted group-hover:text-indigo-400 shrink-0 transition-colors" />
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Error Message */}
      {error && (
        <div className="m-4 p-3 rounded-xl bg-rose-950/40 border border-rose-900/50 text-rose-300 text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Messages Feed (Contained scroll, never forces ancestor window scroll) */}
      <div
        ref={chatContainerRef}
        role="log"
        aria-label="Research chat messages"
        className="flex-1 max-h-96 min-h-[14rem] overflow-y-auto p-4 sm:p-5 space-y-4"
      >
        {initialLoading ? (
          <div className="h-40 flex items-center justify-center text-dark-muted text-xs gap-2">
            <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
            <span>Loading research working memory...</span>
          </div>
        ) : messages.length === 0 ? (
          <div className="h-36 flex flex-col items-center justify-center text-center text-dark-muted text-xs px-4">
            <Bot className="w-8 h-8 text-dark-muted/60 mb-2" />
            <p className="font-medium text-dark-secondary">No questions yet in this research thread.</p>
            <p className="text-dark-muted mt-0.5">
              Ask anything about methodology, comparisons, or specific findings.
            </p>
          </div>
        ) : (
          messages.map((msg, idx) => {
            const isUser = msg.role === "user";
            return (
              <div
                key={msg.id || idx}
                className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}
              >
                {!isUser && (
                  <div className="w-7 h-7 rounded-lg bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center text-indigo-400 shrink-0 mt-0.5">
                    <Bot className="w-3.5 h-3.5" />
                  </div>
                )}

                <div
                  className={`max-w-[85%] rounded-2xl p-4 text-xs sm:text-sm leading-relaxed shadow-xs ${
                    isUser
                      ? "bg-indigo-600 text-white rounded-tr-xs"
                      : "bg-dark-subtle/80 border border-dark-border text-dark-primary rounded-tl-xs"
                  }`}
                >
                  <p className="whitespace-pre-wrap">{msg.content}</p>

                  {/* Grounded Citations for Assistant Message */}
                  {!isUser && Array.isArray(msg.citations) && msg.citations.length > 0 && (
                    <div className="mt-3 pt-2.5 border-t border-dark-border-subtle">
                      <div className="flex items-center gap-1.5 text-[11px] font-semibold text-indigo-300 mb-1.5">
                        <BookOpen className="w-3 h-3 text-indigo-400" />
                        <span>Referenced Papers:</span>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {msg.citations.map((cite, cIdx) => (
                          <span
                            key={cIdx}
                            title={cite}
                            className="inline-flex items-center px-2 py-0.5 rounded-md bg-dark-canvas/80 border border-dark-border text-[10px] text-dark-secondary truncate max-w-[260px]"
                          >
                            {cite}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {isUser && (
                  <div className="w-7 h-7 rounded-lg bg-dark-subtle border border-dark-border flex items-center justify-center text-dark-secondary shrink-0 mt-0.5">
                    <User className="w-3.5 h-3.5" />
                  </div>
                )}
              </div>
            );
          })
        )}

        {/* Loading Bubble */}
        {loading && (
          <div className="flex gap-3 justify-start items-center">
            <div className="w-7 h-7 rounded-lg bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center text-indigo-400 shrink-0">
              <Bot className="w-3.5 h-3.5" />
            </div>
            <div className="p-3.5 rounded-2xl bg-dark-subtle/80 border border-dark-border text-xs text-dark-secondary flex items-center gap-2">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-400" />
              <span>Analyzing papers & synthesizing grounded response...</span>
            </div>
          </div>
        )}
      </div>

      {/* Persistent Follow-Up Prompt Chips (Always available even after asking questions!) */}
      <div className="px-3 sm:px-4 pt-2.5 pb-1 border-t border-dark-border-subtle bg-dark-sidebar/40 flex items-center gap-1.5 overflow-x-auto">
        <span className="text-[10px] uppercase font-bold text-dark-muted shrink-0 mr-1 tracking-wider">
          Follow-up:
        </span>
        {QUICK_FOLLOW_UPS.map((q, idx) => (
          <button
            key={idx}
            type="button"
            disabled={loading}
            onClick={() => handleSendMessage(q)}
            className="px-2.5 py-1 rounded-lg bg-dark-card hover:bg-dark-card-hover border border-dark-border hover:border-indigo-500/40 text-[11px] text-dark-secondary hover:text-indigo-300 whitespace-nowrap transition-colors shrink-0 disabled:opacity-50 cursor-pointer"
          >
            {q}
          </button>
        ))}
      </div>

      {/* Input Box Footer */}
      <div className="p-3 sm:p-4 bg-dark-sidebar/60 border-t border-dark-border-subtle/50">
        <div className="flex items-center gap-2">
          <input
            ref={inputRef}
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={loading}
            placeholder="Ask a question about these papers (e.g., 'How do their loss functions compare?')..."
            className="flex-1 bg-dark-subtle/70 border border-dark-border rounded-xl px-4 py-2.5 text-xs sm:text-sm text-dark-primary placeholder-dark-muted focus:outline-none focus:border-indigo-500 transition-colors disabled:opacity-50"
            aria-label="Ask a research follow-up question"
          />
          <button
            type="button"
            onClick={() => handleSendMessage()}
            disabled={!input.trim() || loading}
            aria-label="Send message"
            className="px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:bg-dark-subtle disabled:text-dark-muted disabled:cursor-not-allowed text-white font-semibold text-xs flex items-center gap-1.5 shadow-sm shadow-indigo-950 transition-colors cursor-pointer"
          >
            {loading ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <>
                <Send className="w-4 h-4" />
                <span className="hidden sm:inline">Ask</span>
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
