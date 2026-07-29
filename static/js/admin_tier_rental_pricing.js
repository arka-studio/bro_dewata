(function () {
  function isTierPage() {
    return window.location.pathname === '/admin/master-data/tiers';
  }

  function setField(form, name, value) {
    const field = form.querySelector(`[name="${name}"]`);
    if (field) field.value = value ?? '';
  }

  function addRentalSection(form) {
    if (!form || form.querySelector('#tier-rental-pricing-section')) return;

    const actions = form.querySelector('.pt-4.flex.gap-3');
    const section = document.createElement('div');
    section.id = 'tier-rental-pricing-section';
    section.className = 'border border-outline-variant/30 rounded-2xl p-5 space-y-4 bg-surface-container-low/20';
    section.innerHTML = `
      <p class="text-label-sm text-primary uppercase tracking-[0.2em] font-bold pb-2 border-b border-outline-variant/10">Rental Pricing</p>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div class="space-y-2">
          <label for="rental_daily_price" class="text-label-sm text-on-surface-variant uppercase tracking-widest px-1">Daily Price</label>
          <input type="number" step="any" min="0" id="rental_daily_price" name="rental_daily_price" required value="0" class="input-field w-full">
        </div>
        <div class="space-y-2">
          <label for="rental_min_days" class="text-label-sm text-on-surface-variant uppercase tracking-widest px-1">Minimum Days</label>
          <input type="number" step="1" min="1" id="rental_min_days" name="rental_min_days" required value="1" class="input-field w-full">
        </div>
        <div class="space-y-2">
          <label for="rental_deposit_amount" class="text-label-sm text-on-surface-variant uppercase tracking-widest px-1">Deposit Amount</label>
          <input type="number" step="any" min="0" id="rental_deposit_amount" name="rental_deposit_amount" required value="0" class="input-field w-full">
        </div>
        <div class="space-y-2">
          <label for="rental_delivery_fee" class="text-label-sm text-on-surface-variant uppercase tracking-widest px-1">Delivery Fee</label>
          <input type="number" step="any" min="0" id="rental_delivery_fee" name="rental_delivery_fee" required value="0" class="input-field w-full">
        </div>
      </div>
      <p class="text-[10px] text-on-surface-variant px-1 italic">Used by the public Rental page based on product transport tier.</p>
    `;

    if (actions) form.insertBefore(section, actions);
    else form.appendChild(section);
  }

  function patchFormAction(form) {
    const action = form.getAttribute('hx-post') || '';
    if (action.endsWith('/register')) {
      form.setAttribute('hx-post', action.replace('/register', '/register-with-rental'));
      return null;
    }
    if (action.endsWith('/register-with-rental')) return null;

    const updateMatch = action.match(/\/tiers\/([^/]+)\/update$/);
    if (updateMatch) {
      form.setAttribute('hx-post', action.replace('/update', '/update-with-rental'));
      return decodeURIComponent(updateMatch[1]);
    }

    const rentalUpdateMatch = action.match(/\/tiers\/([^/]+)\/update-with-rental$/);
    return rentalUpdateMatch ? decodeURIComponent(rentalUpdateMatch[1]) : null;
  }

  async function fillExistingRental(form, tierId) {
    if (!tierId) return;
    try {
      const res = await fetch(`/admin/master-data/tiers/${encodeURIComponent(tierId)}/rental-data`);
      if (!res.ok) return;
      const data = await res.json();
      const rental = data.rental || {};
      setField(form, 'rental_daily_price', rental.daily_price || 0);
      setField(form, 'rental_min_days', rental.min_days || 1);
      setField(form, 'rental_deposit_amount', rental.deposit_amount || 0);
      setField(form, 'rental_delivery_fee', rental.delivery_fee || 0);
    } catch (error) {
      console.warn('Rental pricing data could not be loaded.', error);
    }
  }

  function patchTierModal() {
    if (!isTierPage()) return;
    const modal = document.getElementById('tier-modal');
    if (!modal) return;
    const form = modal.querySelector('form[hx-post]');
    if (!form || form.dataset.rentalPatched === 'true') return;

    form.dataset.rentalPatched = 'true';
    addRentalSection(form);
    const tierId = patchFormAction(form);
    fillExistingRental(form, tierId);

    if (window.htmx) {
      window.htmx.process(form);
    }
  }

  document.addEventListener('DOMContentLoaded', patchTierModal);
  document.body.addEventListener('htmx:afterSwap', patchTierModal);
  document.body.addEventListener('htmx:afterSettle', patchTierModal);
})();
