# Furnishka Lifecycle CRM — Frontend

Responsive React/Vite frontend for the CRM Lifecycle Management Platform. It connects to the Django API through Vite's `/api` development proxy. Admin and Team User navigation follows the profile returned by the authenticated API; backend permissions remain authoritative.

## Run locally

```powershell
cd D:\crm-lifecycle-etl-assignment\frontend
npm install
npm run dev
```

Start the Django API as described in [`../backend/README.md`](../backend/README.md), then open the local URL printed by Vite. Create a production bundle with `npm run build` and preview it with `npm run preview`.

## Stack

- React with Vite, JavaScript/JSX
- React Router DOM
- Lucide React icons
- Recharts
- Plain CSS; no Tailwind

## Included

- Responsive collapsible sidebar with nine routed navigation items.
- JWT login, refresh and logout backed by Django; no mock authentication.
- Role-protected routes and team-scoped leads/queues.
- Dashboard metrics, lifecycle and team charts, recent ETL runs and pipeline activity from warehouse APIs.
- Searchable, filterable, paginated lead table and read-only lead details.
- Team queue filtering, ETL history and Admin pipeline trigger, data-quality filters, and SQL analytics results.
- Debounced, keyboard-accessible CRM search backed by the authorized lead-search API.
- Persisted notification dropdown with unread counts and read actions, sourced from actual ETL, quality, and team-queue events.
- Personal settings for display name, password, theme, and event preferences; role and team are read-only.
- Local-time greeting that updates during a session and uses the authenticated user's display preference or assigned team.

Operational records are retrieved from the configured MySQL warehouse. When there is no successful ETL snapshot, data pages show an empty state instead of sample figures.
