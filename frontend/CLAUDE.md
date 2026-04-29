# Jarvis Frontend

## Running
    cd frontend && npm run dev
    # or from root: make dev-frontend
    # Opens on http://localhost:5173

## Stack
- React 19 + TypeScript
- Vite (build tool)
- Tailwind CSS v4 (utility classes, via @tailwindcss/vite plugin)
- Shadcn/ui — planned for Phase 2 (components will live in src/components/ui/)
- React Router (routing)

## Adding a New Page
1. Create page component in src/pages/
2. Add route in App.tsx
3. Add nav link in layouts/AppLayout.tsx

## Conventions
- Functional components only, no class components
- Hooks for state and side effects
- API calls go through src/api/client.ts (handles JWT, base URL)
- TypeScript strict mode — no any, no implicit types
- Tailwind for all styling — no CSS files, no inline styles

## Testing
    npm test                  # run all
    npm test -- --run         # run once (no watch)
- Vitest + React Testing Library
- Test files: src/__tests__/ or co-located as *.test.tsx