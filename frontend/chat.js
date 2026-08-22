const messages  = document.getElementById("messages");
const form      = document.getElementById("chat-form");
const input     = document.getElementById("message-input");
const sendBtn   = document.getElementById("send-btn");
const resetBtn  = document.getElementById("reset-btn");

// ── helpers ──────────────────────────────────────────────

function addMessage(text, role) {
  const div = document.createElement("div");
  div.className = `message ${role}`;
  div.textContent = text;
  messages.appendChild(div);
  messages.scrollTop = messages.scrollHeight;
}

function showTyping() {
  const div = document.createElement("div");
  div.className = "typing-indicator";
  div.id = "typing";
  div.innerHTML = "<span></span><span></span><span></span>";
  messages.appendChild(div);
  messages.scrollTop = messages.scrollHeight;
}

function hideTyping() {
  const el = document.getElementById("typing");
  if (el) el.remove();
}

function setEnabled(enabled) {
  sendBtn.disabled = !enabled;
  input.disabled   = !enabled;
}

// ── send / reset ─────────────────────────────────────────

async function send(text) {
  addMessage(text, "user");
  input.value = "";
  setEnabled(false);
  showTyping();

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text }),
    });

    hideTyping();

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      addMessage(err.detail || "Something went wrong — try again!", "error");
      return;
    }

    const data = await res.json();
    addMessage(data.reply, "assistant");
  } catch {
    hideTyping();
    addMessage("Can't reach the server — is it running?", "error");
  } finally {
    setEnabled(true);
    input.focus();
  }
}

async function resetConversation() {
  try {
    await fetch("/api/reset", { method: "POST" });
  } catch {
    /* best-effort */
  }
  messages.innerHTML = "";
  greet();
}

// ── events ───────────────────────────────────────────────

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (text) send(text);
});

resetBtn.addEventListener("click", resetConversation);

// ── boot ─────────────────────────────────────────────────

function greet() {
  addMessage(
    "Hi! I\u2019m your AI chat buddy \uD83E\uDD16\nWhat would you like to talk about?",
    "assistant"
  );
}

greet();