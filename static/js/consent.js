// Cookie-consent banner (Consent Mode v2, Option B — Sayed's choice
// 2026-12-02). The banner is hidden by default in the markup; it is
// shown only when the visitor has no stored choice. The choice is kept
// in localStorage ('hs-consent' = 'granted' | 'denied') so it persists
// across pages and visits and the banner never reappears.
//
// Accept: grant analytics storage (ad storage stays denied — the store
// runs no ads). Decline: nothing is granted; the default-denied state
// set in ga4.js simply stands. No choice is ever sent anywhere — the
// value lives only in the visitor's own browser.
(function () {
  var KEY = "hs-consent";
  var banner = document.getElementById("consentBanner");
  if (!banner) return;

  var stored = null;
  try { stored = localStorage.getItem(KEY); } catch (e) { /* stay denied */ }

  if (stored === "granted" || stored === "denied") {
    banner.classList.add("hidden");
    return;
  }

  banner.classList.remove("hidden");

  function choose(value) {
    try { localStorage.setItem(KEY, value); } catch (e) { /* private mode */ }
    if (value === "granted" && typeof window.gtag === "function") {
      window.gtag("consent", "update", {analytics_storage: "granted"});
    }
    banner.classList.add("hidden");
  }

  var accept = document.getElementById("consentAccept");
  var decline = document.getElementById("consentDecline");
  if (accept) accept.addEventListener("click", function () { choose("granted"); });
  if (decline) decline.addEventListener("click", function () { choose("denied"); });
})();
