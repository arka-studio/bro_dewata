(() => {
  let routeRequestSeq = 0;

  function clearRouteLayer() {
    if (!map) return;
    try {
      if (map.getLayer('route-line')) map.removeLayer('route-line');
      if (map.getSource('route')) map.removeSource('route');
    } catch (err) {
      console.warn('Unable to clear route layer', err);
    }
  }

  function safePoint(point) {
    if (!Array.isArray(point) || point.length < 2) return null;
    const lng = Number(point[0]);
    const lat = Number(point[1]);
    if (!Number.isFinite(lng) || !Number.isFinite(lat)) return null;
    return [lng, lat];
  }

  drawMap = function drawMapRealtime(geometry) {
    const m = ensureMap();
    if (!m) return;
    if (typeof m.resize === 'function') setTimeout(() => m.resize(), 40);

    markers.forEach((marker) => marker.remove());
    markers = [];

    const points = [
      safePoint(state.pickup.coordinates),
      ...state.selected.map((destination) => safePoint(destination.coordinates)),
      safePoint(state.pickup.coordinates),
    ].filter(Boolean);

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
      }

      points.forEach((point, index) => {
        markers.push(
          new mapboxgl.Marker({ color: index === 0 ? '#006e2e' : '#00b14f' })
            .setLngLat(point)
            .addTo(m)
        );
      });

      if (geometry && geometry.coordinates && geometry.coordinates.length) {
        const bounds = new mapboxgl.LngLatBounds();
        geometry.coordinates.forEach((point) => bounds.extend(point));
        m.fitBounds(bounds, { padding: 60, maxZoom: 12 });
      } else if (points.length) {
        const bounds = new mapboxgl.LngLatBounds();
        points.forEach((point) => bounds.extend(point));
        m.fitBounds(bounds, { padding: 60, maxZoom: 12 });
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
