(() => {
  const KEY = 'bro_dewata_custom_route';
  const MOBILE_QUERY = '(max-width:640px)';
  let last = '';

  const isMobile = () => window.matchMedia(MOBILE_QUERY).matches;

  const ensureMobileSummaryCss = () => {
    if (document.getElementById('bd-mobile-summary-style')) return;
    const style = document.createElement('style');
    style.id = 'bd-mobile-summary-style';
    style.textContent = `
      @media(max-width:640px){
        .summary{display:block!important;position:static!important;scroll-margin-top:84px!important}
        .summary-card{padding:18px!important;border-radius:20px!important}
        .summary-img{display:none!important}
        .summary.bd-mobile-summary-open{position:fixed!important;inset:0!important;z-index:95!important;background:rgba(15,23,42,.42)!important;overflow:auto!important;padding:70px 16px 88px!important}
        .summary.bd-mobile-summary-open .summary-card{max-width:520px!important;margin:0 auto!important;box-shadow:0 24px 80px -32px rgba(15,23,42,.7)!important}
        .bd-summary-close{display:none}
        .summary.bd-mobile-summary-open .bd-summary-close{display:grid!important;position:absolute;top:18px;right:18px;width:40px;height:40px;border-radius:999px;border:1px solid var(--border);background:#fff;color:#3d4a3d;place-items:center;z-index:2}
      }
    `;
    document.head.appendChild(style);
  };

  const closeMobileSummary = () => {
    const review = document.getElementById('review');
    if (!review) return;
    review.classList.remove('bd-mobile-summary-open');
    document.body.style.overflow = '';
  };

  const ensureMobileSummaryControls = () => {
    const review = document.getElementById('review');
    const card = review?.querySelector('.summary-card');
    if (!review || !card || card.querySelector('.bd-summary-close')) return;

    const closeBtn = document.createElement('button');
    closeBtn.className = 'bd-summary-close';
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', 'Close package summary');
    closeBtn.innerHTML = '<span class="material-symbols-outlined">close</span>';
    closeBtn.addEventListener('click', closeMobileSummary);
    card.prepend(closeBtn);

    review.addEventListener('click', (event) => {
      if (event.target === review) closeMobileSummary();
    });
  };

  const openMobileSummary = () => {
    const review = document.getElementById('review');
    if (!review) return;
    ensureMobileSummaryCss();
    ensureMobileSummaryControls();
    if (typeof renderSummary === 'function') renderSummary();
    review.classList.add('bd-mobile-summary-open');
    document.body.style.overflow = 'hidden';
  };

  const wireMobileSummaryTrigger = () => {
    document.addEventListener('click', (event) => {
      const trigger = event.target.closest('#sticky-review');
      if (!trigger || !isMobile()) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      openMobileSummary();
    }, true);

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') closeMobileSummary();
    });

    window.addEventListener('resize', () => {
      if (!isMobile()) closeMobileSummary();
    });
  };

  const getState = () => {
    try {
      return typeof state !== 'undefined' && Array.isArray(state.selected) ? state : null;
    } catch (_) {
      return null;
    }
  };

  const cleanDestination = (item) => {
    if (!item || !item.slug) return null;
    return {
      slug: item.slug,
      name: item.name || '',
      region: item.region || '',
      coordinates: Array.isArray(item.coordinates) ? item.coordinates : null,
      estimated_stop_minutes: Number(item.estimated_stop_minutes || 90),
      adult_ticket_price: Number(item.adult_ticket_price || 0),
      child_ticket_price: Number(item.child_ticket_price || 0),
      ticket_currency: item.ticket_currency || 'IDR',
      ticket_required: Boolean(item.ticket_required)
    };
  };

  const snapshot = (builderState) => JSON.stringify({
    selected: (builderState.selected || []).map(cleanDestination).filter(Boolean),
    vehicle_tier: builderState.vehicle_tier || null,
    saved_at: Date.now()
  });

  const save = () => {
    const builderState = getState();
    if (!builderState) return;
    const current = snapshot(builderState);
    if (current === last) return;
    last = current;
    try { sessionStorage.setItem(KEY, current); } catch (_) {}
  };

  const repaint = async () => {
    if (typeof previewRoute === 'function') return previewRoute();
    if (typeof renderRoute === 'function') renderRoute();
    if (typeof renderSummary === 'function') renderSummary();
  };

  const restore = async () => {
    const builderState = getState();
    if (!builderState) return;

    let stored = null;
    try { stored = JSON.parse(sessionStorage.getItem(KEY) || 'null'); } catch (_) {}
    if (!stored || !Array.isArray(stored.selected)) return;

    let changed = false;
    stored.selected.forEach((item) => {
      const safe = cleanDestination(item);
      if (!safe) return;
      if (builderState.selected.some((existing) => existing.slug === safe.slug)) return;
      builderState.selected.push(safe);
      changed = true;
    });

    if (stored.vehicle_tier && !builderState.vehicle_tier) {
      builderState.vehicle_tier = stored.vehicle_tier;
      changed = true;
    }

    if (changed) await repaint();
    save();
  };

  const boot = () => {
    ensureMobileSummaryCss();
    wireMobileSummaryTrigger();
    let attempts = 0;
    const timer = window.setInterval(() => {
      attempts += 1;
      if (!getState()) {
        if (attempts > 40) window.clearInterval(timer);
        return;
      }
      window.clearInterval(timer);
      restore().finally(() => {
        window.setInterval(save, 500);
        window.addEventListener('pagehide', save);
        document.addEventListener('visibilitychange', () => {
          if (document.visibilityState === 'hidden') save();
        });
      });
    }, 100);
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, { once: true });
  } else {
    boot();
  }
})();