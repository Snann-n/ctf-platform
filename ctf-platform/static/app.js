/* Arena controller & platform scripts, externalized for script-src self CSP. */

(function () {
  'use strict';

  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var csrf = csrfMeta ? csrfMeta.content : '';

  /* ---------- confirm destructive actions ---------- */
  document.addEventListener('submit', function (e) {
    var msg = e.target.getAttribute('data-confirm');
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  /* ---------- show selected file name ---------- */
  function humanSize(bytes) {
    if (!bytes) return '0 B';
    var units = ['B', 'KB', 'MB', 'GB'];
    var i = Math.floor(Math.log(bytes) / Math.log(1024));
    i = Math.min(i, units.length - 1);
    return (bytes / Math.pow(1024, i)).toFixed(i ? 1 : 0) + ' ' + units[i];
  }

  document.querySelectorAll('[data-file-input]').forEach(function (input) {
    input.addEventListener('change', function () {
      var zone = input.previousElementSibling;
      var label = zone && zone.querySelector ? zone.querySelector('.upload-name') : null;
      if (!label) label = document.getElementById('upload-name');
      if (!label) return;
      if (input.files && input.files.length) {
        label.textContent = input.files[0].name + ' · ' + humanSize(input.files[0].size);
      } else {
        label.textContent = 'No file selected';
      }
    });
  });

  /* ---------- copy invite codes / text ---------- */
  document.querySelectorAll('[data-copy]').forEach(function (button) {
    button.addEventListener('click', function () {
      var text = button.getAttribute('data-copy') || '';
      var original = button.textContent;
      function copied() {
        button.textContent = 'Copied';
        window.setTimeout(function () { button.textContent = original; }, 1600);
      }
      function fallback() {
        var input = document.createElement('textarea');
        input.value = text;
        input.setAttribute('readonly', '');
        input.style.position = 'fixed';
        input.style.opacity = '0';
        document.body.appendChild(input);
        input.select();
        try { document.execCommand('copy'); copied(); } catch (err) { /* no-op */ }
        input.remove();
      }
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(copied).catch(fallback);
      } else {
        fallback();
      }
    });
  });

  /* ---------- challenge countdowns ---------- */
  function remainingText(ms) {
    var total = Math.max(0, Math.floor(ms / 1000));
    var days = Math.floor(total / 86400);
    var hours = Math.floor((total % 86400) / 3600);
    var mins = Math.floor((total % 3600) / 60);
    var secs = total % 60;
    if (days) return days + 'd ' + hours + 'h';
    if (hours) return hours + 'h ' + mins + 'm';
    if (mins) return mins + 'm ' + secs + 's';
    return secs + 's';
  }

  function updateCountdowns() {
    var heroBox = document.getElementById('hero-countdown');
    if (heroBox) {
      var startStr = heroBox.getAttribute('data-start') || '';
      var endStr = heroBox.getAttribute('data-end') || '';
      var startMs = startStr ? Date.parse(startStr) : NaN;
      var endMs = endStr ? Date.parse(endStr) : NaN;
      var now = Date.now();
      var caption = document.getElementById('hero-countdown-caption');
      var body = document.getElementById('hero-countdown-body');

      if (!isNaN(startMs) && now < startMs) {
        if (caption) caption.textContent = 'TOURNAMENT KICKOFF:';
        if (body) body.innerHTML = 'Arena opens in <strong>' + remainingText(startMs - now) + '</strong>';
      } else if (!isNaN(endMs) && now < endMs) {
        if (caption) caption.textContent = 'ARENA ACTIVE:';
        if (body) body.innerHTML = 'Mission ends in <strong>' + remainingText(endMs - now) + '</strong>';
      } else if (!isNaN(endMs) && now >= endMs) {
        if (caption) caption.textContent = 'MISSION CONCLUDED:';
        if (body) body.innerHTML = '<span class="muted">Submissions closed</span>';
      } else if (!isNaN(startMs) && now >= startMs) {
        if (caption) caption.textContent = 'ARENA ACTIVE:';
        if (body) body.innerHTML = '<span class="glow-green">Combat Operations Live</span>';
      } else {
        if (caption) caption.textContent = 'TOURNAMENT STATUS:';
        if (body) body.innerHTML = '<span class="muted">Arena Active</span>';
      }
    }

    document.querySelectorAll('[data-countdown-to]').forEach(function (node) {
      if (heroBox && heroBox.contains(node)) return;
      var target = Date.parse(node.getAttribute('data-countdown-to') || '');
      if (isNaN(target)) return;
      var left = target - Date.now();
      node.textContent = left > 0 ? remainingText(left) : 'now';
    });
  }
  window.setInterval(updateCountdowns, 1000);
  updateCountdowns();

  /* ---------- landing page live stats ---------- */
  var liveStrip = document.querySelector('[data-live-stats-url]');
  if (liveStrip) {
    var livePending = false;
    var liveStatus = document.getElementById('live-stats-status');
    var leaders = document.getElementById('live-top-three');
    function refreshLiveStats() {
      if (livePending || document.hidden) return;
      livePending = true;
      fetch(liveStrip.dataset.liveStatsUrl, { headers: { Accept: 'application/json' } })
        .then(function (response) {
          if (!response.ok) throw new Error('Live stats unavailable');
          return response.json();
        })
        .then(function (data) {
          [['stat-operators', 'operators'], ['stat-flags', 'flags_captured'], ['stat-stones', 'stones_mounted']].forEach(function (entry) {
            if (Number.isFinite(data[entry[1]])) {
              var el = document.getElementById(entry[0]);
              if (el) el.textContent = data[entry[1]].toLocaleString();
            }
          });
          if (leaders && leaders.dataset.visible === 'true' && Array.isArray(data.top_three)) {
            leaders.replaceChildren();
            data.top_three.slice(0, 3).forEach(function (leader) {
              var item = document.createElement('li');
              var score = document.createElement('span');
              score.className = 'leader-score';
              score.textContent = leader.score + ' pts';
              item.append(document.createTextNode(leader.name + ' — '), score);
              leaders.appendChild(item);
            });
            if (!leaders.children.length) {
              var empty = document.createElement('li');
              empty.textContent = 'No ranked operators or teams yet.';
              leaders.appendChild(empty);
            }
          }
          if (liveStatus) liveStatus.textContent = 'Live totals updated. Refreshes every 30 seconds.';
        })
        .catch(function () {
          if (liveStatus) liveStatus.textContent = 'Live updates unavailable. Retrying in 30 seconds.';
          if (leaders && leaders.textContent.indexOf('Loading standings') !== -1) {
            leaders.firstElementChild.textContent = 'Standings temporarily unavailable.';
          }
        })
        .finally(function () { livePending = false; });
    }
    refreshLiveStats();
    window.setInterval(refreshLiveStats, 30000);
  }

  /* ---------- shared media controls ---------- */
  var ambient = document.getElementById('ambient-video');
  if (ambient) {
    ambient.muted = true;
    ambient.defaultMuted = true;
    function tryPlay() {
      if (!ambient.paused && ambient.currentTime > 0) return;
      var promise = ambient.play();
      if (promise && promise.catch) {
        promise.catch(function () {
          function onInteraction() {
            ambient.play().catch(function () {});
            ['click', 'keydown', 'touchstart', 'scroll'].forEach(function (evt) {
              window.removeEventListener(evt, onInteraction);
            });
          }
          ['click', 'keydown', 'touchstart', 'scroll'].forEach(function (evt) {
            window.addEventListener(evt, onInteraction, { once: true, passive: true });
          });
        });
      }
    }
    tryPlay();
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', tryPlay);
    }
    window.addEventListener('load', tryPlay);
    document.addEventListener('visibilitychange', function () {
      if (document.hidden) ambient.pause();
      else tryPlay();
    });
    if ('IntersectionObserver' in window) {
      var heroSection = document.querySelector('.home-hero');
      if (heroSection) {
        var heroVidObserver = new IntersectionObserver(function (entries) {
          entries.forEach(function (e) {
            if (!e.isIntersecting) {
              ambient.pause();
            } else if (!document.hidden) {
              tryPlay();
            }
          });
        }, { threshold: 0.05 });
        heroVidObserver.observe(heroSection);
      }
    }
  }

  /* ---------- sound synthesizer ---------- */
  var toggle = document.getElementById('sound-toggle');
  var enabled = false;
  var audioContext, audioMaster, audioDrone;
  try { enabled = localStorage.getItem('losthalf_audio') === 'true'; } catch (e) {}

  function labelSound() {
    if (!toggle) return;
    toggle.setAttribute('aria-pressed', String(enabled));
    toggle.setAttribute('aria-label', enabled ? 'Mute sound' : 'Enable sound');
    toggle.title = enabled ? 'Sound enabled (Click to mute)' : 'Sound muted (Click to enable)';
    var label = toggle.querySelector('.sound-label');
    var icon = toggle.querySelector('.sound-icon');
    if (label) label.textContent = enabled ? 'SOUND ON' : 'MUTED';
    if (icon) icon.textContent = enabled ? '\uD83D\uDD0A' : '\uD83D\uDD07';
  }

  function startAudio() {
    if (!enabled) return;
    try {
      var AudioEngine = window.AudioContext || window.webkitAudioContext;
      if (!AudioEngine) return;
      if (!audioContext) {
        audioContext = new AudioEngine();
        audioMaster = audioContext.createGain();
        audioMaster.gain.value = 0.35;
        audioMaster.connect(audioContext.destination);
        audioDrone = audioContext.createGain();
        audioDrone.gain.value = 0;
        audioDrone.connect(audioMaster);
        [55, 82.41, 110.15].forEach(function (frequency) {
          var osc = audioContext.createOscillator();
          osc.frequency.value = frequency;
          osc.connect(audioDrone);
          osc.start();
        });
      }
      audioContext.resume().catch(function () {});
      audioMaster.gain.setTargetAtTime(0.35, audioContext.currentTime, 0.03);
      audioDrone.gain.setTargetAtTime(document.hidden ? 0 : 0.018, audioContext.currentTime, 0.8);
    } catch (e) {}
  }

  function playTone(frequency, duration, volume, delay, endFrequency) {
    if (!enabled || !audioContext || audioContext.state !== 'running') return;
    try {
      var start = audioContext.currentTime + (delay || 0);
      var osc = audioContext.createOscillator();
      var env = audioContext.createGain();
      osc.frequency.setValueAtTime(frequency, start);
      if (endFrequency) osc.frequency.exponentialRampToValueAtTime(endFrequency, start + duration);
      env.gain.setValueAtTime(0, start);
      env.gain.linearRampToValueAtTime(volume, start + 0.008);
      env.gain.exponentialRampToValueAtTime(0.0001, start + duration);
      osc.connect(env);
      env.connect(audioMaster);
      osc.start(start);
      osc.stop(start + duration + 0.02);
      osc.onended = function () { osc.disconnect(); env.disconnect(); };
    } catch (e) {}
  }

  window.triggerSnapSound = function () {
    [130.81, 196.00, 261.63, 392.00, 523.25].forEach(function (f, i) {
      playTone(f, 2.5, 0.2 / (i + 1), i * 0.08);
    });
  };

  labelSound();
  if (toggle) {
    toggle.addEventListener('click', function (event) {
      event.stopImmediatePropagation();
      enabled = !enabled;
      try { localStorage.setItem('losthalf_audio', String(enabled)); } catch (e) {}
      if (ambient) ambient.muted = true;
      if (enabled) startAudio();
      else if (audioContext && audioMaster) audioMaster.gain.setTargetAtTime(0, audioContext.currentTime, 0.025);
      labelSound();
    }, true);
  }
  document.addEventListener('click', function (event) {
    if (!enabled) return;
    startAudio();
    if (event.target.closest('button.chip, .dock-dot, #status-filter button, .gauntlet-socket')) {
      playTone(1800, 0.035, 0.06, 0, 800);
    }
  }, true);
  document.addEventListener('keydown', function () { if (enabled) startAudio(); });
  document.addEventListener('visibilitychange', function () {
    if (document.hidden && audioContext) audioContext.suspend().catch(function () {});
    else if (enabled) startAudio();
  });
})();

