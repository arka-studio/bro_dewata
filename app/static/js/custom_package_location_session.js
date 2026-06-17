(() => {
  const KEY = 'bro_dewata_custom_locations';

  const getState = () => {
    try { return typeof state !== 'undefined' ? state : null; } catch (_) { return null; }
  };

  const cleanLocation = (value, fallbackName) => ({
    name: value?.name || fallbackName,
    coordinates: Array.isArray(value?.coordinates) ? value.coordinates : null
  });

  const save = () => {
    const builderState = getState();
    if (!builderState) return;
    const payload = {
      pickup: cleanLocation(builderState.pickup, 'Away Padma'),
      same_as_pickup: builderState.same_as_pickup !== false,
      dropoff: cleanLocation(builderState.dropoff, 'Same as pickup')
    };
    try { sessionStorage.setItem(KEY, JSON.stringify(payload)); } catch (_) {}
  };

  const restore = () => {
    const builderState = getState();
    if (!builderState) return false;
    let payload = null;
    try { payload = JSON.parse(sessionStorage.getItem(KEY) || 'null'); } catch (_) {}
    if (!payload) return false;
    builderState.pickup = cleanLocation(payload.pickup, 'Away Padma');
    builderState.same_as_pickup = payload.same_as_pickup !== false;
    builderState.dropoff = cleanLocation(payload.dropoff, 'Same as pickup');
    if (typeof window.BDLocationSyncFromState === 'function') window.BDLocationSyncFromState();
    if (typeof previewRoute === 'function') previewRoute();
    return true;
  };

  const boot = () => {
    let attempts = 0;
    const timer = window.setInterval(() => {
      attempts += 1;
      if (!getState() || typeof window.BDLocationSyncFromState !== 'function') {
        if (attempts > 50) window.clearInterval(timer);
        return;
      }
      window.clearInterval(timer);
      restore();
      window.setInterval(save, 500);
      window.addEventListener('pagehide', save);
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'hidden') save();
      });
    }, 100);
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();
})();
