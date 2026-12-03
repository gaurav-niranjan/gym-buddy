# Gym Buddy web app

The Next.js frontend for Gym Buddy. Users sign in with Clerk, upload their Strong export, ask a question and get a fact-checked report. All the work happens in the FastAPI backend in the parent folder; this app only calls it.

## Run it locally

1. Start the API from the project root (Docker must be running):

   ```bash
   uv run uvicorn gym_buddy.server:app --reload
   ```

2. Create `web/.env.local` with your Clerk keys (Clerk dashboard → API keys) and the API address:

   ```env
   NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=pk_test_...
   CLERK_SECRET_KEY=sk_test_...
   NEXT_PUBLIC_API_URL=http://localhost:8000
   ```

3. Start the app:

   ```bash
   npm install
   npm run dev
   ```

Open http://localhost:3000. The API only accepts tokens from the origins in its `GYM_BUDDY_FRONTEND_ORIGINS` setting, which defaults to `http://localhost:3000`.

## How it fits together

- `proxy.ts` runs Clerk on every page request, so pages know who is signed in.
- `app/page.tsx` shows the landing to signed-out visitors and `components/Dashboard.tsx` to signed-in users.
- `lib/api.ts` calls the API with a fresh Clerk session token on each request (`Authorization: Bearer ...`).
- A report takes minutes: the dashboard queues it with `POST /reports`, then polls `GET /reports/{id}` every 3 seconds. Reloading the page picks up a report that is still running.
- The look (black, lime, Bebas Neue and Manrope, dot grid and specks) is in `app/globals.css` and `components/Specks.tsx`, carried over from the original Gradio app.

`NEXT_PUBLIC_*` values are built into the JavaScript bundle, so set them before `npm run build`.
