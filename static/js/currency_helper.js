(function () {
  let currencyData = {
    detected_country: "ID",
    currency: "IDR",
    rates_from_idr: {
      IDR: 1,
      USD: 16200,
      AUD: 10600,
      SGD: 12100,
      EUR: 17500,
      GBP: 20500,
      JPY: 105,
      MYR: 3600
    },
    supported_currencies: [
      { code: "IDR", symbol: "Rp", label: "IDR - Rupiah", flag: "🇮🇩" },
      { code: "USD", symbol: "$", label: "USD - US Dollar", flag: "🇺🇸" },
      { code: "AUD", symbol: "A$", label: "AUD - Australian Dollar", flag: "🇦🇺" },
      { code: "SGD", symbol: "S$", label: "SGD - Singapore Dollar", flag: "🇸🇬" },
      { code: "EUR", symbol: "€", label: "EUR - Euro", flag: "🇪🇺" },
      { code: "GBP", symbol: "£", label: "GBP - British Pound", flag: "🇬🇧" },
      { code: "JPY", symbol: "¥", label: "JPY - Japanese Yen", flag: "🇯🇵" },
      { code: "MYR", symbol: "RM", label: "MYR - Malaysian Ringgit", flag: "🇲🇾" }
    ]
  };

  (function injectCurrencySelectStyles() {
    if (document.getElementById("currency-switcher-select-style")) return;
    const styleEl = document.createElement("style");
    styleEl.id = "currency-switcher-select-style";
    styleEl.textContent = `
      .currency-switcher-select {
        font-family: 'Inter', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif !important;
        font-size: 13px !important;
        font-weight: 700 !important;
        color: #111827 !important;
        -webkit-appearance: none !important;
        -moz-appearance: none !important;
        appearance: none !important;
        background-color: #ffffff !important;
        background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23006e2e' stroke-width='2.5'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M19 9l-7 7-7-7'%3E%3C/path%3E%3C/svg%3E") !important;
        background-repeat: no-repeat !important;
        background-position: right 12px center !important;
        background-size: 12px 12px !important;
        border: 1.5px solid #00b14f !important;
        border-radius: 999px !important;
        padding: 0 32px 0 14px !important;
        cursor: pointer !important;
        outline: none !important;
        display: inline-block !important;
        height: 36px !important;
        line-height: 34px !important;
        box-shadow: 0 2px 4px rgba(0,0,0,0.08) !important;
        vertical-align: middle !important;
        box-sizing: border-box !important;
        transition: border-color .2s, box-shadow .2s !important;
      }
      .currency-switcher-select:hover {
        border-color: #006e2e !important;
      }
      .currency-switcher-select:focus {
        border-color: #006e2e !important;
        box-shadow: 0 0 0 3px rgba(0,177,79,.18) !important;
      }
    `;
    document.head.appendChild(styleEl);
  })();

  function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return parts.pop().split(";").shift();
    return null;
  }

  function setCookie(name, val, days) {
    const d = new Date();
    d.setTime(d.getTime() + (days || 30) * 24 * 60 * 60 * 1000);
    document.cookie = `${name}=${val};path=/;expires=${d.toUTCString()};SameSite=Lax`;
  }

  function formatConvertedPrice(amountIdr, currencyCode, markupMultiplier) {
    if (amountIdr === null || amountIdr === undefined || amountIdr === "") return "-";
    const amt = parseFloat(amountIdr);
    if (isNaN(amt)) return String(amountIdr);

    const code = (currencyCode || currencyData.currency || "IDR").toUpperCase();
    if (code === "IDR") {
      return "Rp " + Math.round(amt).toLocaleString("id-ID");
    }

    const rateInIdr = currencyData.rates_from_idr[code] || 16200;
    const mult = parseFloat(markupMultiplier || 1.0) || 1.0;
    const converted = (amt * mult) / rateInIdr;

    const symbols = {
      USD: "$",
      AUD: "A$",
      SGD: "S$",
      EUR: "€",
      GBP: "£",
      JPY: "¥",
      MYR: "RM "
    };
    const sym = symbols[code] || (code + " ");

    if (code === "JPY") {
      return sym + Math.round(converted).toLocaleString("en-US");
    }
    return sym + converted.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function updatePagePrices() {
    const priceElements = document.querySelectorAll("[data-price-idr], [data-price-usd]");
    priceElements.forEach(el => {
      let idrVal = el.dataset.priceIdr;
      if ((idrVal === undefined || idrVal === null || idrVal === "") && el.dataset.priceUsd) {
        const usdVal = parseFloat(el.dataset.priceUsd);
        if (!isNaN(usdVal)) {
          const usdRate = (currencyData.rates_from_idr && currencyData.rates_from_idr["USD"]) ? currencyData.rates_from_idr["USD"] : 16200;
          idrVal = usdVal * usdRate;
        }
      }
      if (idrVal !== undefined && idrVal !== null && idrVal !== "") {
        let mult = el.dataset.markup ? parseFloat(el.dataset.markup) : 1.0;
        const parentContainer = el.closest("[data-service-type]");
        const serviceType = el.dataset.serviceType || (parentContainer ? parentContainer.dataset.serviceType : "") || (window.location.pathname.includes("airport-transfer") || window.location.pathname.includes("drop-off") ? "airport_transfer" : "");
        const normService = String(serviceType).toLowerCase();
        if ((normService.includes("airport") || normService.includes("drop_off") || normService.includes("transfer")) && mult === 1.0) {
          mult = 1.45;
        }
        let formatted = formatConvertedPrice(idrVal, currencyData.currency, mult);
        if (el.dataset.suffix) {
          formatted += el.dataset.suffix;
        }
        el.textContent = formatted;
      }
    });

    const selectorSelects = document.querySelectorAll(".currency-switcher-select");
    selectorSelects.forEach(sel => {
      sel.value = currencyData.currency;
    });
  }

  async function setCurrency(newCurrency) {
    currencyData.currency = newCurrency;
    setCookie("visitor_currency", newCurrency, 30);
    try {
      await fetch("/api/currency/set", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ currency: newCurrency })
      });
    } catch (e) {
      console.warn("[CurrencyHelper] Failed to sync cookie server-side:", e);
    }
    updatePagePrices();
  }

  async function initCurrency() {
    const existingCookie = getCookie("visitor_currency");

    try {
      const res = await fetch("/api/currency/info");
      if (res.ok) {
        const data = await res.json();
        if (data.ok) {
          currencyData = Object.assign(currencyData, data);
        }
      }
    } catch (err) {
      console.warn("[CurrencyHelper] Error fetching currency info:", err);
    }

    if (existingCookie && currencyData.supported_currencies.some(c => c.code === existingCookie)) {
      currencyData.currency = existingCookie;
    } else if (!existingCookie) {
      try {
        const geoRes = await fetch("https://ipapi.co/json/").catch(() => null);
        if (geoRes && geoRes.ok) {
          const geoData = await geoRes.json();
          const country = geoData.country_code || "";
          const curr = geoData.currency || "";
          if (curr && currencyData.supported_currencies.some(c => c.code === curr)) {
            setCurrency(curr);
          } else if (country && country !== "ID") {
            setCurrency("USD");
          }
        }
      } catch (geoErr) {
        console.warn("[CurrencyHelper] GeoIP fallback skipped:", geoErr);
      }
    }

    updatePagePrices();

    document.addEventListener("change", function (e) {
      if (e.target && e.target.classList.contains("currency-switcher-select")) {
        setCurrency(e.target.value);
      }
    });

    document.addEventListener("htmx:afterSwap", updatePagePrices);
    document.addEventListener("htmx:afterSettle", updatePagePrices);

    if ("MutationObserver" in window) {
      let timer = null;
      const observer = new MutationObserver(function (mutations) {
        let hasNewPrice = false;
        for (let i = 0; i < mutations.length; i++) {
          if (mutations[i].addedNodes.length > 0) {
            hasNewPrice = true;
            break;
          }
        }
        if (hasNewPrice) {
          if (timer) clearTimeout(timer);
          timer = setTimeout(updatePagePrices, 50);
        }
      });
      observer.observe(document.body, { childList: true, subtree: true });
    }
  }

  function getSkeletonHTML() {
    return `<span class="price-skeleton-loader inline-block animate-pulse" style="display:inline-block;width:64px;height:22px;background-color:#e2e8f0;border-radius:6px;vertical-align:middle;"></span>`;
  }

  window.BroCurrency = {
    init: initCurrency,
    format: formatConvertedPrice,
    skeleton: getSkeletonHTML,
    set: setCurrency,
    getData: () => currencyData
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initCurrency);
  } else {
    initCurrency();
  }
})();
