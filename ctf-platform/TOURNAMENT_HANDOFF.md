# LOST HALF CTF — TOURNAMENT HANDOFF & SESSION STATE
*Generated: 2026-11-25*

This document provides full context for any new agent or session to immediately resume work with zero knowledge loss.

---

## 1. System & Environment Overview
- **Repository Location**: `C:\Users\ASUS\ctf-platform-repo\ctf-platform`
- **Active Docker Container**: `losthalf-ctf` (Python 3.12-slim, Waitress WSGI, 32 worker threads)
- **Host Binding**: `http://127.0.0.1:4002` (Healthcheck on `/api/live-stats`)
- **Database**: `instance/ctf.db` (SQLite in WAL mode, indexed and vacuumed)
- **Session Secret Key**: `instance/secret.key`
- **Admin Account**: `Someone` / `Someone@CTF2026!` (Admin panel at `/admin`)

---

## 2. Completed & Verified Fixes (100% Locked)
All 12 requested tournament fixes and performance optimizations are verified and passing:
1. **Rules Page** (`templates/rules.html`): Official 8 tournament rules intact. *Permitted Tooling section was completely removed*.
2. **Soul Stone Context** (`templates/challenges.html`): Rule 5 sacrifice directive integrated into all 3 Vormir altar pod states.
3. **Navbar** (`templates/base.html`): Removed `"LIVE"` pill (`#nav-event-pill`); retained sleek gold HUD sound toggle (`#sound-toggle`).
4. **Gauntlet Snap Button** (`_stones.html`, `style.css`): Gold gradient pulse charging animation (`snap-btn-pulse`), tactile hover scale, armed trigger.
5. **Post-Snap Epilogue Modal (Concept 2)** (`challenges.html`): Sequence of 6 infinity singularities, honor roll banner, debrief metrics (Timeline Secured, 6/6 Complete), and action buttons.
6. **Hero Branding** (`templates/index.html`): Removed `LOST HALF • OFFICIAL CTF ARENA` pill.
7. **Tournament Statistics** (`templates/index.html`): Landing page live strip completely removed.
8. **FAQ** (`templates/index.html`): Updated clarifying team mode is strictly limited to 2–3 players.
9. **Team Size Limit**: `MAX_TEAM_SIZE = 3` strictly enforced in `app.py`.
10. **Challenge Cards**: Solver names and First Blood badges removed so cards display cleanly.
11. **Soul Stone Flag Submission (Option B)**: Single dedicated inline form inside Vormir altar pod; duplicate challenge card skipped.
12. **Stone Arrangement Reordered**: Strictly Space &rarr; Power &rarr; Reality &rarr; Mind &rarr; Soul &rarr; Time across landing, challenges, gauntlet, and modal crest.
13. **Recent Bugfix (`84e2a8c`)**: Fixed Jinja squad honor roll mapping (`attribute='username'`) to resolve 500 internal server error for players logged into teams.

---

## 3. Google Drive Backup Status
- **Google Drive Remote**: `cloud:LostHalf_CTF_Backup_20261125/` (via rclone)
- **Archive Uploaded**: `LostHalf_CTF_Full_Repo_Backup_20261125.zip` (99.16 MB)
- **Database & Keys Uploaded**: `database_and_keys/` (`ctf.db`, `secret.key`, WAL, SHM)
- **VM Machine**: `soulstone.ova` (11.3 GB) in `C:\Users\ASUS\Downloads` was explicitly excluded per organizer request.

---

## 4. Current Pre-Competition Operational Items (Pending Organizer Decisions)
1. **Competition Window (`event_end`)**:
   - In DB settings: `event_start = 2026-11-24T07:20:00Z`, `event_end = 2026-11-24T08:00:00Z` (currently expired).
   - Must be updated in `/admin` to the live tournament window, otherwise non-admin flag submissions return `HTTP 410: Submissions are closed`.
2. **Scoreboard Test Data Reset**:
   - Currently, `ctf.db` contains 28 test solves, 44 test submissions, 4 test snaps, 1 sacrifice, test team `stfu` (1200 pts), and test accounts (`pentest_tester`, `auditor1`, etc.).
   - Needs a clean wipe before participants register so everyone starts at 0 points.
3. **Mind Stone & Time Stone Challenges**:
   - Current DB has 33 challenges: Space (7), Reality (10), Power (15), Soul (1).
   - Mind Stone and Time Stone currently have 0 challenges. Need either challenge imports (from `downloaded_challenges\OSINT` and `Reverse engineering`) or sector unlock adjustments.
4. **Soul Stone VM OVA Hosting**:
   - `soul_ova_url = https://storage.googleapis.com/losthalf-ctf/Vormir_Ransomware.ova` returns 404.
   - Local file `C:\Users\ASUS\Downloads\soulstone.ova` exists (11.3 GB). Update `soul_ova_url` in `/admin` with a valid hosting/Drive link.

---

## 5. Verification Scripts
- `python scratch/verify_all_fixes.py` &rarr; Verifies all 12 tournament fixes.
- `python scratch/verify_optimizations.py` &rarr; Verifies Gzip compression and live-stats caching.