/* ==========================================================================
   ARENA CONTROLLER & TACTICAL FLAG SUBMISSION MODAL
   ========================================================================== */
(function () {
  'use strict';

  var modal = document.getElementById('flag-drawer');
  var grid = document.getElementById('challenge-grid');
  var stage = document.getElementById('gauntlet-stage') || document.getElementById('stone-panel');
  if (!modal && !grid && !stage) return;

  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var csrf = csrfMeta ? csrfMeta.content : '';
  var category = 'all', status = 'all', difficulty = 'all';
  var motion = window.matchMedia('(prefers-reduced-motion: reduce)');

  function scrollToNode(node) {
    if (!node) return;
    node.scrollIntoView({ behavior: motion.matches ? 'instant' : 'smooth', block: 'start' });
  }

  /* ---------- Arena Filter Engine ---------- */
  function applyArenaFilters() {
    var searchInput = document.getElementById('challenge-search');
    var query = searchInput ? searchInput.value.trim().toLowerCase() : '';
    var sortSelect = document.getElementById('challenge-sort');
    var sort = sortSelect ? sortSelect.value : 'asc';
    var totalVisible = 0;

    var pods = Array.from(document.querySelectorAll('.sector-pod'));

    pods.forEach(function (pod) {
      var podCat = pod.dataset.category;
      var podStone = pod.dataset.stone;
      var matchCat = (category === 'all' || podCat === category || podStone === category);

      if (!matchCat) {
        pod.hidden = true;
        return;
      }

      var hasNotice = pod.querySelector('.sector-lock-placeholder, .sector-scheduled-placeholder');
      var hasAltar = pod.querySelector('.vormir-covenant-pod');

      if (hasNotice) {
        pod.hidden = !matchCat;
        return;
      }

      var cards = Array.from(pod.querySelectorAll('.challenge-card-item, .card'));
      var gridEl = pod.querySelector('.sector-pod-grid') || pod;

      // Sort cards within sector pod
      cards.sort(function (a, b) {
        if (sort === 'title') {
          return (a.dataset.title || '').localeCompare(b.dataset.title || '');
        }
        var ptsA = Number(a.dataset.points) || 0;
        var ptsB = Number(b.dataset.points) || 0;
        return (ptsA - ptsB) * (sort === 'desc' ? -1 : 1);
      });

      var visibleInPod = 0;
      cards.forEach(function (card) {
        var isSolved = card.dataset.solved === '1' || card.classList.contains('solved');
        var matchStatus = (status === 'all' || (isSolved === (status === 'solved')));
        var cardDiff = (card.dataset.difficulty || '').toLowerCase();
        var matchDiff = (difficulty === 'all' || cardDiff === difficulty);

        var descEl = card.querySelector('.desc, .card-desc-snippet');
        var searchHaystack = [
          card.dataset.title || '',
          card.dataset.category || '',
          card.dataset.domain || '',
          card.dataset.difficulty || '',
          descEl ? descEl.textContent : ''
        ].join(' ').toLowerCase();

        var matchQuery = !query || searchHaystack.includes(query);
        var isVisible = matchStatus && matchDiff && matchQuery;

        card.hidden = !isVisible;
        if (isVisible) {
          visibleInPod++;
          totalVisible++;
        }
        if (gridEl) gridEl.appendChild(card);
      });

      if (hasAltar && visibleInPod === 0 && !query && status === 'all' && difficulty === 'all') {
        pod.hidden = !matchCat;
      } else {
        pod.hidden = (visibleInPod === 0);
      }
    });

    var countLabel = document.getElementById('visible-count');
    if (countLabel) {
      countLabel.textContent = totalVisible + ' TARGET' + (totalVisible !== 1 ? 'S' : '') + ' AVAILABLE';
    }

    var anyPodVisible = pods.some(function (p) { return !p.hidden; });
    var emptyNotice = document.getElementById('filter-empty');
    if (emptyNotice) {
      emptyNotice.hidden = (totalVisible > 0 || anyPodVisible);
    }
  }

  function chooseCategory(cat, displayName) {
    category = cat;

    // Update active sector in sidebar
    document.querySelectorAll('.sector-card').forEach(function (btn) {
      var active = (cat === 'all' && btn.classList.contains('sector-card-all')) ||
                   (btn.dataset.cat === cat || btn.dataset.stone === cat);
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', String(active));
    });

    // Update active tab in sector-tabs-nav
    document.querySelectorAll('.sector-tab-pill').forEach(function (btn) {
      var active = (cat === 'all' && btn.dataset.cat === 'all') ||
                   (btn.dataset.cat === cat || btn.dataset.stone === cat);
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', String(active));
    });

    // Update active sector header label
    var labelEl = document.getElementById('active-sector-label');
    if (labelEl) {
      labelEl.textContent = (cat === 'all' ? 'ALL SECTORS' : (displayName || cat)).toUpperCase();
    }

    applyArenaFilters();

    if (cat !== 'all') {
      var targetPod = document.querySelector('.sector-pod[data-category="' + cat + '"], .sector-pod[data-stone="' + cat + '"]');
      if (targetPod) scrollToNode(targetPod);
    }
  }

  // Sidebar sector filtering
  document.querySelectorAll('.sector-card').forEach(function (card) {
    card.addEventListener('click', function () {
      var cat = card.dataset.cat || 'all';
      var dname = card.querySelector('.sector-name') ? card.querySelector('.sector-name').textContent : cat;
      chooseCategory(cat, dname);
    });
  });

  // Sector tab pills
  document.querySelectorAll('.sector-tab-pill').forEach(function (pill) {
    pill.addEventListener('click', function () {
      var cat = pill.dataset.cat || 'all';
      var dname = pill.textContent.trim();
      chooseCategory(cat, dname);
    });
  });

  // Search input
  var searchInput = document.getElementById('challenge-search');
  if (searchInput) searchInput.addEventListener('input', applyArenaFilters);

  // Sort dropdown
  var sortSelect = document.getElementById('challenge-sort');
  if (sortSelect) sortSelect.addEventListener('change', applyArenaFilters);

  // Status segmented filter
  var statusGroup = document.getElementById('status-filter');
  if (statusGroup) {
    statusGroup.addEventListener('click', function (e) {
      var button = e.target.closest('[data-status-filter]');
      if (!button) return;
      status = button.dataset.statusFilter;
      statusGroup.querySelectorAll('button').forEach(function (b) {
        var active = b === button;
        b.classList.toggle('is-active', active);
        b.setAttribute('aria-pressed', String(active));
      });
      applyArenaFilters();
    });
  }

  // Difficulty segmented filter
  var diffGroup = document.getElementById('diff-filter');
  if (diffGroup) {
    diffGroup.addEventListener('click', function (e) {
      var button = e.target.closest('[data-diff]');
      if (!button) return;
      difficulty = button.dataset.diff;
      diffGroup.querySelectorAll('button').forEach(function (b) {
        var active = b === button;
        b.classList.toggle('is-active', active);
        b.setAttribute('aria-pressed', String(active));
      });
      applyArenaFilters();
    });
  }

  /* ---------- Gauntlet Socket Inspection & Mounts ---------- */
  function inspectSocket(socket) {
    var label = socket.dataset.domain + ' · ' + socket.dataset.solved + '/' + socket.dataset.required + ' solved · Status: ' + socket.dataset.mountTime;
    var titleEl = socket.querySelector('title');
    if (titleEl) titleEl.textContent = label;
    var insp = document.getElementById('socket-inspection');
    if (insp) insp.textContent = label;
  }

  async function loadMount(socket) {
    if (!socket.classList.contains('is-earned')) return;
    try {
      var response = await fetch('/api/stones/' + encodeURIComponent(socket.dataset.stone) + '/solves');
      if (!response.ok) return;
      var data = await response.json();
      var milestone = data.solved_challenges[Number(socket.dataset.required) - 1];
      if (milestone) {
        socket.dataset.mountTime = new Date(milestone.solved_at + 'Z').toLocaleString(undefined, { timeZone: 'UTC' }) + ' UTC';
      }
      var label = socket.dataset.domain + ' · ' + socket.dataset.solved + '/' + socket.dataset.required + ' solved · Mounted: ' + socket.dataset.mountTime;
      var titleEl = socket.querySelector('title');
      if (titleEl) titleEl.textContent = label;
    } catch (e) {}
  }

  document.querySelectorAll('.gauntlet-socket').forEach(function (socket) {
    socket.addEventListener('mouseenter', function () { inspectSocket(socket); });
    socket.addEventListener('focus', function () { inspectSocket(socket); });
    socket.addEventListener('click', function () {
      chooseCategory(socket.dataset.cat, socket.dataset.domain);
      var isEarned = socket.classList.contains('is-earned');
      if (!isEarned) {
        var inspection = document.getElementById('socket-inspection');
        if (inspection) {
          inspection.textContent = socket.dataset.domain + ' is locked. Solve ' + socket.dataset.required + ' challenges in ' + socket.dataset.cat + ' to mount this stone!';
        }
      }
    });
    socket.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        chooseCategory(socket.dataset.cat, socket.dataset.domain);
      }
    });
    loadMount(socket);
  });

  // UTC Clock
  function updateClock() {
    var clockEl = document.getElementById('event-clock');
    if (clockEl) {
      clockEl.textContent = new Date().toISOString().slice(11, 19) + ' UTC';
    }
  }
  updateClock();
  setInterval(updateClock, 1000);

  /* ==========================================================================
     LOST HALF // 3D Stone Motion Graphics & Knuckle Mount Engine (Optimized)
     ========================================================================== */
  var STONE_META = {
    power:   { name: 'Power',   color: '#a855f7', rgb: '168, 85, 247', cat: 'Power Stone' },
    space:   { name: 'Space',   color: '#3b82f6', rgb: '59, 130, 246',  cat: 'Space Stone' },
    reality: { name: 'Reality', color: '#ef4444', rgb: '239, 68, 68',   cat: 'Reality Stone' },
    soul:    { name: 'Soul',    color: '#f97316', rgb: '249, 115, 22',  cat: 'Soul Stone' },
    mind:    { name: 'Mind',    color: '#eab308', rgb: '234, 179, 8',   cat: 'Mind Stone' },
    time:    { name: 'Time',    color: '#22c55e', rgb: '34, 197, 94',   cat: 'Time Stone' }
  };

  /* ==========================================================================
     LOST HALF // Socket Feedback & State Synchronization
     ========================================================================== */
  function playImpactSound() {
    if (typeof playTone !== 'function') return;
    playTone(65, 0.45, 0.45, 0, 24); // Sub-bass punch
    playTone(1046.5, 0.35, 0.2, 0.02, 1318.5); // High crystal ping
    [523.25, 659.25, 783.99, 1046.50].forEach(function (f, i) {
      playTone(f, 0.45, 0.15 / (i + 1), i * 0.06);
    });
  }

  function triggerSocketLockPop(stoneKey) {
    if (!stoneKey) return;
    var socket = document.getElementById('stone-' + stoneKey);
    var meta = STONE_META[stoneKey] || { color: '#d4af37' };

    // 1. Audio impact
    playImpactSound();

    // 2. Socket mount flash
    if (socket) {
      socket.classList.remove('socket-just-locked');
      socket.classList.remove('socket-mount-flash');
      void socket.offsetWidth; // Trigger reflow
      socket.classList.add('socket-just-locked');
      socket.classList.add('socket-mount-flash');
      setTimeout(function () {
        if (socket) {
          socket.classList.remove('socket-just-locked');
          socket.classList.remove('socket-mount-flash');
        }
      }, 650);
    }

    // 3. Sync procedural plasma arcs
    if (window.LOSTHALF_GAUNTLET && window.LOSTHALF_GAUNTLET.sync) {
      window.LOSTHALF_GAUNTLET.sync();
    }
  }

  window.LOSTHALF_FLIGHT = {
    launch: function () {},
    cancel: function () {},
    lockPop: triggerSocketLockPop
  };

  /* ---------- Gauntlet State Synchronization ---------- */
  function renderStones(payload, sourceElement) {
    if (!payload || !payload.stones) return;

    var collected = payload.stones_collected || 0;
    payload.stones.forEach(function (stone) {
      var socket = document.getElementById('stone-' + stone.key);
      if (socket) {
        var wasEarned = socket.classList.contains('is-earned');
        socket.classList.toggle('is-earned', !!stone.unlocked);
        socket.classList.toggle('is-sacrificed', !!stone.is_sacrificed);
        socket.dataset.solved = stone.solved;
        socket.dataset.required = stone.required;
        var progressCircle = socket.querySelector('.socket-progress');
        if (progressCircle) {
          progressCircle.setAttribute('stroke-dashoffset', 100 - (stone.required ? Math.min(stone.solved / stone.required, 1) * 100 : 0));
        }
        if (!wasEarned && stone.unlocked) {
          triggerSocketLockPop(stone.key);
        }
        loadMount(socket);
      }

      // Update laser conduits
      document.querySelectorAll('[data-conduit="' + stone.key + '"]').forEach(function (node) {
        node.classList.toggle('is-earned', !!stone.unlocked);
        node.classList.toggle('is-sacrificed', !!stone.is_sacrificed);
      });

      // Update sidebar sector cards
      var sectorBtn = document.querySelector('.sector-card[data-stone="' + stone.key + '"]');
      if (sectorBtn) {
        sectorBtn.classList.toggle('is-secured', !!stone.unlocked);
        var pill = sectorBtn.querySelector('.sector-state-pill');
        if (pill) {
          if (stone.unlocked) {
            pill.innerHTML = '<svg viewBox="0 0 16 16" width="11" height="11" fill="currentColor"><path d="M12.736 3.97a.733.733 0 0 1 1.047 0c.286.289.29.756.01 1.05L7.88 12.01a.733.733 0 0 1-1.065.02L3.217 8.384a.757.757 0 0 1 0-1.06.733.733 0 0 1 1.047 0l3.052 3.093 5.4-6.425a.247.247 0 0 1 .02-.022z"/></svg> SECURED';
          } else {
            pill.textContent = stone.solved + ' / ' + stone.required;
          }
        }
        var fill = sectorBtn.querySelector('.sector-progress-fill');
        if (fill) {
          var pct = stone.required ? Math.min(stone.solved / stone.required, 1) * 100 : 0;
          fill.style.width = pct + '%';
        }
      }
    });

    var countEl = document.getElementById('stones-count');
    if (countEl) countEl.textContent = collected;

    var ratioEl = document.getElementById('snap-stones-ratio');
    if (ratioEl) ratioEl.textContent = collected;

    var neededEl = document.getElementById('snap-stones-needed');
    if (neededEl) neededEl.textContent = Math.max(0, 6 - collected) + ' NEEDED';

    var syncPips = document.querySelectorAll('.sync-pips .sync-pip');
    payload.stones.forEach(function (s, idx) {
      if (syncPips[idx]) {
        syncPips[idx].classList.toggle('is-active', !!s.unlocked);
      }
    });

    // Snap Pedestal State
    var isReady = !!payload.stones_complete;
    var snapBtn = document.getElementById('snap-btn');
    var snapPill = document.querySelector('.snap-status-pill');
    var deficitMetric = document.querySelector('.snap-status-metrics');

    if (snapBtn) {
      if (isReady) {
        snapBtn.style.display = '';
        var snapZone = document.getElementById('snap-zone');
        if (snapZone) snapZone.classList.remove('is-compact');
      }
      snapBtn.disabled = !isReady;
      snapBtn.classList.toggle('is-ready', isReady);
      var contentSpan = snapBtn.querySelector('.snap-btn-content');
      if (contentSpan) {
        var isAlreadySnapped = (hero && hero.classList.contains('is-snapped')) || (contentSpan.textContent.indexOf('REPLAY') !== -1);
        if (isReady) {
          contentSpan.innerHTML = '<svg class="snap-btn-icon" viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M7 2v11h3v9l7-12h-4l4-8z"/></svg><strong>' + (isAlreadySnapped ? 'REPLAY THE SNAP' : 'EXECUTE THE SNAP') + '</strong>';
        } else {
          contentSpan.innerHTML = '<svg class="snap-btn-icon" viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1-.9-2-2-2zm-6 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2zm3.1-9H8.9V6c0-1.71 1.39-3.1 3.1-3.1 1.71 0 3.1 1.39 3.1 3.1v2z"/></svg><span>MOUNT ALL 6 STONES TO SNAP</span>';
        }
      }
    }

    if (isReady && hero) {
      hero.classList.add('is-complete');
    }

    if (snapPill) {
      snapPill.classList.toggle('is-armed', isReady);
      snapPill.classList.toggle('is-standby', !isReady);
      var txt = snapPill.querySelector('.status-indicator-text');
      if (txt) {
        txt.textContent = isReady ? 'RESTORATION SEQUENCE ARMED' : 'SNAP RESTRICTED // 6 STONES REQUIRED';
      }
    }

    if (deficitMetric) {
      var remaining = Math.max(0, 6 - collected);
      deficitMetric.innerHTML = '<span class="mounted-metric"><strong>' + collected + '</strong>/6 Sockets Synchronized</span> ' +
        (isReady ? '<span class="ready-badge">QUANTUM MATRIX READY</span>' : '<span class="deficit-metric">' + remaining + ' Stone' + (remaining !== 1 ? 's' : '') + ' Needed</span>');
    }

    var sacTag = document.getElementById('sacrificial-telemetry-tag');
    var sacStone = payload.sacrificed_stone || (payload.stones ? (payload.stones.find(function (s) { return s.is_sacrificed; }) || {}).key : null);
    if (sacTag) {
      if (payload.has_active_sacrifice || (payload.stones && payload.stones.some(function (s) { return s.is_sacrificed; }))) {
        sacTag.hidden = false;
        sacTag.innerHTML = '<span class="sacrificed-pip" aria-hidden="true"></span>' + (sacStone ? sacStone.toUpperCase() : 'STONE') + ' IN ABYSS';
      } else {
        sacTag.hidden = true;
      }
    }

    if (window.LOSTHALF_GAUNTLET && window.LOSTHALF_GAUNTLET.sync) {
      window.LOSTHALF_GAUNTLET.sync(payload);
    }
  }

  /* ---------- Quantum Snap Cinematic Sequence (1080p Hulk Snap) ---------- */
  var snapBtn = document.getElementById('snap-btn');
  var snapModal = document.getElementById('snap-cinematic-modal');
  var snapCloseBtn = document.getElementById('snap-modal-close');
  var snapReplayBtn = document.getElementById('snap-replay-btn');
  var hulkViewport = document.getElementById('hulk-snap-viewport');
  var hulkVideo = document.getElementById('hulk-snap-video');
  var hulkSkip = document.getElementById('hulk-snap-skip');
  var blastOverlay = document.getElementById('snap-whiteout-blast');
  var flashCurtain = document.getElementById('snap-flash-curtain');

  // Smart Background Snap Video Prefetch (during browser idle)
  if (hulkVideo) {
    var prefetchVideo = function() {
      try {
        if (hulkVideo.preload !== 'auto') {
          hulkVideo.preload = 'auto';
        }
      } catch (e) {}
    };
    if (window.requestIdleCallback) {
      window.requestIdleCallback(prefetchVideo, { timeout: 4000 });
    } else {
      setTimeout(prefetchVideo, 2500);
    }
  }

  /* ---------- Quantum Snap Confetti Engine ---------- */
  var confettiReqId = null;
  function startSnapCelebration() {
    var canvas = document.getElementById('snap-confetti-canvas');
    if (!canvas) return;
    var ctx = canvas.getContext('2d', { willReadFrequently: false, alpha: true });
    if (!ctx) return;

    var w = (canvas.width = window.innerWidth);
    var h = (canvas.height = window.innerHeight);

    var colors = [
      '#ffd700', '#f59e0b', '#3b82f6', '#a855f7',
      '#ef4444', '#22c55e', '#ec4899', '#38bdf8'
    ];

    var particles = [];
    var count = 90;

    for (var i = 0; i < count; i++) {
      particles.push({
        x: Math.random() * w,
        y: Math.random() * h - h * 0.8,
        r: Math.random() * 6 + 4,
        d: Math.random() * count,
        color: colors[Math.floor(Math.random() * colors.length)],
        tilt: Math.floor(Math.random() * 10) - 10,
        tiltAngleInc: Math.random() * 0.07 + 0.05,
        tiltAngle: 0,
        speed: Math.random() * 2.5 + 1.8,
        shape: Math.random() > 0.5 ? 'rect' : 'circle'
      });
    }

    var angle = 0;
    function draw() {
      ctx.clearRect(0, 0, w, h);
      angle += 0.01;

      for (var i = 0; i < particles.length; i++) {
        var p = particles[i];
        p.tiltAngle += p.tiltAngleInc;
        p.y += (Math.cos(angle + p.d) + 1 + p.speed) * 0.8;
        p.x += Math.sin(angle) * 1.5;
        p.tilt = Math.sin(p.tiltAngle) * 15;

        ctx.beginPath();
        ctx.fillStyle = p.color;

        if (p.shape === 'rect') {
          ctx.fillRect(p.x, p.y, p.r * 1.6, p.r * 0.8);
        } else {
          ctx.arc(p.x, p.y, p.r * 0.6, 0, Math.PI * 2, false);
          ctx.fill();
        }

        if (p.y > h + 20) {
          p.x = Math.random() * w;
          p.y = -20;
          p.tilt = Math.floor(Math.random() * 10) - 10;
        }
      }

      confettiReqId = requestAnimationFrame(draw);
    }

    if (confettiReqId) cancelAnimationFrame(confettiReqId);
    confettiReqId = requestAnimationFrame(draw);

    // Randomize surrounding scattered victory memes
    var scatterMemes = document.querySelectorAll('.snap-scatter-meme');
    scatterMemes.forEach(function(el) {
      var baseRot = parseFloat(getComputedStyle(el).getPropertyValue('--base-rot')) || 0;
      var jRot = (Math.random() - 0.5) * 8;
      var jX = (Math.random() - 0.5) * 16;
      var jY = (Math.random() - 0.5) * 16;
      el.style.transform = 'translate(' + jX + 'px, ' + jY + 'px) rotate(' + (baseRot + jRot) + 'deg)';
    });
  }

  function stopSnapCelebration() {
    if (confettiReqId) {
      cancelAnimationFrame(confettiReqId);
      confettiReqId = null;
    }
    var canvas = document.getElementById('snap-confetti-canvas');
    if (canvas) {
      var ctx = canvas.getContext('2d');
      if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
  }

  function startSnapCinematic(snappedAt) {
    var gauntletStage = document.getElementById('gauntlet-stage');
    if (gauntletStage) {
      gauntletStage.classList.add('is-levitating');
    }

    if (!hulkViewport || !hulkVideo) {
      if (snapModal) {
        snapModal.hidden = false;
        startSnapCelebration();
        var timeEl = document.getElementById('snap-timestamp');
        if (timeEl && snappedAt) timeEl.textContent = new Date(snappedAt + 'Z').toLocaleTimeString();
      }
      return;
    }

    // 1. Immediately reset blast overlay and transition curtain so replay begins clear
    if (blastOverlay) {
      blastOverlay.className = 'snap-whiteout-blast';
    }
    if (flashCurtain) {
      flashCurtain.className = 'snap-flash-curtain is-intro';
    }

    // Prepare viewport
    hulkViewport.hidden = false;
    requestAnimationFrame(function () {
      hulkViewport.classList.add('is-active');
    });

    var snapBlasted = false;
    var cinematicEnded = false;
    var playbackStarted = false;

    // Reset video position and prepare clean playback
    try {
      hulkVideo.pause();
      hulkVideo.currentTime = 0;
    } catch (e) {}

    function startVideoPlayback() {
      try {
        var p = hulkVideo.play();
        if (p !== undefined) {
          p.then(function () {
            // Dissolve intro curtain smoothly once video frame starts
            setTimeout(function () {
              if (flashCurtain && flashCurtain.classList.contains('is-intro')) {
                flashCurtain.className = 'snap-flash-curtain';
              }
            }, 250);
          }).catch(function () {
            // Fallback if browser requires user interaction for unmuted
            hulkVideo.muted = false;
            hulkVideo.play().catch(function() {});
            if (flashCurtain) flashCurtain.className = 'snap-flash-curtain';
          });
        }
      } catch (e) {
        console.warn('Hulk video playback exception:', e);
        if (flashCurtain) flashCurtain.className = 'snap-flash-curtain';
      }
    }

    // Wait until video has verified reset to beginning before starting playback
    if (hulkVideo.currentTime <= 0.1) {
      startVideoPlayback();
    } else {
      var onSeeked = function () {
        hulkVideo.removeEventListener('seeked', onSeeked);
        startVideoPlayback();
      };
      hulkVideo.addEventListener('seeked', onSeeked, { once: true });
      setTimeout(function () {
        hulkVideo.removeEventListener('seeked', onSeeked);
        startVideoPlayback();
      }, 200);
    }

    function onTimeUpdate() {
      // Guard against stale timestamp from previous playback
      if (hulkVideo.currentTime < 1.0) {
        playbackStarted = true;
      }
      if (!playbackStarted) return;

      // In the authentic 1080p cut: Hulk puts on Gauntlet & stones ignite (0-4.5s),
      // Hulk endures agony and raises hand (4.5-9.8s), and SNAPS fingers at second 9.85-10.2s
      if (hulkVideo.currentTime >= 9.85 && !snapBlasted) {
        snapBlasted = true;
        if (flashCurtain) {
          flashCurtain.className = 'snap-flash-curtain is-blasting';
        }
        if (blastOverlay) {
          blastOverlay.className = 'snap-whiteout-blast is-blasting';
        }
        document.body.classList.add('screen-rumble-snap');
        setTimeout(function () {
          document.body.classList.remove('screen-rumble-snap');
        }, 900);
        if (typeof window.triggerSnapSound === 'function') {
          window.triggerSnapSound();
        }
      }

      // Seamless bridge to victory debrief modal as video concludes in whiteout flash
      if (hulkVideo.currentTime >= 10.75 && !cinematicEnded) {
        finishCinematic();
      }
    }

    function finishCinematic() {
      if (cinematicEnded) return;
      cinematicEnded = true;

      hulkVideo.removeEventListener('timeupdate', onTimeUpdate);
      hulkVideo.removeEventListener('ended', finishCinematic);
      document.removeEventListener('keydown', onKeyDown);

      // Keep screen in pure white blast while switching views
      if (flashCurtain) {
        flashCurtain.className = 'snap-flash-curtain is-blasting';
      }

      try { hulkVideo.pause(); } catch (e) {}
      hulkViewport.classList.remove('is-active');
      hulkViewport.hidden = true;

      // Reset blast overlay so future replays start clean
      if (blastOverlay) {
        blastOverlay.className = 'snap-whiteout-blast';
      }

      if (gauntletStage) {
        gauntletStage.classList.remove('is-levitating');
        gauntletStage.classList.remove('snap-charging');
      }

      // Gauntlet state on page is complete and snapped
      var heroPod = document.getElementById('stone-panel');
      if (heroPod) {
        heroPod.classList.add('is-complete');
        heroPod.classList.add('is-snapped');
      }
      if (window.LOSTHALF_GAUNTLET && window.LOSTHALF_GAUNTLET.sync) {
        window.LOSTHALF_GAUNTLET.sync();
      }

      // Re-enable snap trigger button on challenges page for replay
      var mainSnapBtn = document.getElementById('snap-btn');
      if (mainSnapBtn) {
        mainSnapBtn.disabled = false;
        var btnContent = mainSnapBtn.querySelector('.snap-btn-content');
        if (btnContent) {
          btnContent.innerHTML = '<svg class="snap-btn-icon" viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M7 2v11h3v9l7-12h-4l4-8z"/></svg><strong>REPLAY THE SNAP</strong>';
        }
      }

      // Display clean Stark OS victory debrief modal beneath whiteout
      if (snapModal) {
        snapModal.hidden = false;
        startSnapCelebration();
        var timeEl = document.getElementById('snap-timestamp');
        if (timeEl && snappedAt) {
          timeEl.textContent = new Date(snappedAt + 'Z').toLocaleTimeString();
        }
      }

      // Dissolve the whiteout bloom over 850ms revealing the debrief modal seamlessly
      setTimeout(function () {
        if (flashCurtain) {
          flashCurtain.className = 'snap-flash-curtain is-dissipating';
          setTimeout(function () {
            flashCurtain.className = 'snap-flash-curtain';
          }, 900);
        }
      }, 120);

      if (typeof window.triggerSnapSound === 'function') {
        window.triggerSnapSound();
      }
    }

    function onKeyDown(e) {
      if (e.key === 'Escape') {
        if (blastOverlay) blastOverlay.className = 'snap-whiteout-blast';
        finishCinematic();
      }
    }

    hulkVideo.addEventListener('timeupdate', onTimeUpdate);
    hulkVideo.addEventListener('ended', finishCinematic);
    document.addEventListener('keydown', onKeyDown);

    if (hulkSkip) {
      hulkSkip.onclick = function () {
        if (blastOverlay) blastOverlay.className = 'snap-whiteout-blast';
        finishCinematic();
      };
    }
  }

  if (snapBtn) {
    snapBtn.addEventListener('click', async function () {
      if (snapBtn.disabled) return;
      snapBtn.disabled = true;
      var feedbackEl = document.getElementById('snap-feedback');
      if (feedbackEl) feedbackEl.textContent = 'QUANTUM RESTORATION INITIALIZED // CHANNELING 6 STONES…';

      // 1. Trigger charging surge and levitation on gauntlet stage
      var gauntletStage = document.getElementById('gauntlet-stage');
      if (gauntletStage) {
        gauntletStage.classList.add('is-levitating');
        gauntletStage.classList.add('snap-charging');
      }

      // 2. Audible quantum surge sound
      if (typeof window.triggerSnapSound === 'function') {
        window.triggerSnapSound();
      }

      // Reset blast overlay
      if (blastOverlay) blastOverlay.className = 'snap-whiteout-blast';

      try {
        var response = await fetch('/api/snap', {
          method: 'POST',
          headers: { 'X-CSRFToken': csrf, 'Content-Type': 'application/json' },
          body: '{}'
        });
        var data = await response.json();
        if (!response.ok) throw new Error(data.message || 'Quantum Snap unavailable.');

        if (feedbackEl) feedbackEl.textContent = 'RESTORED. TIMELINE SYNCHRONIZED.';

        // 3. Smooth curtain transition into authentic 1080p movie snap
        if (flashCurtain) {
          flashCurtain.className = 'snap-flash-curtain is-intro';
        }

        setTimeout(function () {
          startSnapCinematic(data.snapped_at);
        }, 150);

      } catch (err) {
        if (feedbackEl) feedbackEl.textContent = err.message;
        snapBtn.disabled = false;
        if (gauntletStage) {
          gauntletStage.classList.remove('is-levitating');
          gauntletStage.classList.remove('snap-charging');
        }
        if (flashCurtain) {
          flashCurtain.className = 'snap-flash-curtain';
        }
      }
    });
  }

  if (snapReplayBtn) {
    snapReplayBtn.addEventListener('click', function () {
      if (snapModal) snapModal.hidden = true;
      stopSnapCelebration();
      if (blastOverlay) blastOverlay.className = 'snap-whiteout-blast';
      if (flashCurtain) flashCurtain.className = 'snap-flash-curtain is-intro';
      startSnapCinematic(new Date().toISOString());
    });
  }

  if (snapCloseBtn && snapModal) {
    snapCloseBtn.addEventListener('click', function () {
      snapModal.hidden = true;
      stopSnapCelebration();
      if (blastOverlay) blastOverlay.className = 'snap-whiteout-blast';
      if (flashCurtain) flashCurtain.className = 'snap-flash-curtain';
    });
  }

  /* ---------- Tactical Centered Modal & Flag Submission ---------- */
  if (!modal) return;

  var el = {
    title: document.getElementById('m-title'),
    sectorTag: document.getElementById('m-sector-tag'),
    domain: document.getElementById('m-domain'),
    diff: document.getElementById('m-diff'),
    meta: document.getElementById('m-meta'),
    status: document.getElementById('m-status'),
    schedule: document.getElementById('m-schedule'),
    desc: document.getElementById('m-desc'),
    hints: document.getElementById('m-hints'),
    hintList: document.getElementById('m-hint-list'),
    hintsStatus: document.getElementById('m-hints-status'),
    hintsEmpty: document.getElementById('m-hints-empty'),
    resources: document.getElementById('m-resources'),
    link: document.getElementById('m-link'),
    file: document.getElementById('m-file'),
    filename: document.getElementById('m-filename'),
    filemeta: document.getElementById('m-filemeta'),
    flag: document.getElementById('drawer-flag-input'),
    paste: document.getElementById('drawer-paste-btn'),
    send: document.getElementById('drawer-submit-btn'),
    result: document.getElementById('drawer-result-msg'),
    close: document.getElementById('drawer-close')
  };

  var current = null;
  var lastFocusedElement = null;
  var requestPending = false;

  function setResult(kind, text) {
    if (!el.result) return;
    el.result.className = 'submit-result-banner mono';
    if (kind) el.result.classList.add('is-' + kind);
    el.result.innerHTML = text || '';
    el.result.style.display = text ? 'block' : 'none';
  }

  function formatDescription(text) {
    if (!el.desc) return;
    el.desc.replaceChildren();
    (text || '').split(/(```[\s\S]*?```|`[^`\n]+`)/g).forEach(function (part) {
      if (part.startsWith('```')) {
        var pre = document.createElement('pre');
        var code = document.createElement('code');
        code.textContent = part.slice(3, -3);
        pre.appendChild(code);
        el.desc.appendChild(pre);
      } else if (part.startsWith('`')) {
        var inlineCode = document.createElement('code');
        inlineCode.textContent = part.slice(1, -1);
        el.desc.appendChild(inlineCode);
      } else {
        el.desc.appendChild(document.createTextNode(part));
      }
    });
  }

  function populateHints(card) {
    if (!el.hints || !el.hintList) return;
    var hints = [];
    try {
      hints = JSON.parse(card.dataset.hints || '[]');
    } catch (err) {
      hints = [];
    }
    if (!Array.isArray(hints)) hints = [];
    hints = hints.map(function (hint) {
      return String(hint).trim();
    }).filter(function (hint) {
      return hint.length > 0;
    });

    el.hintList.textContent = '';
    if (hints.length > 0) {
      if (el.hintsStatus) el.hintsStatus.textContent = hints.length + (hints.length === 1 ? ' Hint Available' : ' Hints Available');
      if (el.hintsEmpty) el.hintsEmpty.hidden = true;
      el.hintList.hidden = false;

      hints.forEach(function (text, i) {
        var item = document.createElement('div');
        item.className = 'hint-accordion-item';

        var trigger = document.createElement('button');
        trigger.type = 'button';
        trigger.className = 'hint-trigger-btn';
        trigger.setAttribute('aria-expanded', 'false');
        trigger.innerHTML = '<span>Hint ' + (i + 1) + '</span><span class="hint-arrow">▶</span>';

        var body = document.createElement('div');
        body.className = 'hint-body';
        body.hidden = true;
        body.textContent = text;

        trigger.addEventListener('click', function () {
          var isHidden = body.hidden;
          body.hidden = !isHidden;
          trigger.setAttribute('aria-expanded', String(!isHidden));
          trigger.querySelector('.hint-arrow').textContent = isHidden ? '▼' : '▶';
        });

        item.appendChild(trigger);
        item.appendChild(body);
        el.hintList.appendChild(item);
      });
    } else {
      if (el.hintsStatus) el.hintsStatus.textContent = 'None required';
      if (el.hintsEmpty) el.hintsEmpty.hidden = false;
      el.hintList.hidden = true;
    }
  }

  function openCard(card) {
    if (requestPending) return;
    if (card.dataset.vormirLocked === '1') {
      var pod = document.getElementById('vormir-covenant-pod');
      if (pod) {
        pod.scrollIntoView({ behavior: 'smooth', block: 'center' });
        pod.classList.add('pulse-highlight');
        setTimeout(function () { pod.classList.remove('pulse-highlight'); }, 2000);
      }
      return;
    }

    current = card;
    lastFocusedElement = document.activeElement;
    var solved = card.dataset.solved === '1' || card.classList.contains('solved');
    var viewState = card.dataset.state || 'live';
    var actualState = card.dataset.scheduleState || viewState;
    var locked = viewState === 'scheduled' || viewState === 'ended';
    var teamRequired = card.dataset.teamRequired === '1';

    if (el.title) el.title.textContent = card.dataset.title;
    if (el.sectorTag) el.sectorTag.textContent = (card.dataset.stone ? card.dataset.stone.toUpperCase() + ' STONE' : 'CHALLENGE');
    if (el.domain) el.domain.textContent = '';
    if (el.diff) el.diff.textContent = '';
    if (el.meta) el.meta.textContent = '+' + card.dataset.points + ' PTS';

    formatDescription(card.querySelector('.desc') ? card.querySelector('.desc').textContent : '');
    populateHints(card);
    if (el.status) el.status.hidden = !solved;

    if (el.schedule) {
      var scheduleText = '';
      if (actualState === 'scheduled') {
        scheduleText = 'Scheduled to start ' + (card.dataset.startLabel || 'soon') + '.';
      } else if (actualState === 'ended') {
        scheduleText = 'This challenge ended ' + (card.dataset.endLabel || '') + '.';
      } else if (card.dataset.end) {
        scheduleText = 'Live now · ends ' + (card.dataset.endLabel || '') + '.';
      }
      el.schedule.textContent = scheduleText;
      el.schedule.hidden = !scheduleText;
    }

    var hasLink = !!card.dataset.url;
    var hasFile = !!card.dataset.file;
    if (el.resources) el.resources.hidden = !hasLink && !hasFile;

    if (el.link) {
      if (hasLink) {
        el.link.href = card.dataset.url;
        el.link.hidden = false;
      } else {
        el.link.hidden = true;
        el.link.removeAttribute('href');
      }
    }

    if (el.file) {
      if (hasFile) {
        el.file.href = '/challenges/' + card.dataset.id + '/download';
        el.file.hidden = false;
        if (el.filename) {
          el.filename.textContent = card.dataset.filename ? 'Download ' + card.dataset.filename : 'Download file';
        }
      } else {
        el.file.hidden = true;
        el.file.removeAttribute('href');
      }
    }

    if (el.filemeta) {
      el.filemeta.hidden = !hasFile || !card.dataset.filesize;
      el.filemeta.textContent = card.dataset.filesize ? 'File size: ' + card.dataset.filesize : '';
    }

    if (window._flagCooldownTimer && (window._cooldownIsGlobal || window._cooldownChallengeId === card.dataset.id)) {
      if (el.flag) el.flag.disabled = true;
      if (el.send) el.send.disabled = true;
    } else {
      if (el.flag) {
        el.flag.value = '';
        el.flag.disabled = solved || locked;
        el.flag.placeholder = 'Paste or enter flag{...}';
      }
      if (el.send) {
        el.send.disabled = solved || locked;
        var bTxt = el.send.querySelector('.btn-text');
        if (bTxt) bTxt.textContent = 'SUBMIT FLAG';
      }
    }

    if (viewState === 'scheduled') {
      setResult('ratelimit', 'This challenge has not opened yet.');
    } else if (viewState === 'ended') {
      setResult('wrong', 'This challenge has ended.');
    } else if (teamRequired) {
      setResult('team', 'Team Mode: You must join or create a team before flags can be counted. <a href="/team" class="team-inline-link">Go to Team Page →</a>');
    } else if (solved) {
      setResult('already', 'Challenge already solved.');
    } else {
      setResult('', '');
    }

    document.body.style.overflow = 'hidden';
    modal.showModal();

    window.requestAnimationFrame(function () {
      if (!solved && !locked && el.flag && !el.flag.disabled) {
        el.flag.focus();
      } else if (el.close) {
        el.close.focus();
      }
    });
  }

  // Bind click on challenge cards
  document.querySelectorAll('#challenge-grid .challenge-card-item, #challenge-grid .card').forEach(function (card) {
    card.addEventListener('click', function () { openCard(card); });
  });

  /* ---------- Flag Submission ---------- */
  function submitFlag() {
    if (!current || !el.send || el.send.disabled || !el.flag) return;

    if (current.dataset.teamRequired === '1') {
      setResult('team', 'You must join or create a team from the Team page before submitting flags. <a href="/team" class="team-inline-link">Go to Team Page →</a>');
      if (el.send) el.send.disabled = false;
      return;
    }

    var flagVal = (el.flag.value || '').trim();
    if (!flagVal) {
      setResult('wrong', 'Please paste or type a flag.');
      el.flag.focus();
      return;
    }

    var submittedCard = current;
    requestPending = true;
    el.send.disabled = true;
    var btnText = el.send.querySelector('.btn-text');
    if (btnText) btnText.textContent = 'VERIFYING…';

    fetch('/challenges/' + current.dataset.id + '/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
      body: JSON.stringify({ flag: flagVal })
    })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (current !== submittedCard) { window.location.reload(); return; }
        setResult(d.status, d.message);
        renderStones(d, current);

        if (d.status === 'correct' || d.status === 'already') {
          current.dataset.solved = '1';
          current.classList.add('solved');
          if (el.status) el.status.hidden = false;

          if (!current.querySelector('.solved-indicator')) {
            var footerRow = current.querySelector('.card-footer-row') || current;
            var indicator = document.createElement('span');
            indicator.className = 'solved-indicator mono';
            indicator.innerHTML = '<svg viewBox="0 0 16 16" width="12" height="12" fill="currentColor"><path d="M12.736 3.97a.733.733 0 0 1 1.047 0c.286.289.29.756.01 1.05L7.88 12.01a.733.733 0 0 1-1.065.02L3.217 8.384a.757.757 0 0 1 0-1.06.733.733 0 0 1 1.047 0l3.052 3.093 5.4-6.425a.247.247 0 0 1 .02-.022z"/></svg> SOLVED';
            footerRow.appendChild(indicator);
          }

          el.flag.disabled = true;
          if (d.points) {
            var scoreEl = document.getElementById('score');
            if (scoreEl) {
              scoreEl.textContent = String(parseInt(scoreEl.textContent, 10) + d.points);
            }
          }

          if (d.covenant_fulfilled) {
            var pod = document.getElementById('vormir-covenant-pod');
            if (pod) {
              pod.className = 'vormir-covenant-pod is-fulfilled';
              pod.dataset.isFulfilled = '1';
              pod.dataset.isSacrificed = '0';
            }
            setTimeout(function () {
              window.location.reload();
            }, 2500);
          }
        } else if (d.status === 'scheduled' || d.status === 'ended' || d.status === 'team') {
          el.send.disabled = true;
        } else if (d.status === 'ratelimit') {
          var retryAfter = parseInt(d.retry_after, 10) || 10;
          el.send.disabled = true;
          if (el.flag) el.flag.disabled = true;
          if (window._flagCooldownTimer) {
            clearInterval(window._flagCooldownTimer);
          }
          var remaining = retryAfter;
          var isGlobal = d.message && d.message.indexOf('Challenge limit') === -1;
          window._cooldownChallengeId = isGlobal ? null : current.dataset.id;
          window._cooldownIsGlobal = isGlobal;

          if (btnText) btnText.textContent = 'COOLDOWN (' + remaining + 's)';
          window._flagCooldownTimer = setInterval(function () {
            remaining--;
            if (remaining > 0) {
              if (btnText) btnText.textContent = 'COOLDOWN (' + remaining + 's)';
            } else {
              clearInterval(window._flagCooldownTimer);
              window._flagCooldownTimer = null;
              window._cooldownChallengeId = null;
              window._cooldownIsGlobal = false;
              if (el.send) el.send.disabled = false;
              if (el.flag) el.flag.disabled = false;
              if (btnText) btnText.textContent = 'SUBMIT FLAG';
            }
          }, 1000);
        } else {
          el.send.disabled = false;
        }
      })
      .catch(function () {
        setResult('wrong', 'Transmission fault. Verification aborted.');
        if (el.send) el.send.disabled = false;
      })
      .finally(function () {
        requestPending = false;
        if (btnText && !window._flagCooldownTimer) btnText.textContent = 'SUBMIT FLAG';
        applyArenaFilters();
      });
  }

  if (el.send) el.send.addEventListener('click', submitFlag);

  /* ---------- Kali Linux & Cross-Browser Paste Fallback Bridge ---------- */
  async function handlePasteInput(targetInput) {
    if (!targetInput) return;
    var text = '';
    try {
      if (navigator.clipboard && navigator.clipboard.readText && window.isSecureContext) {
        text = await navigator.clipboard.readText();
      }
    } catch (err) {}
    if (!text) {
      text = window.prompt('Paste flag here:');
    }
    if (text) {
      targetInput.value = text.trim().replace(/^[\r\n"']+|[\r\n"']+$/g, '');
      targetInput.focus();
      targetInput.dispatchEvent(new Event('input', { bubbles: true }));
    } else {
      targetInput.focus();
    }
  }

  if (el.flag) {
    el.flag.addEventListener('paste', function () {
      setTimeout(function () {
        if (el.flag) {
          el.flag.value = el.flag.value.trim().replace(/^[\r\n"']+|[\r\n"']+$/g, '');
        }
      }, 0);
    });

    el.flag.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        e.preventDefault();
        submitFlag();
      }
    });
  }

  if (el.paste && el.flag) {
    el.paste.addEventListener('click', function () {
      handlePasteInput(el.flag);
    });
  }

  /* ---------- Centered Modal Backdrop & Dismiss Handlers ---------- */
  modal.addEventListener('click', function (e) {
    if (e.target === modal) {
      var rect = modal.getBoundingClientRect();
      if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) {
        modal.close();
      }
    }
  });

  modal.addEventListener('close', function () {
    document.body.style.overflow = '';
    if (lastFocusedElement && typeof lastFocusedElement.focus === 'function') {
      try { lastFocusedElement.focus({ preventScroll: true }); } catch (err) {}
    } else if (current && !current.hidden) {
      try { current.focus({ preventScroll: true }); } catch (err) {}
    }
  });

  if (el.close) {
    el.close.addEventListener('click', function (e) {
      if (e) { e.preventDefault(); e.stopPropagation(); }
      modal.close();
    });
  }

  window.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      if (snapModal && !snapModal.hidden) snapModal.hidden = true;
      if (modal && modal.open) modal.close();
    }
  });

  /* ---------- Vormir Altar Sacrifice Interaction ---------- */
  var btnSacrifice = document.getElementById('btn-vormir-sacrifice');
  if (btnSacrifice) {
    btnSacrifice.addEventListener('click', function (e) {
      e.preventDefault();
      if (btnSacrifice.disabled) return;

      btnSacrifice.disabled = true;
      var btnText = btnSacrifice.querySelector('.btn-sacrifice-content span');
      var originalText = btnText ? btnText.textContent : 'SURRENDER MIND STONE';
      if (btnText) btnText.textContent = 'SEVERING CONDUIT…';

      fetch('/api/vormir/sacrifice', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf }
      })
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (!data.ok) {
            alert(data.message || 'Sacrifice failed. Requirements not satisfied.');
            btnSacrifice.disabled = false;
            if (btnText) btnText.textContent = originalText;
            return;
          }

          var flash = document.createElement('div');
          flash.className = 'vormir-severance-flash';
          document.body.appendChild(flash);
          setTimeout(function () {
            if (flash.parentNode) flash.parentNode.removeChild(flash);
          }, 1200);

          renderStones(data);

          var pod = document.getElementById('vormir-covenant-pod');
          if (pod) {
            pod.className = 'vormir-covenant-pod is-decrypted';
            pod.dataset.isSacrificed = '1';

            var app = data.appliance || {};
            var uVal = document.getElementById('vm-user-val');
            if (uVal && app.username) uVal.textContent = app.username;
            var pVal = document.getElementById('vm-pass-val');
            if (pVal && app.password) pVal.textContent = app.password;

            var dlBtn = document.getElementById('btn-download-ova');
            if (dlBtn && app.download_url) {
              dlBtn.href = app.download_url;
              if (app.filename) dlBtn.setAttribute('download', app.filename);
            }
          }

          document.querySelectorAll('#challenge-grid .challenge-card-item[data-vormir-locked="1"]').forEach(function (c) {
            c.dataset.vormirLocked = '0';
            c.classList.remove('is-vormir-locked');
            var tag = c.querySelector('.tag-vormir-locked');
            if (tag) tag.remove();
          });

          setTimeout(function () { window.location.reload(); }, 1400);
        })
        .catch(function (err) {
          btnSacrifice.disabled = false;
          if (btnText) btnText.textContent = originalText;
          alert('Network fault communicating with Vormir altar.');
        });
    });
  }

  // Copy buttons for credentials
  document.addEventListener('click', function (e) {
    var copyBtn = e.target.closest('.copy-cred-btn');
    if (copyBtn) {
      var copyText = copyBtn.getAttribute('data-copy') || '';
      if (!copyText) {
        var prevCode = copyBtn.previousElementSibling;
        if (prevCode && prevCode.tagName === 'CODE') copyText = prevCode.textContent.trim();
      }
      if (copyText) {
        function markCopied() {
          var origSvg = copyBtn.innerHTML;
          copyBtn.classList.add('is-copied');
          copyBtn.innerHTML = '✓';
          setTimeout(function () {
            copyBtn.classList.remove('is-copied');
            copyBtn.innerHTML = origSvg;
          }, 1800);
        }
        if (navigator.clipboard && window.isSecureContext) {
          navigator.clipboard.writeText(copyText).then(markCopied).catch(function () {});
        } else {
          var ta = document.createElement('textarea');
          ta.value = copyText;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          try { document.execCommand('copy'); markCopied(); } catch (err) {}
          ta.remove();
        }
      }
    }

    var togglePassBtn = e.target.closest('.toggle-pass-btn');
    if (togglePassBtn) {
      var passCode = document.getElementById('vm-pass-val');
      if (passCode) {
        var isSecret = passCode.classList.toggle('is-secret');
        togglePassBtn.textContent = isSecret ? '👁' : '🙈';
        togglePassBtn.title = isSecret ? 'Show password' : 'Hide password';
      }
    }
  });

  /* ---------- Soul Stone Inline Flag Submission ---------- */
  var soulFlagInput = document.getElementById('soul-inline-flag');
  var soulSubmitBtn = document.getElementById('soul-inline-submit');
  var soulPasteBtn = document.getElementById('soul-inline-paste');
  var soulResultMsg = document.getElementById('soul-inline-result');

  function submitSoulInline() {
    if (!soulSubmitBtn || !soulFlagInput || soulSubmitBtn.disabled) return;
    var cid = (soulSubmitBtn && soulSubmitBtn.dataset.id) || (soulFlagInput && soulFlagInput.dataset.id);
    if (!cid) {
      if (soulResultMsg) {
        soulResultMsg.className = 'submit-result-banner mono is-wrong';
        soulResultMsg.textContent = 'No Soul Stone target currently deployed in the arena.';
        soulResultMsg.style.display = 'block';
      }
      return;
    }
    var flagVal = (soulFlagInput.value || '').trim();
    if (!flagVal) {
      if (soulResultMsg) {
        soulResultMsg.className = 'submit-result-banner mono is-wrong';
        soulResultMsg.textContent = 'Please paste or enter a flag.';
        soulResultMsg.style.display = 'block';
      }
      soulFlagInput.focus();
      return;
    }

    soulSubmitBtn.disabled = true;
    var btnText = soulSubmitBtn.querySelector('.btn-text');
    if (btnText) btnText.textContent = 'VERIFYING…';

    fetch('/challenges/' + cid + '/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
      body: JSON.stringify({ flag: flagVal })
    })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (soulResultMsg) {
          soulResultMsg.className = 'submit-result-banner mono is-' + d.status;
          soulResultMsg.innerHTML = d.message || '';
          soulResultMsg.style.display = 'block';
        }
        if (d.status === 'correct' || d.status === 'already') {
          soulFlagInput.disabled = true;
          if (btnText) btnText.textContent = 'SOLVED';
          renderStones(d, soulSubmitBtn);
          setTimeout(function () { window.location.reload(); }, 2200);
        } else {
          soulSubmitBtn.disabled = false;
          if (btnText) btnText.textContent = 'SUBMIT FLAG';
        }
      })
      .catch(function () {
        if (soulResultMsg) {
          soulResultMsg.className = 'submit-result-banner mono is-wrong';
          soulResultMsg.textContent = 'Transmission error. Please try again.';
          soulResultMsg.style.display = 'block';
        }
        soulSubmitBtn.disabled = false;
        if (btnText) btnText.textContent = 'SUBMIT FLAG';
      });
  }

  if (soulSubmitBtn) soulSubmitBtn.addEventListener('click', submitSoulInline);
  if (soulFlagInput) {
    soulFlagInput.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        e.preventDefault();
        submitSoulInline();
      }
    });
    soulFlagInput.addEventListener('paste', function () {
      setTimeout(function () {
        if (soulFlagInput) {
          soulFlagInput.value = soulFlagInput.value.trim().replace(/^[\r\n"']+|[\r\n"']+$/g, '');
        }
      }, 0);
    });
  }
  if (soulPasteBtn && soulFlagInput) {
    soulPasteBtn.addEventListener('click', function () {
      handlePasteInput(soulFlagInput);
    });
  }

  /* ---------- Admin Live Submissions Stream & Auto-submit Select ---------- */
  var autoSelect = document.getElementById('admin-chal-select');
  if (autoSelect && autoSelect.form) {
    autoSelect.addEventListener('change', function () {
      autoSelect.form.submit();
    });
  }

  var subTbody = document.getElementById('submissions-tbody');
  if (subTbody) {
    var isStreaming = true;
    var streamBtn = document.getElementById('toggle-stream-btn');
    var streamText = document.getElementById('stream-btn-text');
    var statTotal = document.getElementById('stat-total');
    var statCorrect = document.getElementById('stat-correct');
    var statWrong = document.getElementById('stat-wrong');

    function getLatestSubId() {
      var firstRow = subTbody.querySelector('tr[data-sub-id]');
      return firstRow ? parseInt(firstRow.getAttribute('data-sub-id'), 10) : 0;
    }

    var latestSubId = getLatestSubId();

    if (streamBtn) {
      streamBtn.addEventListener('click', function () {
        isStreaming = !isStreaming;
        streamBtn.setAttribute('aria-pressed', String(isStreaming));
        if (streamText) {
          streamText.textContent = isStreaming ? 'Live Auto-Refresh: ON' : 'Live Auto-Refresh: PAUSED';
        }
        var pulseDot = streamBtn.querySelector('.live-pulse-dot');
        if (pulseDot) {
          pulseDot.style.background = isStreaming ? '#22c55e' : '#94a3b8';
          pulseDot.style.boxShadow = isStreaming ? '0 0 8px #22c55e' : 'none';
        }
      });
    }

    function escapeSubHtml(str) {
      if (!str) return '';
      return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
    }

    function pollSubmissionsStream() {
      if (!isStreaming || document.hidden) return;
      fetch('/admin/api/submissions/stream?after_id=' + latestSubId, {
        headers: { Accept: 'application/json' }
      })
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (!data || !data.submissions || data.submissions.length === 0) return;
          var emptyRow = document.getElementById('empty-row');
          if (emptyRow) emptyRow.remove();

          for (var i = data.submissions.length - 1; i >= 0; i--) {
            var s = data.submissions[i];
            if (s.id > latestSubId) {
              latestSubId = s.id;
            }

            var tr = document.createElement('tr');
            tr.className = 'new-stream-row';
            tr.setAttribute('data-sub-id', s.id);

            var statusBadge = '';
            if (s.status === 'correct') {
              statusBadge = '<span class="tag on" style="font-size: 0.72rem; padding: 2px 7px; border-radius: 4px; background: rgba(34, 197, 94, 0.18); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.4);">CORRECT</span>';
            } else if (s.status === 'wrong') {
              statusBadge = '<span class="tag danger" style="font-size: 0.72rem; padding: 2px 7px; border-radius: 4px; background: rgba(239, 68, 68, 0.18); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4);">WRONG</span>';
            } else {
              statusBadge = '<span class="tag warn" style="font-size: 0.72rem; padding: 2px 7px; border-radius: 4px; background: rgba(234, 179, 8, 0.18); color: #facc15; border: 1px solid rgba(234, 179, 8, 0.4);">ALREADY</span>';
            }

            var initial = s.username ? s.username[0].toUpperCase() : '?';
            tr.innerHTML =
              '<td class="muted mono" style="font-size: 0.8rem;">' + escapeSubHtml(s.time) + '</td>' +
              '<td><span class="player-cell"><span class="avatar small">' + escapeSubHtml(initial) + '</span>' + escapeSubHtml(s.username) + '</span></td>' +
              '<td class="muted">' + escapeSubHtml(s.team) + '</td>' +
              '<td>' + escapeSubHtml(s.challenge) + '</td>' +
              '<td>' + statusBadge + '</td>' +
              '<td class="mono" style="font-size: 0.8rem; max-width: 280px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="' + escapeSubHtml(s.flag) + '"><code>' + escapeSubHtml(s.flag) + '</code></td>' +
              '<td class="mono muted" style="font-size: 0.78rem;">' + escapeSubHtml(s.ip) + '</td>';

            subTbody.insertBefore(tr, subTbody.firstChild);

            if (statTotal) statTotal.textContent = String((parseInt(statTotal.textContent, 10) || 0) + 1);
            if (s.status === 'correct' && statCorrect) statCorrect.textContent = String((parseInt(statCorrect.textContent, 10) || 0) + 1);
            if (s.status === 'wrong' && statWrong) statWrong.textContent = String((parseInt(statWrong.textContent, 10) || 0) + 1);
          }
        })
        .catch(function () {});
    }

    window.setInterval(pollSubmissionsStream, 3500);
  }

  applyArenaFilters();
})();

