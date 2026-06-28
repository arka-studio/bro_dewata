(() => {
  const KEY = 'bro_dewata_custom_route';
  let last = '';

  const addMobilePolishCss = () => {
    if (document.getElementById('bd-custom-mobile-polish-style')) return;
    const style = document.createElement('style');
    style.id = 'bd-custom-mobile-polish-style';
    style.textContent = `
      @media(max-width:640px){
        .time-used-mobile-head{flex-wrap:wrap!important;align-items:flex-start!important}
        .time-used-mobile-head h2{flex:1 1 100%!important}
        .time-used-mobile-head #time-used{align-self:flex-start!important;margin-top:8px!important;max-width:168px!important;white-space:normal!important;line-height:1.18!important;text-align:left!important;padding:10px 14px!important}
        #review .summary-card .btn{width:100%!important}
        #review .summary-card .btn + .btn{margin-top:12px!important}
        #review .summary-card #submit-request{margin-top:12px!important}
      }
    `;
    document.head.appendChild(style);
  };

  const markTimeUsedHead = () => {
    const badge = document.getElementById('time-used');
    const head = badge?.closest('.section-head');
    if (head) head.classList.add('time-used-mobile-head');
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
    addMobilePolishCss();
    markTimeUsedHead();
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
