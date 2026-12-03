# Rainfall Story frontend

The Next.js App Router app, with a react-three-fiber globe, visx charts and Framer Motion. See the [root README](../README.md).

| Command | What it does |
|---|---|
| `pnpm dev` | Dev server on :3000; `/api/*` is proxied to `RAINFALL_API_URL` (default `http://127.0.0.1:8000`) |
| `pnpm typecheck && pnpm lint && pnpm test` | Checks run by `make test` |
| `pnpm build && pnpm start --port 3100`, then `node scripts/lighthouse.mjs` | Writes `docs/LIGHTHOUSE.md` |
