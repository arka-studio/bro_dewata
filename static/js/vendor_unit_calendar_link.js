(function () {
  function productSlugFromPath() {
    const match = window.location.pathname.match(/^\/admin\/vendor\/experiences\/([^/]+)\/edit\/?$/);
    return match ? decodeURIComponent(match[1]) : null;
  }

  function addCalendarButton() {
    const slug = productSlugFromPath();
    if (!slug || document.getElementById('unit-calendar-link')) return;

    const header = document.querySelector('.max-w-3xl .border-b');
    if (!header) return;

    const wrapper = document.createElement('div');
    wrapper.className = 'ml-auto hidden sm:flex items-center gap-2';
    wrapper.innerHTML = `
      <a id="unit-calendar-link" href="/admin/vendor/experiences/${encodeURIComponent(slug)}/calendar" class="btn-secondary !h-10 !px-5 !text-[11px] whitespace-nowrap">
        <span class="material-symbols-outlined text-[16px]">calendar_month</span>
        Manage Calendar
      </a>
    `;
    header.appendChild(wrapper);

    const mobileLink = document.createElement('a');
    mobileLink.id = 'unit-calendar-link-mobile';
    mobileLink.href = `/admin/vendor/experiences/${encodeURIComponent(slug)}/calendar`;
    mobileLink.className = 'btn-secondary w-full !h-11 sm:hidden';
    mobileLink.innerHTML = '<span class="material-symbols-outlined text-[18px]">calendar_month</span> Manage Calendar';

    const successBlock = document.querySelector('.card.!bg-primary\/10');
    const form = document.querySelector('form[action]');
    const container = document.querySelector('.max-w-3xl');
    if (container && form) {
      container.insertBefore(mobileLink, successBlock ? successBlock.nextSibling : form);
    }
  }

  document.addEventListener('DOMContentLoaded', addCalendarButton);
})();
