# Twiggy Genie: Architecture

**Prompts guide, code decides.** Gemini handles language. Server code handles diet, allergen, budget, ownership and confirmation rules.

## System diagram

```mermaid
flowchart LR
  U([Diner]) --> UI[Next.js chat + Agent Inspector<br/>Vercel]
  UI -->|/api/chat| A[FastAPI agent loop<br/>Railway]
  A <--> G[Gemini]
  A -->|Streamable HTTP + JWT| M
  X([External MCP client]) -->|Bearer JWT| M
  subgraph S [Trust boundary]
    M[8 MCP tools] --> R[guardrails]
  end
  R --> D[(Neon Postgres)]
```

## Data model

```mermaid
erDiagram
  USERS ||--o{ CART_ITEMS : has
  USERS ||--o{ ORDERS : places
  USERS ||--o{ ORDER_CONFIRMATIONS : receives
  RESTAURANTS ||--o{ DISHES : serves
  DISHES ||--o{ CART_ITEMS : "added as"
  RESTAURANTS ||--o{ ORDERS : fulfils
  USERS {
    string id PK
    string email UK
    string diet
    json allergens
    int default_budget
  }
  ORDER_CONFIRMATIONS {
    string id PK
    string cart_hash
    bool used
    datetime expires_at
  }
  ORDERS {
    string id PK
    json items_snapshot
    int total_amount
    string status
  }
```

`SECURITY_AUDIT_LOGS` records blocked actions and redacted injections.

## Ordering safety

1. `add_to_cart` checks open restaurant, diet, allergens and budget before writing.
2. `preview_order` issues a single-use id, valid for 5 minutes, bound to the user and a hash of the cart.
3. `place_order` rejects a missing, forged, reused, expired or stale id.
4. In Genie's chat, the server also requires a plain "yes" in the message right after the preview.

## Trade-offs

| Choice | Why | Cost |
|---|---|---|
| Checks inside MCP tools | Every client gets the same rules | More database reads per call |
| Pattern-based injection filter | Simple and predictable | Misses some phrasings |
| Chat history and pending "yes" in memory | Simple | Lost on restart; one instance only |
| One restaurant per cart | One delivery, one total | Switching restaurant clears the cart |
| Replies sent whole, not streamed | Less to break | Feels slow |
| External MCP clients can preview then place | Follows the confirmation-id contract | The human "yes" depends on that client |

## Known gaps

- Orders above ₹2,000 are flagged at preview, with no second confirmation.
- ETA is not yet distance-based.
- The provided sample intents have no valid eval results yet.
