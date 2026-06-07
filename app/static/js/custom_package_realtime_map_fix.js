(() => {
  let routeRequestSeq = 0;

  function clearRouteLayer() {
    if (!map) return;
    try {
      if (map.getLayer('route-line')) map.removeLayer('route-line');
      if (map.getLayer('fallback-route-line')) map.removeLayer('fallback-route-line');
      if (map.getSource('route')) map.removeSource('route');
      if (map.getSource('fallback-route')) map.removeSource('fallback-route');
    } catch (err) {
      console.warn('Unable to clear route layer', err);
    }
  }

  function safePoint(point) {
    if (!Array.isArray(point) || point.length < 2) return null;
    const first = Number(point[0]);
    const second = Number(point[1]);
    if (!Number.isFinite(first) || !Number.isFinite(second)) return null;

    // Normalize Bali coordinates to Mapbox order [lng, lat].
    const looksLngLat = first >= 114 && first <= 116.5 && second >= -9.8 && second <= -7.2;
    const looksLatLng = first >= -9.8 && first <= -7.2 && second >= 114 && second <= 116.5;
    if (looksLngLat) return [first, second];
    if (looksLatLng) return [second, first];
    return [first, second];
  }

  function orderedSelectedDestinations() {
    const selected = [...(state.selected || [])];
    const orderedSlugs = state.preview?.ordered_slugs;
    if (!Array.isArray(orderedSlugs) || !orderedSlugs.length) return selected;

    const bySlug = new Map(selected.map((destination) => [destination.slug, destination]));
    const ordered = orderedSlugs.map((slug) => bySlug.get(slug)).filter(Boolean);
    const missing = selected.filter((destination) => !orderedSlugs.includes(destination.slug));
    return [...ordered, ...missing];
  }

  function markerElement(label, kind) {
    const el = document.createElement('div');
    el.textContent = label;
    el.style.width = kind === 'endpoint' ? '30px' : '28px';
    el.style.height = kind === 'endpoint' ? '30px' : '28px';
    el.style.borderRadius = '999px';
    el.style.display = 'grid';
    el.style.placeItems = 'center';
    el.style.background = kind === 'endpoint' ? '#006e2e' : '#00b14f';
    el.style.color = '#fff';
    el.style.fontWeight = '800';
    el.style.fontSize = '12px';
    el.style.border = '2px solid #fff';
    el.style.boxShadow = '0 8px 20px rgba(0,0,0,.25)';
    el.style.zIndex = '5';
    return el;
  }

  function markerOffsetFor(point, index, seen) {
    const key = `${point[0].toFixed(3)},${point[1].toFixed(3)}`;
    const count = seen.get(key) || 0;
    seen.set(key, count + 1);
    if (count === 0) return [0, 0];
    const offsets = [[18, 0], [-18, 0], [0, 18], [0, -18], [14, 14], [-14, -14]];
    return offsets[(count - 1) % offsets.length];
  }

  function routePointsForMap() {
    const pickup = safePoint(state.pickup.coordinates);
    const destinations = orderedSelectedDestinations()
      .map((destination, index) => ({
        label: String(index + 1),
        kind: 'destination',
        point: safePoint(destination.coordinates),
        name: destination.name,
      }))
      .filter((item) => item.point);

    const points = [];
    if (pickup) points.push({ label: 'S', kind: 'endpoint', point: pickup, name: state.pickup.name || 'Pickup' });
    points.push(...destinations);
    if (pickup) points.push({ label: 'E', kind: 'endpoint', point: pickup, name: 'Drop-off' });
    return points;
  }

  drawMap = function drawMapRealtime(geometry) {
    const m = ensureMap();
    if (!m) return;
    if (typeof m.resize === 'function') setTimeout(() => m.resize(), 40);

    markers.forEach((marker) => marker.remove());
    markers = [];

    const routePoints = routePointsForMap();
    const rawPoints = routePoints.map((item) => item.point);

    function update() {
      clearRouteLayer();

      if (geometry && geometry.coordinates && geometry.coordinates.length) {
        m.addSource('route', {
          type: 'geojson',
          data: { type: 'Feature', properties: {}, geometry },
        });
        m.addLayer({
          id: 'route-line',
          type: 'line',
          source: 'route',
          layout: { 'line-join': 'round', 'line-cap': 'round' },
          paint: { 'line-color': '#00b14f', 'line-width': 5, 'line-opacity': 0.9 },
        });
      } else if (rawPoints.length >= 2) {
        // Visual fallback only, used when Mapbox no-ferry route has no geometry.
        m.addSource('fallback-route', {
          type: 'geojson',
          data: {
            type: 'Feature',
            properties: {},
            geometry: { type: 'LineString', coordinates: rawPoints },
          },
        });
        m.addLayer({
          id: 'fallback-route-line',
          type: 'line',
          source: 'fallback-route',
          layout: { 'line-join': 'round', 'line-cap': 'round' },
          paint: { 'line-color': '#00b14f', 'line-width': 4, 'line-opacity': 0.45, 'line-dasharray': [1.5, 1.5] },
        });
      }

      const seen = new Map();
      routePoints.forEach((item, index) => {
        const offset = markerOffsetFor(item.point, index, seen);
        const marker = new mapboxgl.Marker({ element: markerElement(item.label, item.kind), offset })
          .setLngLat(item.point)
          .setPopup(new mapboxgl.Popup({ offset: 24 }).setText(item.name || item.label))
          .addTo(m);
        markers.push(marker);
      });

      const bounds = new mapboxgl.LngLatBounds();
      if (geometry && geometry.coordinates && geometry.coordinates.length) {
        geometry.coordinates.forEach((point) => bounds.extend(point));
      }
      rawPoints.forEach((point) => bounds.extend(point));

      if (!bounds.isEmpty()) {
        m.fitBounds(bounds, { padding: 70, maxZoom: 12 });
      } else {
        m.flyTo({ center: state.pickup.coordinates, zoom: 10 });
      }
    }

    if (m.loaded()) update();
    else m.once('load', update);
  };

  previewRoute = async function previewRouteRealtime() {
    const requestId = ++routeRequestSeq;

    readState();
    renderRoute();
    state.preview = null;
    renderSummary();
    sessionStorage.setItem('custom_package_builder', JSON.stringify(state));

    if (!state.selected.length) {
      drawMap(null);
      return;
    }

    const payload = {
      pickup_location: state.pickup,
      same_as_pickup: true,
      adults: state.adults,
      children: state.children,
      destinations: state.selected.map((destination) => ({
        slug: destination.slug,
        name: destination.name,
        coordinates: destination.coordinates,
        estimated_stop_minutes: destination.estimated_stop_minutes,
        adult_ticket_price: destination.adult_ticket_price,
        child_ticket_price: destination.child_ticket_price,
        ticket_currency: destination.ticket_currency,
        ticket_required: destination.ticket_required,
      })),
      start_time: state.start_time,
      travel_style: state.travel_style,
      vehicle_tier: state.vehicle_tier,
    };

    try {
      const res = await fetch('/api/packages/custom/route-preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        cache: 'no-store',
        body: JSON.stringify(payload),
      });
      const preview = await res.json();
      if (requestId !== routeRequestSeq) return;
      state.preview = preview;
      drawMap(preview.geometry || null);
      renderSummary();
    } catch (err) {
      if (requestId !== routeRequestSeq) return;
      console.error(err);
      drawMap(null);
      renderSummary();
    }
  };

  window.addEventListener('pageshow', () => {
    if (state.selected && state.selected.length) previewRoute();
    else drawMap(null);
  });
})();