/* ==========================================================================
   LOST HALF // Nano Gauntlet Procedural Energy & 3D Tilt Parallax Engine
   Pristine 3D chassis rendering with zero artificial specular wash,
   subtle spring-damped perspective tilt, floating golden embers,
   and live procedural plasma arcs routing power to the Mind Stone core.
   ========================================================================== */
(function initGauntletEngine() {
  var stage = document.getElementById('gauntlet-stage');
  if (!stage) return;

  var arcCanvas = document.getElementById('gauntlet-arc-canvas');
  var fallbackImg = document.getElementById('gauntlet-image');
  if (!arcCanvas) return;

  var hero = document.getElementById('stone-panel');
  var motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');

  // 1. Socket definitions on 1024x1024 chassis coordinates
  var SOCKETS = {
    time:    { x: 260, y: 470, r: 24, ctrlX: 370, ctrlY: 485, color: '#22c55e', idx: 0 },
    power:   { x: 401, y: 336, r: 27, ctrlX: 440, ctrlY: 415, color: '#a855f7', idx: 1 },
    space:   { x: 492, y: 328, r: 30, ctrlX: 505, ctrlY: 405, color: '#3b82f6', idx: 2 },
    reality: { x: 590, y: 336, r: 29, ctrlX: 570, ctrlY: 410, color: '#ef4444', idx: 3 },
    soul:    { x: 675, y: 360, r: 27, ctrlX: 630, ctrlY: 430, color: '#f97316', idx: 4 },
    mind:    { x: 530, y: 480, r: 48, ctrlX: 530, ctrlY: 480, color: '#eab308', idx: 5 }
  };
  var CORE_X = 530, CORE_Y = 480;

  // Active stone state tracking
  var stoneStates = {
    time: false, power: false, space: false, reality: false, soul: false, mind: false
  };
  var isOvercharged = hero ? (hero.classList.contains('is-complete') || hero.classList.contains('is-snapped')) : false;
  var currentChassisSrc = '';

  function syncChassisImage() {
    if (!fallbackImg) return;
    var target = stage.dataset.baseEmpty || '/static/img/gauntlet_empty.png';
    if (currentChassisSrc !== target) {
      currentChassisSrc = target;
      if (fallbackImg.getAttribute('src') !== target) {
        fallbackImg.src = target;
      }
    }
  }

  function refreshStoneStates() {
    var sockets = document.querySelectorAll('.gauntlet-socket');
    var allEarned = true;
    var socketCount = 0;
    sockets.forEach(function (el) {
      var key = el.dataset.stone;
      if (key && SOCKETS[key]) {
        var earned = el.classList.contains('is-earned');
        stoneStates[key] = earned;
        socketCount++;
        if (!earned) allEarned = false;
      }
    });
    if (socketCount === 0) allEarned = false;
    var isSnapped = hero ? (hero.classList.contains('is-snapped') || hero.classList.contains('is-complete')) : false;
    isOvercharged = allEarned || isSnapped;
    if (isOvercharged) {
      for (var k in stoneStates) {
        stoneStates[k] = true;
      }
    }
    syncChassisImage();
  }
  refreshStoneStates();

  // 2. Procedural Plasma Arcs & Floating Cosmic Embers
  var arcCtx = arcCanvas.getContext('2d', { willReadFrequently: false, alpha: true });
  var embers = [];
  var NUM_EMBERS = 22;
  for (var i = 0; i < NUM_EMBERS; i++) {
    embers.push({
      x: 250 + Math.random() * 524,
      y: 500 + Math.random() * 450,
      vx: (Math.random() - 0.5) * 0.7,
      vy: -0.5 - Math.random() * 1.1,
      size: 1.2 + Math.random() * 2.0,
      alpha: Math.random(),
      maxAlpha: 0.3 + Math.random() * 0.45,
      life: Math.random() * 100,
      maxLife: 90 + Math.random() * 90
    });
  }

  function drawPlasmaArc(ctx, x0, y0, cx, cy, x1, y1, color, intensity, time) {
    var STEPS = 16;
    var pts = [];
    for (var j = 0; j <= STEPS; j++) {
      var t = j / STEPS;
      var bx = (1 - t) * (1 - t) * x0 + 2 * (1 - t) * t * cx + t * t * x1;
      var by = (1 - t) * (1 - t) * y0 + 2 * (1 - t) * t * cy + t * t * y1;
      var tx = 2 * (1 - t) * (cx - x0) + 2 * t * (x1 - cx);
      var ty = 2 * (1 - t) * (cy - y0) + 2 * t * (y1 - cy);
      var len = Math.hypot(tx, ty) || 1;
      var nx = -ty / len;
      var ny = tx / len;

      var envelope = Math.sin(t * Math.PI);
      var jitter = (Math.random() - 0.5) * 8.0 * envelope * intensity;
      var pulse = Math.sin(time * 0.012 - t * 8.0) * 3.0 * envelope;
      pts.push({
        x: bx + nx * (jitter + pulse),
        y: by + ny * (jitter + pulse)
      });
    }

    ctx.save();
    // High-energy plasma beam with vibrant aura
    ctx.beginPath();
    pts.forEach(function (p, idx) { if (idx === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y); });
    ctx.strokeStyle = color;
    ctx.lineWidth = 3.6;
    ctx.globalAlpha = 0.75 * intensity;
    ctx.shadowColor = color;
    ctx.shadowBlur = 10;
    ctx.stroke();

    // Electric core filament
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 1.2;
    ctx.globalAlpha = 0.95 * intensity;
    ctx.shadowBlur = 2;
    ctx.stroke();

    // Traveling spark packet
    var pulseT = ((time * 0.00085) % 1.0);
    var pbx = (1 - pulseT) * (1 - pulseT) * x0 + 2 * (1 - pulseT) * pulseT * cx + pulseT * pulseT * x1;
    var pby = (1 - pulseT) * (1 - pulseT) * y0 + 2 * (1 - pulseT) * pulseT * cy + pulseT * pulseT * y1;
    ctx.beginPath();
    ctx.arc(pbx, pby, 3.5, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.shadowColor = color;
    ctx.shadowBlur = 8;
    ctx.globalAlpha = 0.95 * intensity;
    ctx.fill();
    ctx.restore();
  }

  // 3. Parallax, Hover Tracking & Spring Physics
  var currentTiltX = 0, currentTiltY = 0;
  var targetTiltX = 0, targetTiltY = 0;
  var isHovered = false;

  function onPointerMove(e) {
    var rect = stage.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    var clientX = e.clientX, clientY = e.clientY;
    if (e.touches && e.touches.length > 0) {
      clientX = e.touches[0].clientX;
      clientY = e.touches[0].clientY;
    }
    var cx = rect.left + rect.width / 2;
    var cy = rect.top + rect.height / 2;
    var nx = Math.max(-1, Math.min(1, (clientX - cx) / (rect.width / 2)));
    var ny = Math.max(-1, Math.min(1, (clientY - cy) / (rect.height / 2)));

    targetTiltX = -ny * 9.5;
    targetTiltY = nx * 11.5;
    isHovered = true;
  }

  function onPointerLeave() {
    isHovered = false;
    targetTiltX = 0;
    targetTiltY = 0;
  }

  if (hero) {
    hero.addEventListener('mousemove', onPointerMove, { passive: true });
    hero.addEventListener('mouseleave', onPointerLeave, { passive: true });
    hero.addEventListener('touchmove', onPointerMove, { passive: true });
    hero.addEventListener('touchend', onPointerLeave, { passive: true });
  }

  if (window.DeviceOrientationEvent) {
    window.addEventListener('deviceorientation', function (e) {
      if (isHovered || !e.gamma || !e.beta) return;
      var gx = Math.max(-1, Math.min(1, e.gamma / 25));
      var gy = Math.max(-1, Math.min(1, (e.beta - 45) / 25));
      targetTiltY = gx * 8.5;
      targetTiltX = -gy * 8.5;
    }, { passive: true });
  }

  // 4. Animation Render Loop (Viewport-optimized 60 FPS)
  var startTime = performance.now();
  var shockwaveRadius = 0;
  var isStageVisible = true;
  var isRafActive = false;

  function renderFrame(now) {
    if (!isStageVisible || document.hidden) {
      isRafActive = false;
      return;
    }
    isRafActive = true;
    var elapsed = (now - startTime) * 0.001;
    var lerpTilt = 0.08;

    currentTiltX += (targetTiltX - currentTiltX) * lerpTilt;
    currentTiltY += (targetTiltY - currentTiltY) * lerpTilt;

    var reduced = motionQuery.matches;

    // Apply 3D perspective tilt to stage container
    if (!reduced) {
      var idleX = 0, idleY = 0;
      if (!isHovered) {
        idleX = Math.sin(elapsed * 1.5) * 1.8;
        idleY = Math.cos(elapsed * 1.2) * 2.0;
      }
      stage.style.transform = 'perspective(1200px) rotateX(' + (currentTiltX + idleX).toFixed(2) + 'deg) rotateY(' + (currentTiltY + idleY).toFixed(2) + 'deg) translateZ(8px)';
    } else {
      stage.style.transform = 'none';
    }

    // Render Procedural Plasma Arcs & Embers on Arc Canvas
    arcCtx.clearRect(0, 0, 1024, 1024);

    // Floating embers
    embers.forEach(function (emb) {
      emb.x += emb.vx;
      emb.y += emb.vy;
      emb.life++;
      if (emb.life > emb.maxLife || emb.y < 280) {
        emb.x = 260 + Math.random() * 500;
        emb.y = 700 + Math.random() * 250;
        emb.life = 0;
      }
      var alpha = Math.sin((emb.life / emb.maxLife) * Math.PI) * emb.maxAlpha;
      arcCtx.save();
      arcCtx.globalAlpha = alpha;
      arcCtx.fillStyle = isOvercharged ? '#f59e0b' : '#d4af37';
      arcCtx.beginPath();
      arcCtx.arc(emb.x, emb.y, emb.size, 0, Math.PI * 2);
      arcCtx.fill();
      arcCtx.restore();
    });

    // 3. All stones connect directly to the main Mind Stone core on the backhand of the gauntlet
    var conduitKeys = ['time', 'power', 'space', 'reality', 'soul'];
    conduitKeys.forEach(function (sk) {
      if (stoneStates[sk]) {
        var s = SOCKETS[sk];
        drawPlasmaArc(arcCtx, s.x, s.y, s.ctrlX, s.ctrlY, CORE_X, CORE_Y, s.color, 1.0, elapsed * 1000);
      }
    });

    // Overcharge Mind core cosmic pulse (clean movie-accurate radiance)
    if (isOvercharged) {
      shockwaveRadius += 1.4;
      if (shockwaveRadius > 90) shockwaveRadius = 8;
      var swAlpha = (1.0 - (shockwaveRadius - 8) / 82.0) * 0.45;
      arcCtx.save();
      arcCtx.beginPath();
      arcCtx.arc(CORE_X, CORE_Y, SOCKETS.mind.r + shockwaveRadius, 0, Math.PI * 2);
      arcCtx.strokeStyle = '#facc15';
      arcCtx.lineWidth = 2.0;
      arcCtx.globalAlpha = swAlpha;
      arcCtx.shadowColor = '#eab308';
      arcCtx.shadowBlur = 12;
      arcCtx.stroke();
      arcCtx.restore();
    }

    requestAnimationFrame(renderFrame);
  }

  function startRafIfNeeded() {
    if (isStageVisible && !document.hidden && !isRafActive) {
      isRafActive = true;
      requestAnimationFrame(renderFrame);
    }
  }

  if ('IntersectionObserver' in window && stage) {
    var stageObs = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        isStageVisible = e.isIntersecting;
        startRafIfNeeded();
      });
    }, { threshold: 0.05 });
    stageObs.observe(stage);
  }

  document.addEventListener('visibilitychange', function () {
    startRafIfNeeded();
  });

  startRafIfNeeded();

  // 5. Expose Global Synchronization Hook
  window.LOSTHALF_GAUNTLET = {
    sync: function (payload) {
      if (payload && payload.stones) {
        var allEarned = true;
        payload.stones.forEach(function (st) {
          if (SOCKETS[st.key]) {
            stoneStates[st.key] = !!st.unlocked;
            if (!st.unlocked) allEarned = false;
          }
        });
        var isSnapped = hero ? (hero.classList.contains('is-snapped') || hero.classList.contains('is-complete')) : false;
        isOvercharged = !!payload.stones_complete || allEarned || isSnapped;
        if (isOvercharged) {
          for (var k in stoneStates) {
            stoneStates[k] = true;
          }
        }
      } else {
        refreshStoneStates();
      }
      syncChassisImage();
    }
  };
})();

