(() => {
  const KEY = 'bro_dewata_custom_route';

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

  const save = () => {
    const builderState = getState();
    if (!builderState) return;
    try {
      sessionStorage.setItem(KEY, JSON.stringify({
        selected: (builderState.selected || []).map(cleanDestination).filter(Boolean),
        vehicle_tier: builderState.vehicle_tier || null,
        saved_at: Date.now()
      }));
    } catch (_) {}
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
    if (changed && typeof previewRoute === 'function') await previewRoute();
    else {
      if (typeof renderRoute === 'function') renderRoute();
      if (typeof renderSummary === 'function') renderSummary();
    }
    save();
  };

  const boot = () => {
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

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();
})();
