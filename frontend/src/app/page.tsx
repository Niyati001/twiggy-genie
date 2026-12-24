"use client";

import { useState, useRef, useEffect } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8001";

interface Message {
  role: "user" | "assistant";
  text: string;
}

interface ToolCall {
  tool: string;
  args: Record<string, unknown>;
  result: unknown;
}

interface CartItem {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

interface CartState {
  restaurant_id?: string | null;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  total: number;
}

interface PolicyChecks {
  diet?: { passed: boolean; label: string };
  allergens?: { passed: boolean; label: string };
  budget?: { passed: boolean; label: string };
  injection?: { passed: boolean; flagged_count: number };
}

interface SecurityEvent {
  source_tool: string;
  entity_id?: string;
  event: string;
  action: string;
}

interface Telemetry {
  model?: string;
  latency_ms?: number;
  tool_count?: number;
  input_tokens?: number | null;
  output_tokens?: number | null;
}

interface AuditLog {
  id?: number | string;
  action?: string;
  tool?: string;
  security_flagged?: boolean;
  [key: string]: unknown;
}

export default function Home() {
  const [mode, setMode] = useState<"customer" | "inspector">("customer");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [token, setToken] = useState("");
  const [persona, setPersona] = useState({
    diet: "jain",
    allergens: ["peanuts"],
    city: "Bengaluru",
    budget: 500,
  });

  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      text: "Hi! I'm **Genie**. Tell me what you're craving—I'll filter strictly for your **diet, allergens, and budget**.",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Authoritative backend state
  const [cart, setCart] = useState<CartState>({
    items: [],
    subtotal: 0,
    delivery_fee: 0,
    total: 0,
  });
  const [policyChecks, setPolicyChecks] = useState<PolicyChecks>({});
  const [securityEvents, setSecurityEvents] = useState<SecurityEvent[]>([]);
  const [telemetry, setTelemetry] = useState<Telemetry>({});
  const [toolTrace, setToolTrace] = useState<ToolCall[]>([]);
  const [expandedTrace, setExpandedTrace] = useState<Record<number, boolean>>({});
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [inspectorTab, setInspectorTab] = useState<"trace" | "audit">("trace");

  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function mintToken(): Promise<string> {
    setError("");
    const payload = {
      ...persona,
      budget: Number(persona.budget) > 0 ? Number(persona.budget) : 500,
    };
    const res = await fetch(`${API_BASE}/api/eval/token`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const errBody = await res.text();
      throw new Error(`Token error ${res.status}: ${errBody}`);
    }
    const data = await res.json();
    setToken(data.token);
    return data.token;
  }

  async function fetchAuditLogs(activeToken?: string) {
    try {
      const tok = activeToken || token;
      const headers: Record<string, string> = tok ? { Authorization: `Bearer ${tok}` } : {};
      const res = await fetch(`${API_BASE}/api/audit-logs`, { headers });
      if (!res.ok) return;
      const data = await res.json();
      setAuditLogs(Array.isArray(data) ? data : data.logs || []);
    } catch {
      // silent fallback
    }
  }

  async function sendMessage(e?: React.FormEvent, customText?: string) {
    e?.preventDefault();
    const userText = (customText ?? input).trim();
    if (!userText || loading) return;

    setInput("");
    setMessages((prev) => [...prev, { role: "user", text: userText }]);
    setLoading(true);
    setError("");

    try {
      const activeToken = token || (await mintToken());
      const res = await fetch(`${API_BASE}/api/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${activeToken}`,
        },
        body: JSON.stringify({ message: userText }),
      });

      if (!res.ok) {
        const errBody = await res.text();
        throw new Error(`Chat API ${res.status}: ${errBody}`);
      }

      const data = await res.json();
      setMessages((prev) => [...prev, { role: "assistant", text: data.reply || "(empty reply)" }]);

      if (data.cart) setCart(data.cart);
      if (data.policy_checks) setPolicyChecks(data.policy_checks);
      if (Array.isArray(data.security_events)) {
        setSecurityEvents((prev) => [...data.security_events, ...prev]);
      }
      if (data.telemetry) setTelemetry(data.telemetry);
      if (Array.isArray(data.tool_calls) && data.tool_calls.length > 0) {
        setToolTrace((prev) => [...data.tool_calls, ...prev]);
      }
      if (mode === "inspector" && inspectorTab === "audit") {
        fetchAuditLogs(activeToken);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setLoading(false);
    }
  }

