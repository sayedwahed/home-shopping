// Google Analytics 4 (property "Home Shopping", Measurement ID G-Z0WDWPKZ3Z).
//
// Kept as an external file (not an inline <script>) so the store's strict
// Content-Security-Policy permits it: script-src 'self' plus the
// allow-listed Google hosts in app.py. gtag() queues calls into dataLayer,
// so this file works whether the gtag.js loader above it has finished
// loading yet or not.
//
// Consent Mode v2 (Option B banner, Sayed's choice 2026-12-02): analytics
// storage is DENIED by default and only granted after the visitor taps
// Accept on the cookie banner (see consent.js). A stored "granted"
// choice is restored here, before 'config', so the first page view is
// measured only for visitors who already accepted. Ad storage is never
// granted — the store runs no ads.
window.dataLayer = window.dataLayer || [];
function gtag(){dataLayer.push(arguments);}
gtag('consent', 'default', {analytics_storage: 'denied', ad_storage: 'denied'});
try {
  if (window.localStorage && localStorage.getItem('hs-consent') === 'granted') {
    gtag('consent', 'update', {analytics_storage: 'granted'});
  }
} catch (e) { /* private mode / storage blocked: stay denied */ }
gtag('js', new Date());
gtag('config', 'G-Z0WDWPKZ3Z');
