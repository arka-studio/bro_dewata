(() => {
  function patchPackageLinks() {
    document.querySelectorAll('a[href="/#packages"], a[href="#packages"]').forEach((link) => {
      link.setAttribute('href', '/packages');
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', patchPackageLinks);
  } else {
    patchPackageLinks();
  }
})();