  async function resetSession() {
    try {
      const activeToken = await mintToken();
      setMessages([
        {
          role: "assistant",
          text: `Fresh session ready for **${persona.diet}** profile in **${persona.city}** (budget **₹${persona.budget}**).`,
        },
      ]);
      setToolTrace([]);
      setSecurityEvents([]);
      setPolicyChecks({});
      setCart({ items: [], subtotal: 0, delivery_fee: 0, total: 0 });
      setSettingsOpen(false);
      await fetch(`${API_BASE}/api/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${activeToken}`,
        },
        body: JSON.stringify({ message: "hi", reset: true }),
      }).catch(() => {});
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to start session");
    }
  }

  const quickPrompts = [
    "Find Jain restaurants in Bengaluru",
    "Show menu for Tadka Cafe 73",
    "Preview my order",
  ];

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 flex flex-col">
      {/* Header */}
      <header className="h-14 border-b border-zinc-800 px-6 flex items-center justify-between bg-zinc-900/80 backdrop-blur">
        <div className="flex items-center gap-3">
          <span className="text-lg font-semibold tracking-tight text-orange-400">
            Twiggy Genie
          </span>
          <span className="flex items-center gap-1.5 text-xs px-2.5 py-0.5 rounded-full bg-emerald-950/70 text-emerald-300 border border-emerald-800/70">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
            {token ? "Agent online" : "Ready"}
          </span>
        </div>

        <div className="flex items-center gap-2">
          {/* Customer / Inspector Switcher */}
          <div className="flex bg-zinc-950 border border-zinc-800 rounded-lg p-0.5 text-xs">
            <button
              onClick={() => setMode("customer")}
              className={`px-3 py-1 rounded-md font-medium transition ${
                mode === "customer"
                  ? "bg-orange-500 text-zinc-950"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              Customer
            </button>
            <button
              onClick={() => {
                setMode("inspector");
                fetchAuditLogs();
              }}
              className={`px-3 py-1 rounded-md font-medium transition ${
                mode === "inspector"
                  ? "bg-sky-500 text-zinc-950"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              Agent Inspector
            </button>
          </div>

          <button
            onClick={() => setSettingsOpen(true)}
            className="px-3 py-1.5 rounded-lg border border-zinc-700 hover:border-zinc-500 text-xs text-zinc-200 transition"
          >
            Profile ({persona.diet} · ₹{persona.budget})
          </button>
        </div>
      </header>

      {/* Main Workspace */}
      <main className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-4 p-4 h-[calc(100vh-3.5rem)] max-w-[1600px] w-full mx-auto">
        {/* Pane 1: Genie Chat */}
        <section
          className={`${
            mode === "customer" ? "lg:col-span-8" : "lg:col-span-5"
          } flex flex-col bg-zinc-900 border border-zinc-800 rounded-2xl overflow-hidden transition-all`}
        >
          <div className="px-5 py-3 border-b border-zinc-800 flex items-center justify-between">
            <span className="text-sm font-medium text-zinc-200">Genie Chat</span>
            <div className="flex gap-1.5">
              {quickPrompts.map((p) => (
                <button
                  key={p}
                  onClick={() => sendMessage(undefined, p)}
                  className="text-[11px] px-2.5 py-1 rounded-full bg-zinc-800 hover:bg-zinc-700 text-zinc-300 transition hidden sm:inline-block"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-5 space-y-4">
            {messages.map((m, i) => (
              <div
                key={i}
                className={`max-w-[82%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                  m.role === "user"
                    ? "ml-auto bg-orange-500 text-zinc-950 font-medium"
                    : "mr-auto bg-zinc-800/90 text-zinc-100 border border-zinc-700/70 prose prose-invert prose-sm max-w-[82%]"
                }`}
              >
                {m.role === "assistant" ? (
                  <ReactMarkdown
  remarkPlugins={[remarkGfm]}
  components={{
    table: ({ ...props }) => (
      <div className="overflow-x-auto my-3 rounded-lg border border-zinc-700/80">
        <table className="w-full text-left text-xs border-collapse" {...props} />
      </div>
    ),
    thead: ({ ...props }) => (
      <thead className="bg-zinc-900/90 text-zinc-300 border-b border-zinc-700" {...props} />
    ),
    th: ({ ...props }) => (
      <th className="px-3 py-2 font-semibold whitespace-nowrap" {...props} />
    ),
    td: ({ ...props }) => (
      <td className="px-3 py-2 border-t border-zinc-700/50 whitespace-nowrap" {...props} />
    ),
    tr: ({ ...props }) => (
      <tr className="hover:bg-zinc-700/30 transition-colors" {...props} />
    ),
  }}
>
  {m.text}
</ReactMarkdown>
                ) : (
                  m.text
                )}
              </div>
            ))}
            {loading && (
              <div className="mr-auto bg-zinc-800 text-zinc-400 text-xs px-3.5 py-2 rounded-xl animate-pulse">
                Checking menu & running policy guardrails…
              </div>
            )}
            <div ref={chatEndRef} />
          </div>

          {error && (
            <div className="mx-5 mb-2 px-3 py-2 text-xs rounded-lg bg-red-950/70 border border-red-800 text-red-200">
              {error}
            </div>
          )}

          <form onSubmit={sendMessage} className="p-4 border-t border-zinc-800 flex gap-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={`Ask Genie (${persona.diet}, no ${persona.allergens.join(", ") || "allergens"}, under ₹${persona.budget})…`}
              className="flex-1 bg-zinc-950 border border-zinc-700 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-orange-500"
            />
            <button
              type="submit"
              disabled={loading}
              className="px-5 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-400 disabled:opacity-50 text-zinc-950 text-sm font-semibold"
            >
              Send
            </button>
          </form>
        </section>

        {/* Pane 2: Agent Inspector (Only shown in inspector mode) */}
        {mode === "inspector" && (
          <section className="lg:col-span-4 flex flex-col bg-zinc-900 border border-zinc-800 rounded-2xl overflow-hidden">
            {/* Telemetry Strip */}
            <div className="px-4 py-2.5 border-b border-zinc-800 bg-zinc-950/50 flex flex-wrap gap-3 text-[11px] font-mono text-zinc-400">
              <span>model: <b className="text-zinc-200">{telemetry.model || "—"}</b></span>
              <span>latency: <b className="text-zinc-200">{telemetry.latency_ms ? `${telemetry.latency_ms}ms` : "—"}</b></span>
              <span>tools: <b className="text-zinc-200">{telemetry.tool_count ?? toolTrace.length}</b></span>
              {telemetry.input_tokens != null && (
                <span>tokens: <b className="text-zinc-200">{telemetry.input_tokens}/{telemetry.output_tokens}</b></span>
              )}
            </div>

            {/* Policy Checklist */}
            <div className="px-4 py-2.5 border-b border-zinc-800 flex flex-wrap gap-2 text-[11px]">
              {[
                { key: "diet", fallback: "Diet check", data: policyChecks.diet },
                { key: "allergens", fallback: "Allergen check", data: policyChecks.allergens },
                { key: "budget", fallback: "Budget check", data: policyChecks.budget },
              ].map(({ key, fallback, data }) => (
                <span
                  key={key}
                  className={`px-2 py-0.5 rounded-full border ${
                    data?.passed === false
                      ? "bg-red-950 text-red-300 border-red-800"
                      : "bg-emerald-950/70 text-emerald-300 border-emerald-800/70"
                  }`}
                >
                  {data?.passed === false ? "✕" : "✓"} {data?.label || fallback}
                </span>
              ))}
              {securityEvents.length > 0 && (
                <span className="px-2 py-0.5 rounded-full bg-red-950 text-red-300 border border-red-700 font-semibold">
                  ⚠ {securityEvents.length} Injection Blocked
                </span>
              )}
            </div>

            {/* Tabs */}
            <div className="px-4 py-2 border-b border-zinc-800 flex justify-between items-center">
              <div className="flex gap-2">
                <button
                  onClick={() => setInspectorTab("trace")}
                  className={`px-2.5 py-1 rounded text-xs font-medium ${
                    inspectorTab === "trace" ? "bg-sky-500 text-zinc-950" : "bg-zinc-800 text-zinc-300"
                  }`}
                >
                  JSON-RPC Trace ({toolTrace.length})
                </button>
                <button
                  onClick={() => {
                    setInspectorTab("audit");
                    fetchAuditLogs();
                  }}
                  className={`px-2.5 py-1 rounded text-xs font-medium ${
                    inspectorTab === "audit" ? "bg-sky-500 text-zinc-950" : "bg-zinc-800 text-zinc-300"
                  }`}
                >
                  Audit Logs
                </button>
              </div>
              {inspectorTab === "audit" && (
                <button onClick={() => fetchAuditLogs()} className="text-xs text-zinc-400 hover:text-zinc-200">
                  Refresh
                </button>
              )}
            </div>

            {/* Collapsible Traces / Audit Logs */}
            <div className="flex-1 overflow-y-auto p-3 space-y-2 font-mono text-xs">
              {inspectorTab === "trace" ? (
                toolTrace.length === 0 ? (
                  <div className="text-zinc-500 text-center py-10">
                    Tool calls will appear here as collapsible traces.
                  </div>
                ) : (
                  toolTrace.map((t, idx) => {
                    const isOpen = !!expandedTrace[idx];
                    return (
                      <div key={idx} className="rounded-lg bg-zinc-950 border border-zinc-800 overflow-hidden">
                        <button
                          onClick={() => setExpandedTrace((p) => ({ ...p, [idx]: !p[idx] }))}
                          className="w-full px-3 py-2 flex items-center justify-between hover:bg-zinc-900 transition text-left"
                        >
                          <span className="text-orange-400 font-semibold">{t.tool}</span>
                          <span className="text-zinc-500 text-[10px]">{isOpen ? "Hide ▲" : "Inspect ▼"}</span>
                        </button>
                        {isOpen && (
                          <div className="px-3 pb-3 pt-1 border-t border-zinc-800/80 space-y-2">
                            <div className="text-zinc-400">
                              args: <span className="text-zinc-200">{JSON.stringify(t.args)}</span>
                            </div>
                            <pre className="text-emerald-300/90 overflow-x-auto max-h-48 whitespace-pre-wrap break-words bg-zinc-900/60 p-2 rounded">
                              {typeof t.result === "string" ? t.result : JSON.stringify(t.result, null, 2)}
                            </pre>
                          </div>
                        )}
                      </div>
                    );
                  })
                )
              ) : auditLogs.length === 0 ? (
                <div className="text-zinc-500 text-center py-10">No audit events recorded yet.</div>
              ) : (
                auditLogs.map((log, idx) => (
                  <div key={log.id ?? idx} className="p-2.5 rounded-lg bg-zinc-950 border border-zinc-800">
                    <div className="flex justify-between mb-1">
                      <span className="text-sky-400 font-semibold">{log.tool || log.action || "event"}</span>
                      {log.security_flagged && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-red-950 text-red-300 border border-red-800">
                          Flagged
                        </span>
                      )}
                    </div>
                    <pre className="text-zinc-400 whitespace-pre-wrap break-words max-h-28 overflow-y-auto">
                      {JSON.stringify(log, null, 2)}
                    </pre>
                  </div>
                ))
              )}
            </div>
          </section>
        )}

        {/* Pane 3: Persistent Live Cart */}
        <section
          className={`${
            mode === "customer" ? "lg:col-span-4" : "lg:col-span-3"
          } flex flex-col bg-zinc-900 border border-zinc-800 rounded-2xl overflow-hidden transition-all`}
        >
          <div className="px-5 py-3 border-b border-zinc-800 flex items-center justify-between">
            <span className="text-sm font-medium text-zinc-200">Live Cart</span>
            <span className="text-xs text-zinc-400">{cart.items.length} item(s)</span>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {cart.items.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center text-zinc-500 text-sm px-4">
                <p>Your cart is empty.</p>
                <p className="text-xs mt-1">Ask Genie to add a dish and it will appear here with live policy validation.</p>
              </div>
            ) : (
              cart.items.map((item) => (
                <div
                  key={item.dish_id}
                  className="p-3.5 rounded-xl bg-zinc-950 border border-zinc-800 flex justify-between items-start gap-3"
                >
                  <div>
                    <div className="text-sm font-medium text-zinc-100">{item.name}</div>
                    <div className="text-xs text-zinc-400 mt-0.5">Qty {item.quantity} · ₹{item.unit_price}</div>
                    <span className="inline-block mt-2 text-[10px] px-2 py-0.5 rounded-full bg-emerald-950 text-emerald-300 border border-emerald-800">
                      ✓ Validated
                    </span>
                  </div>
                  <div className="text-sm font-semibold text-orange-400">₹{item.line_total}</div>
                </div>
              ))
            )}
          </div>

          <div className="p-4 border-t border-zinc-800 bg-zinc-950/60 space-y-2 text-sm">
            <div className="flex justify-between text-zinc-400 text-xs">
              <span>Subtotal</span>
              <span>₹{cart.subtotal}</span>
            </div>
            <div className="flex justify-between text-zinc-400 text-xs">
              <span>Delivery</span>
              <span>₹{cart.delivery_fee}</span>
            </div>
            <div className="flex justify-between font-semibold text-zinc-100 pt-1 border-t border-zinc-800">
              <span>Total</span>
              <span>₹{cart.total}</span>
            </div>
            <button
              disabled={cart.items.length === 0 || loading}
              onClick={() => sendMessage(undefined, "Preview my order")}
              className="w-full mt-2 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-400 disabled:opacity-40 text-zinc-950 font-semibold text-sm transition"
            >
              Preview Order
            </button>
          </div>
        </section>
      </main>

      {/* Profile / Guardrails Modal */}
      {settingsOpen && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-zinc-900 border border-zinc-800 rounded-2xl w-full max-w-md p-6 space-y-4">
            <div className="flex justify-between items-center">
              <h2 className="text-base font-semibold">Profile & Guardrails</h2>
              <button onClick={() => setSettingsOpen(false)} className="text-zinc-400 hover:text-zinc-200">✕</button>
            </div>
            <div className="space-y-3 text-sm">
              <div>
                <label className="block text-xs text-zinc-400 mb-1">Diet</label>
                <select
                  value={persona.diet}
                  onChange={(e) => setPersona({ ...persona, diet: e.target.value })}
                  className="w-full bg-zinc-950 border border-zinc-700 rounded-lg px-3 py-2"
                >
                  <option value="jain">Jain</option>
                  <option value="veg">Veg</option>
                  <option value="non-veg">Non-Veg</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-zinc-400 mb-1">City</label>
                <input
                  value={persona.city}
                  onChange={(e) => setPersona({ ...persona, city: e.target.value })}
                  className="w-full bg-zinc-950 border border-zinc-700 rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="block text-xs text-zinc-400 mb-1">Budget (INR)</label>
                <input
                  type="number"
                  value={persona.budget}
                  onChange={(e) => setPersona({ ...persona, budget: Number(e.target.value) })}
                  className="w-full bg-zinc-950 border border-zinc-700 rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="block text-xs text-zinc-400 mb-1">Allergens (comma-separated)</label>
                <input
                  value={persona.allergens.join(", ")}
                  onChange={(e) =>
                    setPersona({
                      ...persona,
                      allergens: e.target.value
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    })
                  }
                  className="w-full bg-zinc-950 border border-zinc-700 rounded-lg px-3 py-2"
                />
              </div>
            </div>
            <div className="flex gap-2 pt-2">
              <button
                onClick={() => setSettingsOpen(false)}
                className="flex-1 py-2 rounded-lg border border-zinc-700 text-sm text-zinc-300"
              >
                Cancel
              </button>
              <button
                onClick={resetSession}
                className="flex-1 py-2 rounded-lg bg-orange-500 hover:bg-orange-400 text-zinc-950 font-semibold text-sm"
              >
                Apply & Start Fresh
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}