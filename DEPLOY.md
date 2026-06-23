# Deploying SpecForge-MCP (free tiers)

The public, always-on demo is **demo mode** (a cached forge run, no keys/Docker). Live forging
needs Redis + a worker, and the Docker verifier needs Docker on the host.

## Option 1 — Hugging Face Spaces (Streamlit, demo mode)
1. Create a **Streamlit** Space; push/connect this repo. The entrypoint `app.py` is ready.
2. Space → Settings → Variables: `DEMO_MODE=1`.
3. The Space serves `samples/demo_job.json` with zero secrets.
   - If a separate Space README is needed, start it with:
     ```yaml
     ---
     title: SpecForge-MCP
     sdk: streamlit
     app_file: app.py
     ---
     ```

## Option 2 — cloudflared tunnel (live, from your laptop)
```bash
docker compose up --build          # UI :8501 (worker uses VERIFIER=local in compose)
cloudflared tunnel --url http://localhost:8501
```

## Option 3 — persistent box (Docker sandbox verifier)
- Oracle Cloud Always-Free ARM VM or a cheap Hetzner box with Docker.
- `make sandbox-image` once (builds `specforge-sandbox:latest`).
- Run the forge with `VERIFIER=docker` for true kernel-isolated verification.
- Most managed PaaS forbid privileged Docker-in-Docker; self-host the sandbox on a VPS.

## Notes
- The demo Space needs **no secrets**. Keep `GROQ_API_KEY` (for self-repair) in host env only.
- `jobs/` and `artifacts/` are Docker volumes so results persist across restarts.

---

## Pushing to GitHub (personal identity, isolated from any work git config)
```bash
cd C:\personal_project\specforge-mcp
git init
git config user.name  "aman7251"
git config user.email "ranaamansingh7251@gmail.com"
git add .
git commit -m "feat: SpecForge-MCP MVP"
git branch -M main
git remote add origin https://github.com/aman7251/specforge-mcp.git
git push -u origin main      # username: aman7251 ; password: your fine-grained PAT
```
> Rotate any token shared in plaintext. Use a fine-grained PAT scoped to this repo with
> **Contents: Read and write**.
