# Plan: Customer web chat

- Spec: specs/phase-2/07-web-chat/spec.md
- Status: Checked

## 1. Goal
<!-- Same goal as the spec, in 1 or 2 lines. -->
Build the Phase 2 customer web chat page (W1-W8) in plain HTML/CSS/JS under `web/`, using the existing Phase 2 backend contract and keeping the Phase 1 UI look/feel.

## 2. Current state
<!-- What exists now? What is missing? 3 to 6 bullets. -->
- Phase 2 backend is ready: `/api/login`, `/api/logout`, `/api/chat`, `/api/tickets`, `/api/health` with session token auth and ticket/source behavior (Features 5/6).
- Phase 1 UI exists in `frontend/` (Vite + React) with QuickBasket styling (chat bubbles, typing indicator, layout/colors) but it uses the old Phase 1 chat flow (`/api/chat/new`, `thread_id`, staff refund approval UI) and no customer login/My tickets/Talk to a person flow.
- No `web/` directory exists yet. The Phase 2 brief allows `web/` plain HTML/JS served by FastAPI (chosen).
- FastAPI currently serves API routes only; it does not mount a `web/` static page.
- Missing W1-W8 customer web experience against Phase 2 contract, plus manual checklist in `specs/phase-2/07-web-chat/tasks.md`.

## 3. Design
<!-- How will you build it? Which files will change? What will each do? Keep it short. -->

### Files to change / add
- `specs/phase-2/07-web-chat/spec.md` - feature spec (W1-W8).
- `specs/phase-2/07-web-chat/plan.md` - this plan.
- `specs/phase-2/07-web-chat/tasks.md` - manual checklist/tasks (ticked while trying).
- `web/index.html` - login screen + chat screen + My tickets panel + controls (Talk to a person, New chat, Log out).
- `web/styles.css` - QuickBasket visual style reused/adapted from Phase 1 look (colors, cards, bubbles) with phone-sized responsive layout.
- `web/app.js` - plain JS state + API calls to backend only (`/api/login`, `/api/chat`, `/api/tickets`, `/api/logout`); renders messages/sources/tickets/errors.
- `copilot/api.py` - mount `web/` static files (after API routes) so the page is served by FastAPI; keep all existing Phase 1/Phase 2 API behavior unchanged.

### Design decisions
- **Stack:** plain HTML/CSS/JS in `web/` (no new packages). This matches the brief and avoids touching the Phase 1 React app.
- **UI consistency:** reuse Phase 1 visual language (green/cream palette, rounded cards, chat bubbles, typing dots, header feel) by porting/adapting styles and layout into `web/styles.css`; do not copy Phase 1 JS logic that uses old endpoints.
- **Auth/session:** store Phase 2 session token + customer name/id in `sessionStorage` (cleared on logout/tab close behavior acceptable). Every protected request sends `Authorization: Bearer <token>`.
- **Chat contract:** generate a client `chat_id` per chat session (e.g. `chat-<timestamp/random>`). Send `{chat_id, message}` to `POST /api/chat`; render `reply`, `sources[]`, and `ticket`.
- **W6 handover:** "Talk to a person" sends a clear handover message (`I want to talk to a real person`) through the normal `/api/chat` flow so backend applies T4/T5/T9 rules.
- **W7 new chat:** reset local chat messages and generate a new `chat_id` (keep login session). Logout calls `/api/logout` then clears local session and returns to login.
- **W8:** no secrets/keys in web files; only relative `/api/...` calls to same backend origin; responsive CSS for phone-sized screens.
- **Compatibility:** do not remove or break existing `frontend/` Phase 1 portal/staff page. Mounting `web/` must not shadow `/api/*`.

## 4. Contract impact
<!-- Do we change any names, inputs, outputs, log fields or endpoints from TECH-REQUIREMENTS.md? -->
<!-- If yes: stop and ask the lead first. If no: write "None". -->
None. The web page will consume existing Phase 2 contracts exactly (`/api/login`, `/api/logout`, `/api/chat`, `/api/tickets`). Serving static `web/` is an implementation detail and does not change API names/shapes.

## 5. Test plan
<!-- List the tests you will write. Give each a name and the rule it checks. -->
<!-- Example: test_R11b_day_8_is_too_late checks R11 -->
Minimum required by brief: a manual checklist in `specs/phase-2/07-web-chat/tasks.md`, ticked while trying.

Manual checks (mapped to rules):
- `W1-login-success` (W1) - C-101 / 4567 logs in and shows chat.
- `W1-login-failure-clear-message` (W1) - wrong digits shows clear error.
- `W2-chat-typing-disabled` (W2) - Send disabled and "typing..." visible while waiting.
- `W3-sources-shown` (W3) - help answer shows sources under reply.
- `W4-ticket-number-status` (W4) - ticket-created reply shows ticket number and status.
- `W5-my-tickets-shows-reply` (W5) - My tickets lists status and staff reply.
- `W6-talk-to-person` (W6) - button creates handover ticket.
- `W7-new-chat` (W7) - fresh chat starts.
- `W7-logout` (W7) - session forgotten, login screen returns.
- `W8-no-secrets-network-mobile` (W8) - no keys in web files; only backend calls; phone-sized layout works.

Optional automated smoke (only if time): FastAPI `TestClient` static-page fetch for `/` serving `web/index.html` (no browser/network).

## 6. Risks
<!-- What could go wrong? What will you do about it? -->
- Mounting static files at `/` can shadow API routes if done incorrectly. Mitigation: mount after API routes and verify `/api/health` still works.
- UI may accidentally follow Phase 1 old chat contract. Mitigation: use only Phase 2 endpoints/shapes in `web/app.js`.
- Secrets accidentally copied into frontend files. Mitigation: no env/key values in `web/`; verify via browser source/network and repo search.
- Mobile layout regressions. Mitigation: simple responsive CSS and manual phone-width check.
- Session expiry causes confusing errors. Mitigation: handle 401 by clearing session and showing login message.

## 7. Done checklist
- [ ] All spec acceptance criteria have a manual check
- [ ] Manual checklist in `specs/phase-2/07-web-chat/tasks.md` is ticked while trying
- [ ] Phase 1 tests still pass (`uv run pytest -q`) if code changed
- [ ] Spec, plan and tasks are updated and match the code
- [ ] No secrets or `.env` committed
- [ ] No stray files (`db/`, `qdrant_data/`, logs, caches)

## 8. Changes from the spec
<!-- If you had to change something from the spec while building, write it here. -->
<!-- If nothing changed, leave this section as "None". -->
None.

