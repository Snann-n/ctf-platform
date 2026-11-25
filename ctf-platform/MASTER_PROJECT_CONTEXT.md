# LOST HALF CTF — MASTER PROJECT CONTEXT & HISTORICAL DOSSIER
*Compiled: 2026-11-25 · Complete Exhaustive Context Repository*

---

## 1. Executive Summary & Core Mission
"Lost Half" is an authentic Marvel *Avengers: Endgame*-themed Capture The Flag (CTF) tournament platform developed for a competitive cybersecurity event. 

- **Core Theme**: "Half of everything is gone. Take it back." Players recover the six Infinity Stones (Space, Power, Reality, Mind, Soul, Time) by solving categorized challenges.
- **Victory Condition (The Snap)**: Gathering the required number of challenges across all stones unlocks the Stark Nano Gauntlet. The team or player triggers "Execute The Snap", playing an authentic cinematic video, triggering haptic soundscapes, and revealing the **Quantum Core Epilogue** modal with debrief metrics and squad honor rolls.
- **Repository**: `C:\Users\ASUS\ctf-platform-repo\ctf-platform`
- **Docker Container**: `losthalf-ctf` running on Python 3.12-slim with Waitress WSGI (32 concurrent worker threads) on `http://127.0.0.1:4002`.
- **Database**: `instance/ctf.db` (SQLite in WAL mode, indexed, vacuumed).
- **Admin Account**: `Someone` / `Someone@CTF2026!` (Dashboard at `/admin`).

---

## 2. Chronological History of User Decisions & Built Architecture

### Phase A: Architecture, Gauntlet & Visual Engineering
1. **Interactive Vector Gauntlet Stage (`templates/_stones.html`)**:
   - 1024x1024 SVG/Canvas interactive Stark Nano Gauntlet.
   - Calibrated socket rings matching physical comic/MCU proportions:
     - Space: `(492, 328)`, Middle Finger, Blue `#3b82f6`
     - Power: `(405, 340)`, Index Finger, Purple `#a855f7`
     - Reality: `(592, 338)`, Ring Finger, Red `#ef4444`
     - Mind: `(530, 482)`, Dorsal Core, Yellow `#eab308`
     - Soul: `(678, 362)`, Pinky Finger, Orange `#f97316`
     - Time: `(268, 470)`, Thumb, Green `#22c55e`
   - Photorealistic gem textures (`static/img/gem_*_photoreal.png`) and laser conduits routing power from knuckle sockets into the dorsal core.
2. **Audio System (`static/audio/`, `static/app.js`)**:
   - Web Audio API synthesizer + ambient SFX.
   - Sleek golden HUD `#sound-toggle` button in the top navigation.
   - Mute/Unmute state persisted in `localStorage`.
3. **The Snap Mechanics**:
   - Video cutscene (`static/video/snap_cinematic.mp4` / `hulk-snap-video`).
   - Preload optimization: `preload="none"` actively saves 6.35 MB per user on initial load.
   - Video dynamically reveals, unmutes, plays, and smoothly triggers the post-snap epilogue modal.

---

### Phase B: The 12 Tournament Fixes (Locked & Verified)
1. **Item 1: Rules Overhaul (`templates/rules.html`)**:
   - Official 8 tournament directives established (Eligibility, Team Formation, Flag Submission, Prohibited Actions, Vormir Sacrifice, Snap Execution, Scoreboard & Tie-Breakers, Support).
   - **Permitted Tooling section was completely removed** per explicit instruction.
2. **Item 2: Soul Stone Sacrifice Context (`templates/challenges.html`)**:
   - Rule 5 directive displayed in all 3 states of the Vormir altar pod (1 designated member per team sacrifices a foundational stone to obtain the .OVA, restored upon solve).
3. **Item 3: Navigation Bar Clean-up (`templates/base.html`)**:
   - Removed the `"LIVE"` pill (`#nav-event-pill`).
   - Retained the golden HUD sound toggle (`#sound-toggle`).
4. **Item 4: Snap Button Polish (`templates/_stones.html`, `static/style.css`)**:
   - Polished with gold gradient (`#FFD700` &rarr; `#E4B65B` &rarr; `#d4af37`), active energetic pulse animation (`snap-btn-pulse`), tactile hover scale, and reliable armed state.
5. **Item 5: Post-Snap Debrief Popup (Concept 2: The Quantum Core Epilogue)**:
   - Sequence of 6 infinity singularities in order (Space, Power, Reality, Mind, Soul, Time).
   - Heading: *"THE LOST HALF HAS RETURNED."*
   - Squad honor roll banner listing all team members.
   - Debrief metrics: 6/6 Complete, Timeline Secured, Synchronized timestamp.
6. **Item 6: Hero Branding (`templates/index.html`)**:
   - Removed the `LOST HALF • OFFICIAL CTF ARENA` hero tag pill.
