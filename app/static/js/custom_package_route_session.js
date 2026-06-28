(() => {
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

  const boot = () => {
    addMobilePolishCss();
    markTimeUsedHead();
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, { once: true });
  } else {
    boot();
  }
})();
