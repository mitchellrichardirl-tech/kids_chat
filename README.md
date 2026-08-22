# Kids Chat
A lightweight web app that lets kids chat with a local LLM through the browser. Designed to run on a home network — the app serves a simple chat interface, manages conversation state, injects a kid-friendly system prompt, and proxies requests to an existing [llm-gateway](https://github.com/your-user/llm-gateway) instance running Ollama.
```
[Kids' devices on wifi]
        ↓ http://192.168.x.x:3000
[kids-chat container]
  ├── static chat page
  ├── conversation history (in-memory)
  ├── system prompt injection
  ├── basic content filtering
  └── proxies to llm-gateway (API key stays server-side)
        ↓ http://llm-gateway-api:8000
[llm-gateway] → [ollama + phi3:mini]
```
Everything runs locally. No data leaves your network.

## Prerequisites
- Docker and Docker Compose
- A running llm-gateway instance with Ollama and `phi3:mini` pulled
- An API key for the gateway

## Quick start
1. **Clone and enter the repo:**
   ```bash
   git clone <repo-url> kids-chat
   cd kids-chat
   ```
2. **Create a `.env` file** with your gateway API key:
   ```
   LLM_API_KEY=your-api-key-here
   ```
3. **Build and start:**
   ```bash
   docker compose up -d --build
   ```
4. **Open in a browser:**
   ```
   http://localhost:3000
   ```
That's it. The container joins the `llm-gateway_default` Docker network automatically, so it can reach the gateway by container name without exposing any extra ports.

## Configuration
All configuration is via environment variables, set in `docker-compose.yml` or your `.env` file.
| Variable | Default | Purpose |
|---|---|---|
| `LLM_API_KEY` | *(required)* | API key for the gateway |
| `LLM_GATEWAY_URL` | `http://llm-gateway-api:8000` | Gateway base URL |
| `LLM_MODEL` | `phi3:mini` | Model to request from Ollama |
| `MAX_HISTORY_TURNS` | `20` | Max conversation turns kept in memory (oldest trimmed beyond this) |
| `DOCKER_NETWORK` | `llm-network` | External Docker network where the gateway is running |

## LAN access
The Docker port mapping (`3000:3000`) binds to all interfaces by default, so the app is already listening on your LAN IP. You just need to find that IP and let it through the firewall.
### 1. Find your LAN IP
```powershell
ipconfig
```
Look for the **IPv4 Address** under your Wi-Fi adapter, e.g. `192.168.1.42`.
### 2. Open the port in Windows Firewall (you may need to do this as an administrator)
```powershell
New-NetFirewallRule `
  -DisplayName "Kids Chat App" `
  -Direction Inbound `
  -Protocol TCP `
  -LocalPort 3000 `
  -Profile Private `
  -Action Allow
```
`-Profile Private` scopes the rule to your home (private) network only — it won't apply if your laptop connects to a public wifi network.
### 3. Test from another device
From a phone or tablet on the same wifi, open:
```
http://192.168.1.42:3000
```
(substitute your actual IP from step 1).
### Troubleshooting
If the page doesn't load from another device, check in order:
| Check | Command | What you're looking for |
|---|---|---|
| Can the device reach your machine at all? | Ping `192.168.1.42` from the device | Replies, not timeouts |
| Is the firewall rule active? | `Get-NetFirewallRule -DisplayName "Kids Chat App"` | `Enabled: True` |
| Is Docker listening on all interfaces? | `netstat -an \| findstr 3000` | `0.0.0.0:3000` (not `127.0.0.1:3000`) |
| Is the container running? | `docker compose ps` | `kids-chat` showing `Up` |
| Is the network correct? | `docker network inspect financial-management-network` | Both `kids-chat` and `llm-gateway-api` listed |

## Project structure
```
kids-chat/
├── backend/
│   ├── __init__.py
│   ├── main.py            # FastAPI app — API routes + static file serving
│   ├── config.py          # Environment variables and system prompt
│   └── conversation.py    # In-memory conversation history
├── frontend/
│   ├── index.html         # Chat page
│   ├── style.css          # Kid-friendly styling
│   └── chat.js            # fetch-based chat client, no framework
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
└── README.md
```

## API
| Endpoint | Method | Description |
|---|---|---|
| `/` | GET | Serves the chat frontend |
| `/api/chat` | POST | Send `{ "message": "..." }`, receive `{ "reply": "..." }` |
| `/api/reset` | POST | Clear conversation history |
| `/api/health` | GET | Liveness check |

## How it works
**Conversation handling:** The backend maintains a single global conversation as a list of `{role, content}` message pairs. On each `/api/chat` call it appends the user message, constructs a full prompt from the system prompt plus all prior turns (formatted as ChatML for phi3:mini), sends it to the gateway's `/generate` endpoint, then appends the reply. The `raw: true` flag tells Ollama to use the prompt as-is without applying its own template on top.
**Content filtering:** A lightweight keyword blocklist runs on both input and output as a backstop. The system prompt does most of the safety work — it instructs the model to use kid-appropriate language, be honest about being an AI, and redirect inappropriate topics. The keyword filter catches obvious edge cases. It's deliberately kept small; expand it based on what your kids actually try rather than trying to enumerate everything upfront.
**Session model:** There's one shared conversation for simplicity. If multiple kids use it at the same time and the context gets muddled, session support can be added later (cookie-based, keyed by session ID).

## Content safety
This is designed for **supervised use on a home network**, not as a public-facing service. The safety approach is layered:
1. **System prompt** — instructs the model on appropriate behaviour
2. **Keyword filter** — backstop for obvious bad inputs/outputs
3. **Server-side API key** — the gateway key never reaches the browser
4. **Network isolation** — only exposed on your private LAN, no internet access needed
No automated filter is perfect. Review the system prompt in `backend/config.py` and the blocklist in `backend/main.py`, and adjust based on your kids' ages and what comes up in practice.

## Development
**Local setup without Docker:**
```bash
uv sync
export LLM_API_KEY=your-key
export LLM_GATEWAY_URL=http://localhost:8000  # if gateway is on the host
uv run uvicorn backend.main:app --host 0.0.0.0 --port 3000 --reload
```
**Changing models:** If you swap to a different model (e.g. `llama3.2:3b`, `qwen2.5:3b`), update `LLM_MODEL` in your config and adjust the `build_prompt` method in `backend/conversation.py` to match that model's chat template — or remove `raw: true` from the gateway request and let Ollama handle templating automatically (simpler, but you lose the explicit system prompt block).

## Future ideas
These are deferred until actual usage shows they're needed:
- **Session support** — per-kid conversations via session cookies
- **Streaming responses** — SSE/EventSource for token-by-token display (requires gateway changes)
- **Conversation persistence** — save/load history to disk as JSON
- **Kid profiles** — different avatars, colours, or prompt starters per child
- **Model experimentation** — phi3:mini was chosen for other tasks; a different model may be a better conversationalist