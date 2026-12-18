# Deploy: Vercel (frontend) + Render (API) + Supabase (DB)

The frontend calls `/api` and `/webhooks` on its own origin; `frontend/vercel.json` rewrites them to Render.
Same origin means no CORS, and passkeys bind to the Vercel domain.

1. **Render**: New > Blueprint > pick this repo (reads `render.yaml`). Fill the secrets it asks for
   (`DATABASE_URL` = Supabase Session pooler string, `DEMO_PASSWORD`, `OCR_SPACE_API_KEY`, `GROQ_API_KEY`).
   Note the service URL. If it is not `https://checkit-api-k0t7.onrender.com`, edit both destinations in `frontend/vercel.json`.
2. **Vercel**: Import the repo, Root Directory `frontend`, framework Vite (build `vite build`, output `dist`). Deploy.
3. Open the Vercel URL, log in with a demo user, upload a register, run detection, test a passkey.
4. Before judging, hit the Render URL once (free tier sleeps after 15 min idle; first request takes ~40 s).
5. In /setup set `public_base_url` to the Vercel URL so QR links point at it.
