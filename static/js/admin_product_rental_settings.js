(function () {
  if (typeof SOURCE === 'undefined' || SOURCE !== 'products') return;
  if (typeof ITEM === 'undefined' || typeof SLUG === 'undefined') return;

  const SERVICE_OPTIONS = [
    ['airport_transfer', 'Airport Transfer'],
    ['airport_dropoff', 'Airport Drop Off'],
    ['drop_off', 'Drop Off'],
    ['tour_6h', 'Tour 6H'],
    ['tour_12h', 'Tour 12H'],
    ['rental', 'Rental']
  ];

  function escapeAttr(value) {
    return String(value || '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;');
  }

  function listToText(values, fallback) {
    const list = Array.isArray(values) && values.length ? values : fallback;
    return (list || []).join('\n');
  }

  function textToList(value) {
    return String(value || '')
      .split('\n')
      .map((item) => item.trim())
      .filter(Boolean);
  }

  function numberValue(name, fallback) {
    const field = document.querySelector(`[name="${name}"]`);
    if (!field || field.value === '') return fallback;
    const value = Number(field.value);
    return Number.isFinite(value) ? value : fallback;
  }

  function insertRentalSection() {
    const mainColumn = document.querySelector('#admin-product-form .lg\\:col-span-2');
    if (!mainColumn || document.getElementById('rental-settings-section')) return;

    const serviceTypes = Array.isArray(ITEM.service_types) ? ITEM.service_types : [];
    const rental = ITEM.rental || {};
    const pricing = ITEM.pricing || {};
    const rentalPricing = pricing.rental || {};

    const serviceCheckboxes = SERVICE_OPTIONS.map(([value, label]) => {
      const checked = serviceTypes.includes(value) ? 'checked' : '';
      return `
        <label class="flex items-start gap-3 rounded-xl border border-outline-variant/30 bg-surface-container-low p-3">
          <input type="checkbox" name="service_type" value="${value}" class="w-4 h-4 mt-1" ${checked}>
          <span>
            <span class="text-label-md text-on-surface block font-bold">${label}</span>
            <span class="text-label-xs text-on-surface-variant">Enable this product for ${label}.</span>
          </span>
        </label>`;
    }).join('');

    const section = document.createElement('section');
    section.id = 'rental-settings-section';
    section.className = 'card space-y-6';
    section.innerHTML = `
      <div>
        <h2 class="text-title-medium font-bold text-on-surface">Service Types & Rental Settings</h2>
        <p class="text-label-sm text-on-surface-variant mt-1">Enable rental for this vehicle and manage rental-specific data without changing transport pricing.</p>
      </div>

      <div class="space-y-3">
        <h3 class="text-label-md font-bold text-on-surface uppercase tracking-widest">Service Types</h3>
        <div class="grid sm:grid-cols-2 gap-3">
          ${serviceCheckboxes}
        </div>
      </div>

      <div id="rental-fields-wrap" class="space-y-5 rounded-2xl border border-outline-variant/30 bg-surface-container-lowest p-5">
        <div class="flex items-center justify-between gap-3">
          <div>
            <h3 class="text-title-small font-bold text-on-surface">Rental Settings</h3>
            <p class="text-label-sm text-on-surface-variant mt-1">Used later by the public rental listing and rental booking flow.</p>
          </div>
          <span class="material-symbols-outlined text-primary">car_rental</span>
        </div>

        <div class="grid sm:grid-cols-2 gap-4">
          <label class="space-y-2">
            <span class="input-label">Rental Type</span>
            <select name="rental_type" class="input-field w-full">
              <option value="self_drive" ${rental.rental_type === 'self_drive' ? 'selected' : ''}>Self Drive</option>
              <option value="with_driver" ${rental.rental_type === 'with_driver' ? 'selected' : ''}>With Driver</option>
            </select>
          </label>
          <label class="space-y-2">
            <span class="input-label">Transmission</span>
            <select name="rental_transmission" class="input-field w-full">
              <option value="automatic" ${rental.transmission === 'automatic' ? 'selected' : ''}>Automatic</option>
              <option value="manual" ${rental.transmission === 'manual' ? 'selected' : ''}>Manual</option>
            </select>
          </label>
          <label class="space-y-2">
            <span class="input-label">Fuel</span>
            <select name="rental_fuel" class="input-field w-full">
              <option value="petrol" ${rental.fuel === 'petrol' ? 'selected' : ''}>Petrol</option>
              <option value="diesel" ${rental.fuel === 'diesel' ? 'selected' : ''}>Diesel</option>
              <option value="hybrid" ${rental.fuel === 'hybrid' ? 'selected' : ''}>Hybrid</option>
              <option value="electric" ${rental.fuel === 'electric' ? 'selected' : ''}>Electric</option>
            </select>
          </label>
          <label class="space-y-2">
            <span class="input-label">Currency</span>
            <select name="rental_currency" class="input-field w-full">
              <option value="IDR" ${(rentalPricing.currency || 'IDR') === 'IDR' ? 'selected' : ''}>IDR</option>
              <option value="USD" ${rentalPricing.currency === 'USD' ? 'selected' : ''}>USD</option>
            </select>
          </label>
          <label class="space-y-2">
            <span class="input-label">Daily Price</span>
            <input type="number" name="rental_daily_price" value="${escapeAttr(rentalPricing.daily_price || '')}" class="input-field w-full" min="0" step="1">
          </label>
          <label class="space-y-2">
            <span class="input-label">Minimum Rental Days</span>
            <input type="number" name="rental_min_days" value="${escapeAttr(rentalPricing.min_days || 1)}" class="input-field w-full" min="1" step="1">
          </label>
          <label class="space-y-2">
            <span class="input-label">Deposit Amount</span>
            <input type="number" name="rental_deposit_amount" value="${escapeAttr(rentalPricing.deposit_amount || '')}" class="input-field w-full" min="0" step="1">
          </label>
          <label class="space-y-2">
            <span class="input-label">Delivery Fee</span>
            <input type="number" name="rental_delivery_fee" value="${escapeAttr(rentalPricing.delivery_fee || '')}" class="input-field w-full" min="0" step="1">
          </label>
        </div>

        <label class="flex items-start gap-3 rounded-xl bg-surface-container p-4">
          <input type="checkbox" name="rental_available_on_request" class="w-4 h-4 mt-1" ${rental.is_available_on_request !== false ? 'checked' : ''}>
          <span>
            <span class="text-label-md text-on-surface block font-bold">Available on request</span>
            <span class="text-label-xs text-on-surface-variant">Show this unit as request-based instead of instant availability.</span>
          </span>
        </label>

        <div class="grid sm:grid-cols-2 gap-4">
          <label class="space-y-2">
            <span class="input-label">Documents Required</span>
            <textarea name="rental_documents_required" rows="5" class="input-field w-full py-4" placeholder="SIM A&#10;KTP / Passport">${escapeAttr(listToText(rental.documents_required, ['SIM A', 'KTP / Passport']))}</textarea>
          </label>
          <label class="space-y-2">
            <span class="input-label">Rental Terms</span>
            <textarea name="rental_terms" rows="5" class="input-field w-full py-4" placeholder="Price excludes fuel&#10;Unit availability will be confirmed via WhatsApp">${escapeAttr(listToText(rental.terms, ['Price excludes fuel', 'Unit availability will be confirmed via WhatsApp']))}</textarea>
          </label>
        </div>
      </div>
    `;

    const pricingSummary = mainColumn.children[1];
    if (pricingSummary) mainColumn.insertBefore(section, pricingSummary);
    else mainColumn.appendChild(section);
    bindRentalToggle();
  }

  function bindRentalToggle() {
    const rentalCheckbox = document.querySelector('input[name="service_type"][value="rental"]');
    const rentalWrap = document.getElementById('rental-fields-wrap');
    if (!rentalCheckbox || !rentalWrap) return;
    function update() {
      rentalWrap.classList.toggle('opacity-50', !rentalCheckbox.checked);
    }
    rentalCheckbox.addEventListener('change', update);
    update();
  }

  async function saveRentalSettings() {
    const status = document.getElementById('save-status');
    const serviceTypes = Array.from(document.querySelectorAll('input[name="service_type"]:checked')).map((item) => item.value);
    const payload = {
      service_types: serviceTypes,
      pricing: {
        rental: {
          currency: document.querySelector('[name="rental_currency"]')?.value || 'IDR',
          daily_price: numberValue('rental_daily_price', 0),
          min_days: numberValue('rental_min_days', 1),
          deposit_amount: numberValue('rental_deposit_amount', 0),
          delivery_fee: numberValue('rental_delivery_fee', 0)
        }
      },
      rental: {
        rental_type: document.querySelector('[name="rental_type"]')?.value || 'self_drive',
        transmission: document.querySelector('[name="rental_transmission"]')?.value || 'automatic',
        fuel: document.querySelector('[name="rental_fuel"]')?.value || 'petrol',
        documents_required: textToList(document.querySelector('[name="rental_documents_required"]')?.value),
        terms: textToList(document.querySelector('[name="rental_terms"]')?.value),
        is_available_on_request: document.querySelector('[name="rental_available_on_request"]')?.checked !== false
      }
    };

    try {
      const response = await fetch(`/api/admin/products/${SLUG}/rental-settings`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (!response.ok) throw new Error(await response.text());
      if (status) status.textContent = 'Saved product and rental settings.';
    } catch (error) {
      if (status) status.textContent = 'Rental settings save failed.';
      console.error(error);
    }
  }

  insertRentalSection();

  const form = document.getElementById('admin-product-form');
  if (form) {
    form.addEventListener('submit', function () {
      saveRentalSettings();
    });
  }
})();
