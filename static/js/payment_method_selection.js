(function(){
  const bookingId=document.body.dataset.bookingId;
  const groups=[...document.querySelectorAll('.payment-group-card')];
  const toggles=[...document.querySelectorAll('.payment-group-toggle')];
  const buttons=[...document.querySelectorAll('.payment-method-option')];
  const submit=document.getElementById('payment-submit');
  const voucherApply=document.getElementById('voucher-apply');
  const statusEl=document.getElementById('payment-status');
  const errorEl=document.getElementById('payment-error');
  const countdownEl=document.getElementById('payment-countdown');
  let busy=false;
  let expired=false;
  let selectedMethod='';
  let selectedLabel='';

  function status(text){if(statusEl)statusEl.textContent=text||'';}
  function error(text){if(!errorEl)return;errorEl.textContent=text||'';errorEl.classList.toggle('hidden',!text);}
  function processing(active,id){busy=active;toggles.forEach(x=>x.disabled=active||expired);buttons.forEach(x=>{x.disabled=active||expired;x.classList.toggle('is-active',active&&x.dataset.paymentMethod===id);});if(submit)submit.disabled=active||expired||!selectedMethod;}
  function selectMethod(button){selectedMethod=button.dataset.paymentMethod||'';selectedLabel=button.dataset.methodLabel||'selected';buttons.forEach(x=>x.classList.toggle('is-selected',x===button));if(submit)submit.disabled=!selectedMethod||busy||expired;status(selectedMethod?'Selected '+selectedLabel+'. Continue when you are ready.':'');error('');}
  function openGroup(card){groups.forEach(x=>{const open=x===card;x.classList.toggle('is-open',open);const t=x.querySelector('.payment-group-toggle');if(t)t.setAttribute('aria-expanded',open?'true':'false');});}
  function go(url,fallback){window.location.href=url||fallback||'/';}
  function endpoints(){const id=encodeURIComponent(bookingId);return ['/api/bookings/'+id+'/payment-'+'intent','/api/bookings/'+id+'/snap-token'];}
  function actionOf(data){const payment=data.payment||{};const action=Object.assign({},payment.checkout_action||{},data.checkout_action||{});if(!action.type&&(action.snap_token||data.snap_token))action.type='midtrans_snap';action.snap_token=action.snap_token||data.snap_token;action.redirect_url=action.redirect_url||data.redirect_url;action.url=action.url||action.redirect_url;action.enabled_payments=action.enabled_payments||data.enabled_payments||[];return action;}
  function formatRemaining(seconds){const value=Math.max(0,Math.floor(seconds));const minutes=Math.floor(value/60);const secs=value%60;return String(minutes).padStart(2,'0')+':'+String(secs).padStart(2,'0');}
  function countdownDeadline(){
    if(!countdownEl)return Date.now()+1800*1000;
    const expires=(document.body.dataset.paymentExpiresAt||'').trim();
    if(expires){
      const parsed=Date.parse(expires);
      if(!Number.isNaN(parsed))return parsed;
    }
    const duration=Number(countdownEl.dataset.durationSeconds||1800);
    return Date.now()+(Number.isFinite(duration)&&duration>0?duration:1800)*1000;
  }
  function expirePaymentWindow(){
    expired=true;
    processing(false,selectedMethod);
    status('');
    error('Payment time has expired. Please refresh this page or reopen the booking to create a new payment session.');
  }
  function startCountdown(){
    if(!countdownEl)return;
    const deadline=countdownDeadline();
    function tick(){
      const remaining=Math.ceil((deadline-Date.now())/1000);
      countdownEl.textContent=formatRemaining(remaining);
      if(remaining<=0){expirePaymentWindow();return;}
      window.setTimeout(tick,1000);
    }
    tick();
  }

  function handle(action,data,method,label){
    if(action.type==='redirect'){status('Redirecting to secure checkout...');go(action.url,data.payment_status_url);return;}
    if(action.type==='present_to_customer'){status('Opening payment instructions...');go(data.payment_status_url);return;}
    if(action.type!=='midtrans_snap')throw new Error('Payment method did not return a usable checkout action.');
    if(!action.snap_token)throw new Error('Snap token is missing from the payment response.');
    if(!window.snap||typeof window.snap.pay!=='function')throw new Error('Secure checkout is not loaded. Please refresh the page.');
    status('Opening secure checkout for '+label+'...');
    const options={enabledPayments:action.enabled_payments,onSuccess:()=>go(data.finish_url,data.payment_status_url),onPending:()=>go(data.unfinish_url,data.payment_status_url),onError:()=>go(data.error_url,data.payment_status_url),onClose:()=>{processing(false,method);status('Payment window was closed. Choose a method again when you are ready.');}};
    if(method==='gopay')options.uiMode='auto';
    window.snap.pay(action.snap_token,options);
  }

  async function pay(method,label){
    if(busy||expired)return;error('');status('Preparing '+label+' payment...');processing(true,method);
    try{
      let response;
      for(const url of endpoints()){
        response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({payment_method:method})});
        if(response.status!==404)break;
      }
      const data=await response.json().catch(()=>({}));
      if(!response.ok||!data.ok)throw new Error(data.detail||'Failed to prepare payment.');
      handle(actionOf(data),data,method,label);
    }catch(exc){processing(false,method);status('');error(exc.message||'Something went wrong while preparing payment.');}
  }

  document.addEventListener('DOMContentLoaded',()=>{
    startCountdown();
    toggles.forEach(toggle=>toggle.addEventListener('click',()=>{if(busy)return;const card=toggle.closest('.payment-group-card');if(card&&!card.classList.contains('is-open'))openGroup(card);}));
    buttons.forEach(button=>button.addEventListener('click',()=>{if(busy||expired)return;const card=button.closest('.payment-group-card');if(card)openGroup(card);selectMethod(button);}));
    if(submit)submit.addEventListener('click',()=>{if(!selectedMethod||busy||expired)return;pay(selectedMethod,selectedLabel||'selected');});
    if(voucherApply)voucherApply.addEventListener('click',()=>{if(busy||expired)return;status('Voucher code will be checked by Bro Dewata team during confirmation.');error('');});

    if(buttons.length===1){
      const card=buttons[0].closest('.payment-group-card');
      if(card)openGroup(card);
      selectMethod(buttons[0]);
    }
  });
})();