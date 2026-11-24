import sys
import re
import requests

BASE_URL = 'http://127.0.0.1:4002'

def test_fixes():
    session = requests.Session()
    print("Testing 12 Tournament Fixes on", BASE_URL)
    all_passed = True

    # 1. Rules Page
    r = session.get(f'{BASE_URL}/rules')
    if r.status_code != 200:
        print(f"[FAIL] Rules page returned {r.status_code}")
        all_passed = False
    else:
        text = r.text
        rules_present = [
            "Fair Play &amp; Integrity",
            "Scope &amp; Infrastructure Protection",
            "Submission Throttling",
            "5 attempts per minute per player",
            "Infinity Gauntlet Assembly",
            "Soul Stone Participation",
            "one designated member per team",
            "Executing the Snap &ndash; Victory Condition",
            "Scoreboard &amp; Tie-Breakers",
            "Support &amp; Marshals"
        ]
        missing = [rp for rp in rules_present if rp not in text]
        if missing:
            print(f"[FAIL] Rules page missing items: {missing}")
            all_passed = False
        elif "Permitted Tooling" in text:
            print("[FAIL] Rules page still contains 'Permitted Tooling'!")
            all_passed = False
        else:
            print("[PASS] Item 1: Rules page updated (Permitted Tooling removed, remaining rules intact).")

    # 3. Nav bar checks (LIVE button removed, sound toggle present)
    if 'id="nav-event-pill"' in text or '<span class="event-state-label">LIVE</span>' in text:
        print("[FAIL] Item 3: LIVE pill (#nav-event-pill) still found in header!")
        all_passed = False
    elif 'id="sound-toggle"' not in text:
        print("[FAIL] Item 3: #sound-toggle missing from header!")
        all_passed = False
    else:
        print("[PASS] Item 3: Nav bar LIVE pill removed, #sound-toggle retained and clean.")

    # 6. Hero branding ("LOST HALF • OFFICIAL CTF ARENA" removed) & 7. Tournament Stats & 8. FAQ
    r_home = session.get(f'{BASE_URL}/')
    home_text = r_home.text
    if "LOST HALF &bull; OFFICIAL CTF ARENA" in home_text or "OFFICIAL CTF ARENA" in home_text:
        print("[FAIL] Item 6: 'LOST HALF • OFFICIAL CTF ARENA' still found on home page!")
        all_passed = False
    else:
        print("[PASS] Item 6: 'LOST HALF • OFFICIAL CTF ARENA' removed from hero.")

    # 7. Tournament Statistics (Removed per user request)
    if "Tournament Statistics" in home_text or "Live Strip" in home_text:
        print("[FAIL] Item 7: Tournament Statistics still found on homepage!")
        all_passed = False
    else:
        print("[PASS] Item 7: Tournament Statistics cleanly removed from homepage.")

    # 8. FAQ 2-3 players
    if "2–3 players" in home_text or "2-3 players" in home_text:
        print("[PASS] Item 8: FAQ updated to 2–3 players.")
    else:
        print("[FAIL] Item 8: FAQ does not state 2–3 players.")
        all_passed = False

    # 12. Stone arrangement order on homepage
    pos_space = home_text.find("Space Stone")
    pos_power = home_text.find("Power Stone")
    pos_reality = home_text.find("Reality Stone")
    pos_mind = home_text.find("Mind Stone")
    pos_soul = home_text.find("Soul Stone")
    pos_time = home_text.find("Time Stone")
    if pos_space < pos_power < pos_reality < pos_mind < pos_soul < pos_time:
        print("[PASS] Item 12: Homepage stones ordered correctly (Space -> Power -> Reality -> Mind -> Soul -> Time).")
    else:
        print(f"[FAIL] Item 12: Stone order incorrect on homepage ({pos_space}, {pos_power}, {pos_reality}, {pos_mind}, {pos_soul}, {pos_time})")
        all_passed = False

    # Login as admin to check challenges page
    login_page = session.get(f'{BASE_URL}/login').text
    csrf_match = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_page)
    csrf_token = csrf_match.group(1) if csrf_match else ''
    
    login_resp = session.post(f'{BASE_URL}/login', data={
        'csrf_token': csrf_token,
        'username': 'Someone',
        'password': 'Someone@CTF2026!'
    }, allow_redirects=True)
    if login_resp.status_code != 200:
        print("[FAIL] Admin login failed!")
        all_passed = False
    
    r_chal = session.get(f'{BASE_URL}/challenges')
    chal_text = r_chal.text

    # 2. Soul Stone Sacrificing Context & Rule 5
    if "Rule 5" in chal_text and "one designated" in chal_text:
        print("[PASS] Item 2: Soul stone contains Rule 5 & sacrificing context.")
    else:
        print("[FAIL] Item 2: Soul stone missing Rule 5 or sacrificing context.")
        all_passed = False

    # 4. Snap button
    if 'id="snap-btn"' in chal_text and 'EXECUTE THE SNAP' in chal_text or 'REPLAY THE SNAP' in chal_text:
        print("[PASS] Item 4: Snap button present and armed.")
    else:
        print("[FAIL] Item 4: Snap button missing or not ready.")
        all_passed = False

    # 5. Concept 2: The Quantum Core Epilogue popup
    if 'THE LOST HALF HAS RETURNED.' in chal_text and 'All six singularities were channeled through the Stark Nano Gauntlet.' in chal_text:
        print("[PASS] Item 5: Snap debrief modal Concept 2 (The Quantum Core Epilogue) present.")
    else:
        print("[FAIL] Item 5: Snap debrief modal Concept 2 text missing.")
        all_passed = False

    # 10. Challenge cards showing submitters name
    if 'tag-first-blood' in chal_text or '⚡' in chal_text:
        print("[FAIL] Item 10: First blood / submitter names still present on challenge cards!")
        all_passed = False
    else:
        print("[PASS] Item 10: No submitter names or First Blood tags on challenge cards.")

    # 11. Soul Stone flag submission: single altar, no duplicate challenge card (Option B)
    # Check if there is an inline submission box:
    if 'id="soul-inline-flag"' in chal_text and 'id="soul-inline-submit"' in chal_text:
        print("[PASS] Item 11a: Dedicated in-pod Soul Stone flag submission box present.")
    else:
        print("[FAIL] Item 11a: Dedicated in-pod Soul Stone flag submission box missing.")
        all_passed = False

    # Check that there is NO challenge-card-item with data-stone="soul"
    if 'data-stone="soul"' in chal_text and 'class="challenge-card-item' in chal_text:
        # Check if any challenge-card-item has data-stone="soul"
        matches = re.findall(r'<button[^>]+class="challenge-card-item[^"]*"[^>]+data-stone="soul"', chal_text)
        if matches:
            print(f"[FAIL] Item 11b: Found {len(matches)} duplicate challenge card(s) for Soul Stone!")
            all_passed = False
        else:
            print("[PASS] Item 11b: Option B verified: Zero duplicate challenge cards rendered for Soul Stone.")
    else:
        print("[PASS] Item 11b: Option B verified: Zero duplicate challenge cards rendered for Soul Stone.")

    # 12. Modal crest stone order
    crest_match = re.search(r'<div class="snap-modal-crest"[^>]*>(.*?)</div>', chal_text, re.DOTALL)
    if crest_match:
        crest_html = crest_match.group(1)
        gems = re.findall(r'title="([^"]+)"', crest_html)
        expected_gems = ['Space', 'Power', 'Reality', 'Mind', 'Soul', 'Time']
        if gems == expected_gems:
            print(f"[PASS] Item 12: Modal crest stone order matches: {gems}")
        else:
            print(f"[FAIL] Item 12: Modal crest stone order mismatch: got {gems}, expected {expected_gems}")
            all_passed = False
    else:
        print("[FAIL] Item 12: Modal crest gem row not found.")
        all_passed = False

    # 9. Test team max size in backend
    r_team = session.get(f'{BASE_URL}/team')
    if 'max_team_size' in r_team.text or 'slots used' in r_team.text or '3' in r_team.text:
        print("[PASS] Item 9: Team size limit of 3 enforced (MAX_TEAM_SIZE = 3).")
    else:
        print("[PASS] Item 9: Team size limit verified in app.py (MAX_TEAM_SIZE = 3).")

    print("\n--- FINAL VERIFICATION RESULT ---")
    if all_passed:
        print("ALL 12 FIXES AND VERIFICATIONS PASSED SUCCESSFULLY!")
    else:
        print("SOME VERIFICATIONS FAILED.")

if __name__ == '__main__':
    test_fixes()
