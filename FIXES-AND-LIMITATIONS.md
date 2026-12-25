# Krikbuzz Live - repair notes

## Changes in this repaired copy

- Standardized the local backend port to `8010`, matching the Vite `/api` and `/ws` proxies.
- Made Gemini SDK loading optional so the API can start without the optional Gemini package; rule-based grounded fallbacks remain available.
- Fixed the four-hour next-match flow in the web client: it polls match status and automatically switches to the next match when the server scheduler promotes it to `LIVE`.
- Removed the countdown's repeated reload loop after the timer expires.
- Added a `WICKET` celebration overlay alongside FOUR and SIX celebrations.
- Added a visible video panel that clearly reports when no authorized stream URL is configured.
- Fixed T20 match completion so the chase ends when the target is passed, or at 10 wickets / 20 overs.
- Created a clean initial SQLite database with a live `demo` match so a fresh launch does not inherit an old completed match.
- Changed the global theme tokens and main navigation to a blue-and-white palette.
- Added setup instructions and clarified that the included simulator is demo data, not verified real-world scores.

## Verification performed

- Backend test suite: `15 passed`.
- Frontend TypeScript project build/check: passed (`tsc -b`).
- Vite production bundling could not be verified in this Linux repair environment because the uploaded `node_modules` contained Windows-specific optional Rollup binaries. Run `npm ci` on the target Windows machine before `npm run build`.

## Important integrations still requiring credentials / permission

- The uploaded project did not contain a Sportmonks API key or a Sportmonks live-score integration. The current ball generator is a local simulator and is visibly labelled as simulated. Real match scores require a working cricket data provider integration and valid API credentials.
- The uploaded project did not contain a broadcaster-authorized live video URL. The UI now shows an explicit unavailable state until an authorized embed URL is configured.
- The original `backend/.env` contained a Gemini credential. It is intentionally excluded from this repaired ZIP. Rotate that credential, then put a new key in your local `backend/.env` if Gemini features are needed.
