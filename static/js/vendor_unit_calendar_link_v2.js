(() => {
  const match = window.location.pathname.match(/^\/admin\/vendor\/experiences\/([^/]+)\/edit\/?$/);
  if (!match || document.getElementById('unit-calendar-link-v2')) return;

  const slug = decodeURIComponent(match[1]);
  const link = document.createElement('a');
  link.id = 'unit-calendar-link-v2';
  link.href = `/admin/vendor/experiences/${encodeURIComponent(slug)}/calendar`;
  link.textContent = 'Manage Calendar';
  link.className = 'btn-primary';
  link.style.marginLeft = 'auto';
  link.style.minHeight = '44px';
  link.style.paddingLeft = '18px';
  link.style.paddingRight = '18px';

  const header = document.querySelector('.max-w-3xl > .border-b');
  if (header) {
    header.appendChild(link);
  } else {
    link.style.position = 'fixed';
    link.style.right = '16px';
    link.style.bottom = '16px';
    link.style.zIndex = '9999';
    document.body.appendChild(link);
  }
})();
