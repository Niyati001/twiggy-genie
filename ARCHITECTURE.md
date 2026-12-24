# Twiggy Genie — Architecture

**Core principle:** *Prompts guide. Code decides.*  
The LLM (Gemini) handles natural-language understanding and multi-turn conversation, while the **MCP tool server** enforces every safety, diet, allergen, budget, tenant, and confirmation rule deterministically in Python.

## System Diagram

```mermaid
flowchart LR
  U([Diner]) --> UI[Next.js Chat UI<br/>+ Agent Inspector]
  UI -->|/api/chat & /api/auth| A[FastAPI Server]
  A <--> G[Gemini API<br/>with 429/503 Retry]
  A -->|Streamable HTTP + Bearer JWT| M
  X([MCP Clients:<br/>Claude Desktop / Cursor / Inspector]) -->|Bearer JWT| M
  subgraph S [Trust Boundary — Deterministic Code]
    M[8 MCP Tools] --> R[guardrails.py]
    R --> D[(SQLAlchemy DB<br/>Users · Restaurants · Dishes · Carts · Orders · Audit Logs)]
  end