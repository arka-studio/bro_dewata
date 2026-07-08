(function(){
  const bookingId=document.body.dataset.bookingId;
  const groups=[...document.querySelectorAll('.payment-group-card')];
  const toggles=[...document.querySelectorAll('.payment-group-toggle')];
  const buttons=[...document.querySelectorAll('.payment-method-option')];
  const submit=document.getElementById('payment-submit');
  const voucherApply=document.getElementById('voucher-apply');
  const statusEl=document.getElementById('payment-status');
  const errorEl=document.getElementById('payment-error');
  let busy=false;
  let selectedMethod='';
  let selectedLabel='';

  function status(text){if(statusEl)statusEl.textContent=text||'';}
  function error(text){if(!errorEl)return;errorEl.textContent=text||'';errorEl.classList.toggle('hidden',!text);}
  function processing(active,id){busy=active;toggles.forEach(x=>x.disabled=active);buttons.forEach(x=>{x.disabled=active;x.classList.toggle('is-active',active&&x.dataset.paymentMethod===id);});if(submit)submit.disabled=active||!selectedMethod;}
  function selectMethod(button){selectedMethod=button.dataset.paymentMethod||'';selectedLabel=button.dataset.methodLabel||'selected';buttons.forEach(x=>x.classList.toggle('is-selected',x===button));if(submit)submit.disabled=!selectedMethod||busy;status(selectedMethod?'Selected '+selectedLabel+'. Continue when you are ready.':'');error('');}
  function openGroup(card){groups.forEach(x=>{const open=x===card;x.classList.toggle('is-open',open);const t=x.querySelector('.payment-group-toggle');if(t)t.setAttribute('aria-expanded',open?'true':'false');});}
  function go(url,fallback){window.location.href=url||fallback||'/';}
  function endpoints(){const id=encodeURIComponent(bookingId);return ['/api/bookings/'+id+'/payment-'+'intent','/api/bookings/'+id+'/snap-token'];}
  function actionOf(data){const payment=data.payment||{};const action=Object.assign({},payment.checkout_action||{},data.checkout_action||{});if(!action.type&&(action.snap_token||data.snap_token))action.type='midtrans_snap';action.snap_token=action.snap_token||data.snap_token;action.redirect_url=action.redirect_url||data.redirect_url;action.url=action.url||action.redirect_url;action.enabled_payments=action.enabled_payments||data.enabled_payments||[];return action;}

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
    if(busy)return;error('');status('Preparing '+label+' payment...');processing(true,method);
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
    toggles.forEach(toggle=>toggle.addEventListener('click',()=>{if(busy)return;const card=toggle.closest('.payment-group-card');if(card&&!card.classList.contains('is-open'))openGroup(card);}));
    buttons.forEach(button=>button.addEventListener('click',()=>{if(busy)return;const card=button.closest('.payment-group-card');if(card)openGroup(card);selectMethod(button);}));
    if(submit)submit.addEventListener('click',()=>{if(!selectedMethod||busy)return;pay(selectedMethod,selectedLabel||'selected');});
    if(voucherApply)voucherApply.addEventListener('click',()=>{if(busy)return;status('Voucher code will be checked by Bro Dewata team during confirmation.');error('');});
  });
})();
