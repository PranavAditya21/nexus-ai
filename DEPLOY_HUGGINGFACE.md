# Deploying NEXUS AI for \$0/month (Hugging Face Spaces + Neon + Qdrant Cloud)

This guide deploys **NEXUS AI** completely free with **16 GB RAM** and **zero credit card required**.

---

## Step 1: Create Free Persistent Databases (~3 minutes)

### 1A. Neon PostgreSQL (Free 0.5 GB)
1. Go to [https://neon.tech](https://neon.tech) and sign up (GitHub or Google).
2. Create a new project named `nexus-ai`.
3. Copy the **Connection String** (looks like `postgresql://user:pass@ep-xxxx.aws.neon.tech/neondb?sslmode=require`).
   *(NEXUS AI automatically converts `postgresql://` to `postgresql+psycopg://` for SQLAlchemy 2.0.)*

### 1B. Qdrant Cloud (Free 1 GB Cluster)
1. Go to [https://cloud.qdrant.io](https://cloud.qdrant.io) and sign up.
2. Create a **Free Tier** cluster.
3. Copy your **Cluster URL** (`https://xxxx.aws.cloud.qdrant.io:6333`) and generate an **API Key**.

---

## Step 2: Create a Hugging Face Docker Space (~2 minutes)

1. Sign in to [https://huggingface.co](https://huggingface.co).
2. Click **New Space** (`https://huggingface.co/new-space`):
   - **Space name**: `nexus-ai`
   - **SDK**: Select **Docker** → **Blank**
   - **Space hardware**: **CPU basic · 2 vCPU · 16 GB · FREE**
   - Visibility: **Public** (for portfolio demo) or **Private**
3. Go to your Space's **Settings → Variables and secrets**:

   Add these **Secrets** (never commit them to Git):
   - `JWT_SECRET_KEY`: generate a long random string (`python -c "import secrets; print(secrets.token_urlsafe(64))"`)
   - `GROQ_API_KEY`: your Groq API key from [console.groq.com/keys](https://console.groq.com/keys)
   - `DATABASE_URL`: your Neon Postgres connection string
   - `QDRANT_URL`: your Qdrant Cloud cluster URL
   - `QDRANT_API_KEY`: your Qdrant Cloud API key

   Add these **Variables**:
   - `LLM_PROVIDER`: `groq`
   - `GROQ_MODEL`: `qwen/qwen3.8-27b`
   - `MIN_EVIDENCE_SCORE`: `0.05`
   - `CORS_ORIGINS`: `https://<your-hf-username>-nexus-ai.hf.space`

---

## Step 3: Push Your Repository to the Space

From `C:\Users\prana\.gemini\antigravity\scratch\nexus-ai`:

```powershell
git remote add hf https://huggingface.co/spaces/<your-hf-username>/nexus-ai
git push hf master:main
```
*(When prompted for password by Git, paste a Hugging Face **Write** Access Token from `https://huggingface.co/settings/tokens`.)*

Hugging Face Spaces will automatically:
1. Build the root `Dockerfile` (builds React Vite frontend + Python 3.11 FastAPI backend + pre-caches `BAAI/bge-small-en-v1.5` & `ms-marco-MiniLM-L-6-v2`).
2. Run `alembic upgrade head` against your Neon Postgres database.
3. Launch the full application on `https://<your-hf-username>-nexus-ai.hf.space`!

---

## Notes on Free Tier Behavior
* **Sleep on Inactivity**: Free HF Spaces sleep after 48 hours of no traffic and wake automatically on the next request (~15–30 seconds).
* **Persistence**: Because user accounts, metadata, and chunks live in **Neon Postgres** and vectors live in **Qdrant Cloud**, your indexed knowledge base survives Space restarts cleanly. *(Note: original PDF bytes stored in `/app/data/uploads` are ephemeral on free HF Spaces across full rebuilds; re-uploading restores PDF viewing if a Space rebuilds.)*
