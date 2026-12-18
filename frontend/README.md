# Smart Farming — frontend

React 19 + Vite app for the Smart Farming project. See the [main README](../README.md) for setup,
features, the API it talks to, and known limitations.

```bash
npm install
npm run dev        # http://localhost:5173 (proxies /api and /media to Django on :8000)
npx vitest run     # tests
npm run build      # production build
npm run lint       # oxlint
```

- `src/pages/` — one page per route, each with its own CSS Module and test file
- `src/hooks/` — one data hook per page
- `src/api/` — axios client and per-feature API helpers
- `src/utils/` — shared helpers (date formatting, audio recording)
- `src/i18n/locales/` — English, Kannada and Hindi strings
- `src/styles/` — design tokens and shared styles
