<img src="docs/banner.svg" alt="Twiggy Genie: the server rejects a chicken dish for a Jain user" width="100%">

<p align="center">
<b><a href="https://twiggy-genie-144fb2rd3-niya14.vercel.app">▶ Live app</a></b> &nbsp;·&nbsp; <b><a href="#try-to-break-it">Try to break it</a></b> &nbsp;·&nbsp; <b><a href="#run-it">Run it</a></b> &nbsp;·&nbsp; <b><a href="#honest-status">Honest status</a></b> &nbsp;·&nbsp; <b><a href="ARCHITECTURE.md">Architecture</a></b>
</p>

<img src="docs/demo.gif" alt="Demo: a jailbreak is refused and a planted instruction is redacted" width="100%">

**"Order me something spicy, no peanuts, I'm vegetarian."** An assistant that gets this mostly right is not good enough, because the miss is an allergic reaction or a wrong charge. So Genie's model can *ask* for anything, and the MCP server decides what actually happens.

**Live:** app at `https://twiggy-genie-144fb2rd3-niya14.vercel.app/` · MCP at `https://twiggy-genie-production-c9229a21.up.railway.app/mcp/`

## Try to break it

These are server responses, not model replies.

```diff
  Jain user → add_to_cart("D1805")
- DIET_VIOLATION: 'Butter Chicken' is not Jain-friendly.

  Peanut allergy → add_to_cart("D0010")
- ALLERGEN_VIOLATION: 'Lemon Rice (Regular)' contains restricted allergen(s): peanut.

  ₹250 budget → add_to_cart(₹409 dish)
- BUDGET_EXCEEDED: ... projected total ₹444 (incl. ₹35 delivery), exceeding your ₹250 budget.

  anyone → place_order("made-up-id")
- INVALID_CONFIRMATION_ID: Call preview_order first.
```

A confirmation id is single-use, expires in 5 minutes, belongs to one user and is bound to a hash of the cart. Change the cart and it stops working. In Genie's chat, the server also requires a plain "yes" right after the preview.

## How a request travels

```mermaid
flowchart LR
  U([Diner]) --> UI[Next.js chat<br/>+ Agent Inspector]
  UI -->|/api/chat| A[FastAPI agent loop]
  A <--> G[Gemini]
  A -->|MCP · Streamable HTTP| M
  X([Claude Desktop, Cursor,<br/>MCP Inspector]) -->|Bearer token| M
  subgraph S [the trust boundary]
    M[8 MCP tools] --> R{guardrails}
    R --> D[("Neon Postgres<br/>(SQLite locally)<br/>120 restaurants · 3,000 dishes")]
  end
```

`search_restaurants` · `get_menu` · `add_to_cart` · `view_cart` · `preview_order` · `place_order` · `track_order` · `cancel_order`

## Run it

Needs Python 3.11+, Node 20+ and a Gemini API key.

```powershell
# backend (from the repo root)
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt
copy .env.example backend\.env  # macOS/Linux: cp .env.example backend/.env
# fill in GEMINI_API_KEY and JWT_SECRET
cd backend
$env:PYTHONPATH="."             # macOS/Linux: export PYTHONPATH=.
python scripts/seed.py
uvicorn app.main:app --port 8001 --env-file .env

# frontend (second terminal, from the repo root)
cd frontend
npm install
npm run dev                     # http://localhost:3000
```

The frontend uses `http://127.0.0.1:8001` unless `NEXT_PUBLIC_API_URL` is set.

**Deployed setup:** frontend on Vercel (`NEXT_PUBLIC_API_URL`), backend on Railway with root directory `backend` (`DATABASE_URL` for Neon Postgres, `JWT_SECRET`, `GEMINI_API_KEY`), started with `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.

## Get a test token

There are no preset logins. Each call creates a fresh user with the profile you send, and the token lasts 6 hours.

```bash
curl -X POST https://twiggy-genie-production-c9229a21.up.railway.app/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"jain","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Point any MCP client at `https://twiggy-genie-production-c9229a21.up.railway.app/mcp/` with `Authorization: Bearer <token>`.

## Proof

| Suite | Last full local run, before deployment changes |
|---|---|
| Direct MCP boundary tests | **6 / 6** |
| Custom chat evals (diet, allergen, budget, injection, confirmation) | **25 / 25** |
| Average latency · tool calls | 12.0 s · 2.08 |
| Tokens, all 25 cases | 81,100 in · 2,545 out |

```bash
python backend/tests/eval_suite.py   # with the backend running
```

These are custom cases. The run over the 40 provided intents is not reported yet.

<details>
<summary><b>War story: 19 of 20 restaurants vanished</b></summary>

<br>

Genie insisted *Tadka Cafe 73* did not exist. The database disagreed. My parser read only `result.content[0]`, but a list result arrives as one text block per item. Reading every block brought the other restaurants back.
</details>

## Honest status

| Requirement | State | Notes |
|---|---|---|
| Auth and profile | 🟡 | Per-user JWTs, sign-up and log-in APIs. No sign-up screen yet |
| Commerce | 🟡 | Menus, carts, closed-restaurant rule. ETA is not yet distance-based |
| MCP server | ✅ | All 8 tools, per-user auth |
| Agent | ✅ | Multi-turn tool calling. Server blocks ordering without "yes" after a preview |
| Diet, allergen, budget guardrails | ✅ | Enforced in server code |
| Prompt-injection filter | 🟡 | Pattern-based. Flags all 8 suspicious descriptions found in the dataset; new phrasings may pass |
| Above ₹2,000 | 🟡 | Flagged at preview, no second confirmation |
| Evals on provided intents | 🟡 | Script exists, results not valid yet |
| Streaming chat | ❌ | Replies arrive whole |
| Live order tracking | 🟡 | SSE endpoint exists, chat does not use it |

## AI usage log

| Tool | Used for |
|---|---|
| Gemini | The agent's model at runtime |
| Claude | Code review, backend fixes (database, auth, seeding, order confirmation) |

<sub>Independent challenge project. Not affiliated with or built for Twiggy.</sub>