// --------------------------------------------------------------------------
// ADMIN CHALLENGES FILTRATION & LIVE SEARCH SUITE
// --------------------------------------------------------------------------
(function initAdminChallengeFilters() {
  function setup() {
    var table = document.getElementById('admin-challenges-table');
    if (!table) return; // Only runs on admin challenges page

    var searchInput = document.getElementById('admin-ch-search');
    var catSelect = document.getElementById('admin-ch-cat');
    var statusSelect = document.getElementById('admin-ch-status');
    var resetBtn = document.getElementById('admin-ch-reset');
    var noMatchesResetBtn = document.getElementById('admin-no-matches-reset');
    var countEl = document.getElementById('admin-filter-count');
    var noMatchesRow = document.getElementById('admin-no-matches');
    var pills = Array.from(document.querySelectorAll('.admin-cat-pills-row .cat-pill'));
    var rows = Array.from(table.querySelectorAll('tbody tr.admin-ch-row'));
    var totalRows = rows.length;

    if (!totalRows) return;

    // Cache searchable text for instant, accurate matching
    var rowData = rows.map(function(row) {
      var titleText = (row.querySelector('.table-title') ? row.querySelector('.table-title').textContent : '').toLowerCase();
      var descText = (row.querySelector('.table-sub') ? row.querySelector('.table-sub').textContent : '').toLowerCase();
      var catText = (row.getAttribute('data-category') || (row.querySelector('.cat-chip') ? row.querySelector('.cat-chip').textContent : '')).trim();
      var ptsText = (row.children[2] ? row.children[2].textContent : '').trim();
      var visText = (row.getAttribute('data-visible') || '').trim();

      // Combined text for search input matching
      var fullText = (titleText + ' ' + descText + ' ' + catText.toLowerCase() + ' ' + ptsText).toLowerCase();

      return {
        row: row,
        cat: catText,
        catLower: catText.toLowerCase(),
        catBase: catText.toLowerCase().replace(' stone', '').trim(),
        vis: visText,
        fullText: fullText
      };
    });

    function applyFilters() {
      var q = (searchInput ? searchInput.value : '').toLowerCase().trim();
      var cat = catSelect ? catSelect.value.trim() : '';
      var catLower = cat.toLowerCase();
      var catBase = catLower.replace(' stone', '').trim();
      var st = statusSelect ? statusSelect.value.trim() : '';
      var visibleCount = 0;

      var hasActiveFilter = (q !== '' || cat !== '' || st !== '');
      if (resetBtn) {
        resetBtn.style.display = hasActiveFilter ? 'inline-flex' : 'none';
      }

      // Sync active state on category pills
      pills.forEach(function(pill) {
        var pillCat = (pill.getAttribute('data-cat') || '').trim();
        var pillCatBase = pillCat.toLowerCase().replace(' stone', '').trim();
        var isActive = false;
        if (cat === '') {
          isActive = (pillCat === '');
        } else {
          isActive = (pillCat === cat || pillCatBase === catBase);
        }
        if (isActive) {
          pill.classList.add('is-active');
        } else {
          pill.classList.remove('is-active');
        }
      });

      rowData.forEach(function(item) {
        // 1. Text Query Match
        var matchesQuery = !q || (item.fullText.indexOf(q) !== -1);

        // 2. Category Match
        var matchesCat = true;
        if (cat !== '') {
          matchesCat = (item.cat === cat || item.catLower === catLower || item.catBase === catBase);
        }

        // 3. Status Match (visible / hidden)
        var matchesStatus = true;
        if (st !== '') {
          matchesStatus = (item.vis === st);
        }

        if (matchesQuery && matchesCat && matchesStatus) {
          item.row.style.display = '';
          visibleCount++;
        } else {
          item.row.style.display = 'none';
        }
      });

      if (countEl) {
        countEl.textContent = 'Showing ' + visibleCount + ' of ' + totalRows + ' challenges' + (hasActiveFilter ? ' (filtered)' : '');
      }

      if (noMatchesRow) {
        noMatchesRow.style.display = (visibleCount === 0) ? '' : 'none';
      }
    }

    if (searchInput) {
      searchInput.addEventListener('input', applyFilters);
    }

    if (catSelect) {
      catSelect.addEventListener('change', applyFilters);
    }

    if (statusSelect) {
      statusSelect.addEventListener('change', applyFilters);
    }

    pills.forEach(function(pill) {
      pill.addEventListener('click', function(e) {
        e.preventDefault();
        var targetCat = pill.getAttribute('data-cat') || '';
        if (catSelect) {
          catSelect.value = targetCat;
        }
        applyFilters();
      });
    });

    function resetAllFilters() {
      if (searchInput) searchInput.value = '';
      if (catSelect) catSelect.value = '';
      if (statusSelect) statusSelect.value = '';
      applyFilters();
      if (searchInput) searchInput.focus();
    }

    if (resetBtn) {
      resetBtn.addEventListener('click', resetAllFilters);
    }

    if (noMatchesResetBtn) {
      noMatchesResetBtn.addEventListener('click', resetAllFilters);
    }

    // Initial run
    applyFilters();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', setup);
  } else {
    setup();
  }
})();