7. **Item 7: Tournament Statistics Removed (`templates/index.html`)**:
   - Completely deleted the "Tournament Statistics" live strip from the homepage to eliminate background polling and reduce landing page scroll length.
8. **Item 8: FAQ Solo vs Team (`templates/index.html`)**:
   - Clarified that team mode is strictly limited to **2–3 players**.
9. **Item 9: Team Size Backend Enforcement (`app.py`)**:
   - Configured `MAX_TEAM_SIZE = 3`. Team creation and join routes strictly reject teams exceeding 3 players.
10. **Item 10: Clean Challenge Cards (`templates/challenges.html`)**:
    - Removed solver names and First Blood badges (`tag-first-blood`) from challenge cards so cards display cleanly without player names.
11. **Item 11: Soul Stone Flag Submission (Option B)**:
    - Single dedicated inline flag submission form inside the Vormir pod.
    - Suppressed rendering of duplicate challenge cards below it.
12. **Item 12: Stone Ordering Synchronized**:
    - Strict sequence enforced across all pages:
      `Space` &rarr; `Power` &rarr; `Reality` &rarr; `Mind` &rarr; `Soul` &rarr; `Time`.

---

### Phase C: Performance Optimization & Debloat
- **Native Gzip Compression**: Enabled via custom WSGI middleware in `app.py`.
  - CSS (`style.css`): 170.9 KB &rarr; 32.4 KB (81.0% reduction)
  - JS (`app.js`): 75.5 KB &rarr; 19.2 KB (74.6% reduction)
  - HTML (`/` & `/challenges`): ~70% wire reduction
- **Coalescing In-Memory Cache**:
  - `/api/live-stats` coalesced with a 5-second TTL, reducing latency to **1.39 ms**.
- **SQLite Performance**:
  - WAL journal mode, `synchronous=NORMAL`, `cache_size=-32000` (32MB), covering indexes on `(user_id, challenge_id)` and `(team_id)`.

---

### Phase D: Bugfixes
- **Squad Honor Roll Jinja Error Fix (Commit `84e2a8c`)**:
  - *Symptom*: Navigating to `/challenges` returned `500 Internal Server Error`.
  - *Root Cause*: `my_team.members|map(attribute='user.username')` failed because `my_team.members` is a list of `User` instances directly.
  - *Fix*: Changed to `my_team.members|map(attribute='username')` in `templates/challenges.html`.

---

## 3. Google Drive Cloud Backups (`cloud:`)
- **Remote**: `cloud:LostHalf_CTF_Backup_20261125/` (Google Drive via rclone, 4.85 TB free).
- **Uploaded Artifacts**:
  - `LostHalf_CTF_Full_Repo_Backup_20261125.zip` (99.16 MB complete repository snapshot).
  - `database_and_keys/ctf.db`, `secret.key`, WAL, SHM.
  - `repository/` unpacked tree.
  - Note: `soulstone.ova` (11.3 GB) was deliberately excluded per user request.

---

## 4. Current Pre-Competition Operational Action Items
These 4 items require organizer action before live participants begin:

1. **Competition Window Expiry**:
   - `event_start = 2026-11-24T07:20:00Z`
   - `event_end = 2026-11-24T08:00:00Z` (ended earlier).
   - *Action*: Update `event_start` and `event_end` in `/admin` to the actual tournament schedule so submissions are open.
2. **Scoreboard Test Data Reset**:
   - Current database contains 28 test solves, 44 test submissions, 4 snaps, 1 sacrifice, and team `stfu` with 1200 points.
   - *Action*: Run a clean wipe on `solve`, `submission`, `sacrifice`, `snap`, and test users before opening registration.
3. **Mind Stone & Time Stone Challenges**:
   - Database has 33 active challenges across Space (7), Reality (10), Power (15), Soul (1).
   - Mind Stone and Time Stone have 0 challenges.
   - *Action*: Import challenges for Mind and Time (e.g. from `downloaded_challenges\OSINT` and `Reverse engineering`) or adjust unlock criteria so the 6-stone gauntlet can be solved.
4. **Soul Stone Ransomware .OVA Download URL**:
   - Setting `soul_ova_url = https://storage.googleapis.com/losthalf-ctf/Vormir_Ransomware.ova` returns 404.
   - *Action*: Host `C:\Users\ASUS\Downloads\soulstone.ova` on a valid cloud storage / Google Drive public link and update `soul_ova_url` in `/admin`.

---

## 5. Verification Commands
- `python scratch/verify_all_fixes.py` &rarr; Checks all 12 tournament fixes.
- `python scratch/verify_optimizations.py` &rarr; Checks Gzip wire size and live stats caching.
- `docker restart losthalf-ctf` &rarr; Restarts CTF platform container.
- `docker logs --tail 50 losthalf-ctf` &rarr; Inspects runtime container logs.
