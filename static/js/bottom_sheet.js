/**
 * Bro Dewata - Mobile Interactive Bottom Sheet Engine
 */
(function () {
  let activeSheet = null;
  let startY = 0;
  let currentY = 0;
  let isDragging = false;

  function openBottomSheet(sheetId) {
    const sheet = document.getElementById(sheetId);
    if (!sheet) return;

    // Close any currently active sheet first
    if (activeSheet && activeSheet !== sheet) {
      closeBottomSheet(activeSheet.id);
    }

    sheet.classList.add("open");
    sheet.setAttribute("aria-hidden", "false");
    document.body.classList.add("bd-sheet-open");
    activeSheet = sheet;

    // Sync active currency state if opening currency sheet
    if (sheetId === "bd-currency-sheet") {
      const currentCurr = (localStorage.getItem("preferred_currency") || "IDR").toUpperCase();
      const items = sheet.querySelectorAll(".bd-currency-option");
      items.forEach((item) => {
        const code = item.getAttribute("data-currency");
        if (code === currentCurr) {
          item.classList.add("active");
        } else {
          item.classList.remove("active");
        }
      });
    }
  }

  function closeBottomSheet(sheetId) {
    const sheet = sheetId ? document.getElementById(sheetId) : activeSheet;
    if (!sheet) return;

    sheet.classList.remove("open");
    sheet.setAttribute("aria-hidden", "true");
    
    // Reset any drag transforms
    const content = sheet.querySelector(".bd-sheet-content");
    if (content) {
      content.style.transform = "";
    }

    if (activeSheet === sheet) {
      activeSheet = null;
      document.body.classList.remove("bd-sheet-open");
    }
  }

  // Setup drag handle gestures for mobile swipe down to dismiss
  function initDragToDismiss(sheet) {
    const handle = sheet.querySelector(".bd-sheet-handle");
    const content = sheet.querySelector(".bd-sheet-content");
    if (!handle || !content) return;

    handle.addEventListener("touchstart", function (e) {
      startY = e.touches[0].clientY;
      currentY = startY;
      isDragging = true;
      content.style.transition = "none";
    }, { passive: true });

    handle.addEventListener("touchmove", function (e) {
      if (!isDragging) return;
      currentY = e.touches[0].clientY;
      const deltaY = currentY - startY;
      if (deltaY > 0) {
        content.style.transform = `translateY(${deltaY}px)`;
      }
    }, { passive: true });

    handle.addEventListener("touchend", function () {
      if (!isDragging) return;
      isDragging = false;
      content.style.transition = "transform 0.25s cubic-bezier(0.32, 0.72, 0, 1)";
      const deltaY = currentY - startY;
      if (deltaY > 80) {
        closeBottomSheet(sheet.id);
      } else {
        content.style.transform = "";
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    // Expose global methods
    window.openBottomSheet = openBottomSheet;
    window.closeBottomSheet = closeBottomSheet;

    // Attach click triggers
    document.addEventListener("click", function (e) {
      // Trigger to open sheet
      const openTrigger = e.target.closest("[data-open-sheet]");
      if (openTrigger) {
        e.preventDefault();
        const targetId = openTrigger.getAttribute("data-open-sheet");
        openBottomSheet(targetId);
        return;
      }

      // Trigger to close sheet
      const closeTrigger = e.target.closest("[data-close-sheet]");
      if (closeTrigger) {
        e.preventDefault();
        const targetId = closeTrigger.getAttribute("data-close-sheet");
        closeBottomSheet(targetId);
        return;
      }

      // Clicking on sheet backdrop
      if (e.target.classList.contains("bd-sheet-backdrop")) {
        const sheet = e.target.closest(".bd-bottom-sheet");
        if (sheet) {
          closeBottomSheet(sheet.id);
        }
      }

      // Selecting currency option inside bottom sheet
      const currencyOpt = e.target.closest(".bd-currency-option");
      if (currencyOpt) {
        e.preventDefault();
        const currencyCode = currencyOpt.getAttribute("data-currency");
        if (currencyCode) {
          // Update local storage
          localStorage.setItem("preferred_currency", currencyCode);
          
          // Update all select dropdowns on page
          const selects = document.querySelectorAll(".currency-switcher-select");
          selects.forEach((s) => {
            s.value = currencyCode;
            s.dispatchEvent(new Event("change", { bubbles: true }));
          });

          // Trigger dynamic conversion if window.currencyHelper exists
          if (window.currencyHelper && typeof window.currencyHelper.setCurrency === "function") {
            window.currencyHelper.setCurrency(currencyCode);
          }

          // Close sheet after smooth touch
          setTimeout(function () {
            closeBottomSheet("bd-currency-sheet");
          }, 150);
        }
      }
    });

    // Close on Escape key
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && activeSheet) {
        closeBottomSheet(activeSheet.id);
      }
    });

    // Initialize all sheets on page
    document.querySelectorAll(".bd-bottom-sheet").forEach(initDragToDismiss);
  });
})();
