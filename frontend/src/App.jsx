import React, { useEffect, useState } from "react";
import { api } from "./api.js";

const STARTER_QUESTIONS = [
  "Which ESP32 ADC channels work safely while Wi-Fi is active?",
  "How often can the DHT22 sensor be polled safely?",
  "Why does ACS712 need a voltage divider with ESP32?",
  "Who won the 2024 Cricket World Cup? (tests refusal guardrail)",
];

function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const data =
        mode === "register"
          ? await api.register({ full_name: fullName, email, password })
          : await api.login({ email, password });
      onAuthenticated(data.access_token, data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <div className="brand-badge">RAG • Hybrid Search</div>
        <h1>SpecSense AI</h1>
        <p className="muted">
          Citation-grounded Q&amp;A assistant for IoT datasheets and technical manuals.
        </p>

        <div className="tabs">
          <button
            className={mode === "login" ? "tab active" : "tab"}
            onClick={() => setMode("login")}
            type="button"
          >
            Sign In
          </button>
          <button
            className={mode === "register" ? "tab active" : "tab"}
            onClick={() => setMode("register")}
            type="button"
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleSubmit} className="auth-form">
          {mode === "register" && (
            <label>
              Full Name
              <input
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Vasanthi Arava"
                required
              />
            </label>
          )}
          <label>
            Email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@example.com"
              required
            />
          </label>
          <label>
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Min 6 characters"
              required
            />
          </label>
          {error && <div className="alert error">{error}</div>}
          <button className="btn-primary" type="submit" disabled={busy}>
            {busy ? "Please wait..." : mode === "register" ? "Create Account" : "Sign In"}
          </button>
        </form>
      </div>
    </div>
  );
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem("specsense_token") || "");
  const [user, setUser] = useState(null);
  const [health, setHealth] = useState(null);
  const [docs, setDocs] = useState([]);
  const [selectedDocIds, setSelectedDocIds] = useState([]);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState("");
  const [uploading, setUploading] = useState(false);
  const [querying, setQuerying] = useState(false);
  const [notice, setNotice] = useState("");
  const [activeCitation, setActiveCitation] = useState(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => {});
  }, []);

  useEffect(() => {
    if (!token) return;
    Promise.all([api.me(token), api.listDocs(token), api.listHistory(token)])
      .then(([me, docList, history]) => {
        setUser(me);
        setDocs(docList);
        setMessages(history);
      })
      .catch(() => {
        localStorage.removeItem("specsense_token");
        setToken("");
        setUser(null);
      });
  }, [token]);

  function handleAuthenticated(nextToken, nextUser) {
    localStorage.setItem("specsense_token", nextToken);
    setToken(nextToken);
    setUser(nextUser);
  }

  function logout() {
    localStorage.removeItem("specsense_token");
    setToken("");
    setUser(null);
    setDocs([]);
    setMessages([]);
    setActiveCitation(null);
  }

  async function handleFileUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setNotice("");
    setUploading(true);
    try {
      const doc = await api.uploadDoc(token, file);
      setDocs((prev) => {
        const filtered = prev.filter((d) => d.id !== doc.id);
        return [doc, ...filtered];
      });
      setNotice(
        doc.deduplicated
          ? `Skipped re-indexing "${doc.filename}" (duplicate SHA-256 hash detected).`
          : `Indexed "${doc.filename}" (${doc.page_count} page(s), ${doc.chunk_count} chunk(s)).`
      );
    } catch (err) {
      setNotice(`Upload error: ${err.message}`);
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  }

  async function handleDeleteDoc(docId) {
    await api.deleteDoc(token, docId);
    setDocs((prev) => prev.filter((d) => d.id !== docId));
    setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
    setNotice("Document removed from index.");
  }

  function toggleDocFilter(docId) {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  }

  async function submitQuestion(text) {
    const trimmed = text.trim();
    if (!trimmed || querying) return;
    setQuerying(true);
    setQuestion("");
    setNotice("");
    try {
      const res = await api.query(token, trimmed, 4, selectedDocIds);
      setMessages((prev) => [...prev, res]);
    } catch (err) {
      setNotice(`Query error: ${err.message}`);
    } finally {
      setQuerying(false);
    }
  }

  if (!token || !user) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-header">
          <div>
            <h2>SpecSense AI</h2>
            <span className="pill">{health?.llm_provider || "local"}</span>
          </div>
          <button className="btn-ghost" onClick={logout} type="button">
            Sign out
          </button>
        </div>

        <label className="upload-btn">
          <input type="file" accept=".pdf,.md,.txt" onChange={handleFileUpload} hidden />
          {uploading ? "Indexing..." : "+ Upload Datasheet (.pdf / .md / .txt)"}
        </label>

        {notice && <div className="alert info">{notice}</div>}

        <div className="doc-list-header">
          <span>Your Knowledge Base ({docs.length})</span>
          {selectedDocIds.length > 0 && (
            <button className="link-btn" onClick={() => setSelectedDocIds([])} type="button">
              Clear filter
            </button>
          )}
        </div>

        <div className="doc-list">
          {docs.length === 0 ? (
            <p className="muted small">
              Upload files from <code>sample_docs/</code> or any PDF technical manual to begin.
            </p>
          ) : (
            docs.map((doc) => {
              const checked = selectedDocIds.includes(doc.id);
              return (
                <div key={doc.id} className={checked ? "doc-card selected" : "doc-card"}>
                  <label className="doc-check">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleDocFilter(doc.id)}
                    />
                    <div className="doc-meta">
                      <strong>{doc.filename}</strong>
                      <span className="small muted">
                        {doc.page_count} pg • {doc.chunk_count} chunks
                      </span>
                    </div>
                  </label>
                  <button
                    className="delete-btn"
                    title="Delete document"
                    onClick={() => handleDeleteDoc(doc.id)}
                    type="button"
                  >
                    ×
                  </button>
                </div>
              );
            })
          )}
        </div>

        <div className="sidebar-footer small muted">
          Signed in as <strong>{user.full_name}</strong>
          <br />
          Storage: <code>{health?.storage || "local"}</code>
        </div>
      </aside>

      <main className="chat-pane">
        <div className="messages">
          {messages.length === 0 ? (
            <div className="empty-state">
              <h3>Ask grounded questions over your datasheets</h3>
              <p className="muted">
                Every response uses hybrid search (BM25 + vector cosine with RRF) and cites exact
                page numbers — or refuses when evidence is missing.
              </p>
              <div className="starter-grid">
                {STARTER_QUESTIONS.map((q) => (
                  <button
                    key={q}
                    className="starter-btn"
                    type="button"
                    onClick={() => submitQuestion(q)}
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg, idx) => (
              <div key={idx} className="turn">
                <div className="bubble user">{msg.question}</div>
                <div className={msg.refused ? "bubble assistant refused" : "bubble assistant"}>
                  <div className="answer-meta">
                    <span className={msg.refused ? "badge warn" : "badge ok"}>
                      {msg.refused ? "Refused (guardrail)" : "Grounded"}
                    </span>
                    <span className="small muted">
                      {msg.provider} • {msg.latency_ms} ms
                    </span>
                  </div>
                  <p>{msg.answer}</p>
                  {msg.citations?.length > 0 && (
                    <div className="citations">
                      {msg.citations.map((cit, cIdx) => (
                        <button
                          key={cIdx}
                          className="citation-chip"
                          type="button"
                          onClick={() => setActiveCitation(cit)}
                        >
                          {cit.filename} • p.{cit.page_num}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
        </div>

        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            submitQuestion(question);
          }}
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about pinouts, operating voltage, sampling rate..."
            disabled={querying}
          />
          <button className="btn-primary" type="submit" disabled={querying || !question.trim()}>
            {querying ? "Searching..." : "Ask"}
          </button>
        </form>
      </main>

      {activeCitation && (
        <aside className="drawer">
          <div className="drawer-header">
            <h3>Source Verification</h3>
            <button className="delete-btn" onClick={() => setActiveCitation(null)} type="button">
              ×
            </button>
          </div>
          <p className="small">
            <strong>{activeCitation.filename}</strong> — Page {activeCitation.page_num} (Chunk #
            {activeCitation.chunk_index})
          </p>
          <div className="score-grid">
            <div>
              <span className="small muted">BM25</span>
              <strong>{activeCitation.bm25_score}</strong>
            </div>
            <div>
              <span className="small muted">Vector</span>
              <strong>{activeCitation.vector_score}</strong>
            </div>
            <div>
              <span className="small muted">RRF</span>
              <strong>{activeCitation.rrf_score}</strong>
            </div>
          </div>
          <blockquote className="snippet-box">{activeCitation.snippet}</blockquote>
        </aside>
      )}
    </div>
  );
}
