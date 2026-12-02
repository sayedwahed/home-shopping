/* Home Shopping cart drawer + wishlist + recently viewed + dark mode
   (client-side only).
   Cart and wishlist live in localStorage. Checkout always happens on
   AliExpress: every cart item links to /go/<id>, the disclosure page,
   never directly to an affiliate URL. */
(function () {
  "use strict";

  var KEY = "hs-cart";
  var WISH_KEY = "hs-wishlist";
  var RECENT_KEY = "hs-recently-viewed";
  var THEME_KEY = "hs-theme";

  /* UI strings for the cart drawer, injected by the server as
     window.HS_I18N in the visitor's language (English fallback). */
  var I18N = (typeof window !== "undefined" && window.HS_I18N) || {};
  function tr(key, fallback) { return I18N[key] || fallback; }

  /* --- dark mode (wave 2b): light sage is the default; the visitor's
     choice is persisted in localStorage and applied as early as
     possible (this script runs at the end of <body>). --- */
  function currentTheme() {
    try {
      var t = localStorage.getItem(THEME_KEY);
      if (t === "dark" || t === "light") return t;
    } catch (e) {}
    return "light";
  }
  function applyTheme() {
    var theme = currentTheme();
    document.documentElement.setAttribute("data-theme", theme);
    /* Header button + the copy inside the mega menu (small screens).
       Buttons carrying data-theme-label keep their text label, which
       flips between Dark/Light mode with the theme. */
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      var icon = theme === "dark" ? "☀️" : "🌙";
      var label = theme === "dark"
        ? tr("light_mode", "Light mode") : tr("dark_mode", "Dark mode");
      btn.textContent = btn.hasAttribute("data-theme-label")
        ? icon + " " + label : icon;
      btn.setAttribute("aria-label", label);
    });
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content",
      theme === "dark" ? "#141a13" : "#4e6e4a");
  }
  applyTheme();

  function getCart() {
    try { return JSON.parse(localStorage.getItem(KEY) || "[]"); }
    catch (e) { return []; }
  }
  function setCart(c) {
    try { localStorage.setItem(KEY, JSON.stringify(c)); } catch (e) {}
    updateBadge();
  }
  function money(n) { return "$" + Number(n).toFixed(2); }

  function addToCart(item) {
    var cart = getCart();
    var found = null;
    cart.forEach(function (x) { if (x.id === item.id) found = x; });
    if (found) found.qty += 1;
    else { item.qty = 1; cart.push(item); }
    setCart(cart);
  }

  /* --- cart savings (wave 3 #11): real money only. Sums
     (old - price) * qty over cart items that actually carry an old
     price higher than the current price. Items without an old price
     (including items stored before old prices were saved) contribute
     nothing — never backfilled or guessed. Pure function, so it can
     be unit-tested outside the browser. --- */
  function cartSavings(cart) {
    var saved = 0;
    cart.forEach(function (item) {
      var old = Number(item.old);
      var price = Number(item.price) || 0;
      var qty = item.qty || 1;
      if (item.old != null && isFinite(old) && old > price) {
        saved += (old - price) * qty;
      }
    });
    return Math.round(saved * 100) / 100;
  }

  function updateBadge() {
    var n = 0;
    getCart().forEach(function (i) { n += i.qty; });
    var el = document.getElementById("cartCount");
    if (el) {
      el.style.display = n ? "flex" : "none";
      el.textContent = n;
    }
    var elM = document.getElementById("cartCountMobile");
    if (elM) {
      elM.style.display = n ? "flex" : "none";
      elM.textContent = n;
    }
  }

  /* --- wishlist (wave 2b): hearts on cards + product page, header
     count, /wishlist page. No account needed (localStorage, like the
     cart). Stored items carry the fields the JS card renderer needs. --- */
  function getWish() {
    try { return JSON.parse(localStorage.getItem(WISH_KEY) || "[]"); }
    catch (e) { return []; }
  }
  function setWish(w) {
    try { localStorage.setItem(WISH_KEY, JSON.stringify(w)); } catch (e) {}
    updateWishBadge();
    syncWishButtons();
    renderWishlist();
  }
  function isWished(id) {
    return getWish().some(function (x) { return x.id === id; });
  }
  function updateWishBadge() {
    var n = getWish().length;
    var el = document.getElementById("wishCountHead");
    if (el) {
      el.style.display = n ? "flex" : "none";
      el.textContent = n;
    }
  }
  function itemFromButton(btn) {
    return {
      id: btn.getAttribute("data-id"),
      title: btn.getAttribute("data-title") || "",
      price: parseFloat(btn.getAttribute("data-price")) || 0,
      image: btn.getAttribute("data-image") || "",
      category: btn.getAttribute("data-category") || "",
      old: parseFloat(btn.getAttribute("data-old")) || null,
      rating: parseFloat(btn.getAttribute("data-rating")) || null,
      discount: parseInt(btn.getAttribute("data-discount") || "", 10) || null,
      reviews: btn.getAttribute("data-reviews") || ""
    };
  }
  function syncWishButtons() {
    document.querySelectorAll("[data-wishlist-toggle]").forEach(function (btn) {
      var on = isWished(btn.getAttribute("data-id"));
      btn.classList.toggle("on", on);
      if (btn.classList.contains("wish-page")) {
        btn.textContent = (on ? "♥ " : "♡ ") + tr("wishlist", "Wishlist");
      } else {
        btn.textContent = on ? "♥" : "♡";
      }
      btn.setAttribute("aria-label", on
        ? tr("wishlist_remove", "Remove from wishlist")
        : tr("wishlist_add", "Add to wishlist"));
    });
  }

  /* --- JS product cards (wishlist page + recently-viewed strip). --- */
  function starsText(rating) {
    var out = "";
    var full = Math.floor(rating || 0);
    for (var i = 0; i < 5; i++) out += i < full ? "★" : "☆";
    return out;
  }
  function buildCard(it, showRemove) {
    var card = document.createElement("article");
    card.className = "card";
    var imgBox = document.createElement("div");
    imgBox.className = "img";
    var link = document.createElement("a");
    link.href = "/product/" + it.id;
    var img = document.createElement("img");
    img.src = it.image; img.alt = it.title; img.loading = "lazy";
    link.appendChild(img);
    imgBox.appendChild(link);
    if (it.discount) {
      var off = document.createElement("span");
      off.className = "badge-off";
      off.textContent = "-" + it.discount + "%";
      imgBox.appendChild(off);
    }
    card.appendChild(imgBox);
    var body = document.createElement("div");
    body.className = "body";
    if (it.category) {
      var cat = document.createElement("div");
      cat.className = "cat";
      cat.textContent = it.category;
      body.appendChild(cat);
    }
    var name = document.createElement("div");
    name.className = "name";
    var nameLink = document.createElement("a");
    nameLink.href = "/product/" + it.id;
    nameLink.textContent = it.title;
    name.appendChild(nameLink);
    body.appendChild(name);
    if (it.rating) {
      var stars = document.createElement("div");
      stars.className = "stars";
      var small = document.createElement("small");
      small.textContent = " " + it.rating + (it.reviews ? " · " + it.reviews : "");
      stars.textContent = starsText(it.rating);
      stars.appendChild(small);
      body.appendChild(stars);
    }
    var price = document.createElement("div");
    price.className = "price";
    price.textContent = money(it.price);
    if (it.old && it.old > it.price) {
      var old = document.createElement("span");
      old.className = "old";
      old.textContent = money(it.old);
      price.appendChild(old);
    }
    body.appendChild(price);
    var btns = document.createElement("div");
    btns.className = "btns";
    var det = document.createElement("a");
    det.className = "btn ghost";
    det.href = "/product/" + it.id;
    det.textContent = tr("details", "Details");
    var add = document.createElement("button");
    add.type = "button";
    add.className = "btn dark";
    add.setAttribute("data-add-to-cart", "");
    add.setAttribute("data-id", it.id);
    add.setAttribute("data-title", it.title);
    add.setAttribute("data-price", it.price);
    add.setAttribute("data-image", it.image || "");
    if (it.category) add.setAttribute("data-category", it.category);
    if (it.old) add.setAttribute("data-old", it.old);
    if (it.rating) add.setAttribute("data-rating", it.rating);
    if (it.discount) add.setAttribute("data-discount", it.discount);
    if (it.reviews) add.setAttribute("data-reviews", it.reviews);
    add.textContent = tr("add_to_cart", "Add to Cart");
    var buy = document.createElement("a");
    buy.className = "btn red";
    buy.href = "/go/" + it.id;
    buy.textContent = tr("buy_on", "Buy on AliExpress");
    btns.appendChild(det);
    btns.appendChild(add);
    btns.appendChild(buy);
    if (showRemove) {
      var rm = document.createElement("button");
      rm.type = "button";
      rm.className = "btn ghost";
      rm.textContent = tr("remove", "Remove");
      rm.addEventListener("click", function () {
        setWish(getWish().filter(function (x) { return x.id !== it.id; }));
      });
      btns.appendChild(rm);
    }
    body.appendChild(btns);
    card.appendChild(body);
    return card;
  }

  function renderWishlist() {
    var grid = document.getElementById("wishGrid");
    if (!grid) return;
    var items = getWish();
    var empty = document.getElementById("wishEmpty");
    var count = document.getElementById("wishCountText");
    if (count) {
      count.textContent =
        tr("wishlist_count", "%s items").replace("%s", items.length);
    }
    grid.innerHTML = "";
    if (!items.length) {
      if (empty) empty.style.display = "";
      return;
    }
    if (empty) empty.style.display = "none";
    items.forEach(function (it) { grid.appendChild(buildCard(it, true)); });
  }

  /* --- recently viewed (wave 2b): recorded on product pages, shown
     as a strip on the homepage when there is at least one item. --- */
  function getRecent() {
    try { return JSON.parse(localStorage.getItem(RECENT_KEY) || "[]"); }
    catch (e) { return []; }
  }
  function recordView() {
    var el = document.querySelector("[data-product-view]");
    if (!el) return;
    var item = itemFromButton(el);
    var list = getRecent().filter(function (x) { return x.id !== item.id; });
    list.unshift(item);
    list = list.slice(0, 8);
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(list)); } catch (e) {}
  }
  function renderRecent() {
    var section = document.getElementById("recentlyViewed");
    if (!section) return;
    var list = getRecent();
    if (!list.length) return;
    var grid = document.getElementById("recentGrid");
    if (!grid) return;
    list.forEach(function (it) { grid.appendChild(buildCard(it, false)); });
    section.removeAttribute("hidden");
  }

  function renderCart() {
    var box = document.getElementById("cartItems");
    if (!box) return;
    box.innerHTML = "";
    var cart = getCart();
    var total = 0;
    if (!cart.length) {
      var e = document.createElement("div");
      e.className = "empty";
      e.textContent = tr("cart_empty", "Your cart is empty — add products from the store.");
      box.appendChild(e);
    }
    cart.forEach(function (item) {
      total += item.price * item.qty;
      var row = document.createElement("div");
      row.className = "ci";
      if (item.image) {
        var im = document.createElement("img");
        im.src = item.image; im.alt = "";
        row.appendChild(im);
      }
      var mid = document.createElement("div");
      mid.style.flex = "1";
      var nm = document.createElement("div");
      nm.className = "nm";
      nm.textContent = item.title + " × " + item.qty;
      var lk = document.createElement("a");
      lk.href = "/go/" + item.id;
      lk.textContent = tr("buy_on", "Buy on AliExpress");
      lk.style.cssText = "font-size:12px;color:#4e6e4a;font-weight:bold";
      var rm = document.createElement("button");
      rm.type = "button"; rm.className = "rm"; rm.textContent = tr("remove", "Remove");
      rm.addEventListener("click", function () {
        setCart(getCart().filter(function (x) { return x.id !== item.id; }));
        renderCart();
      });
      mid.appendChild(nm);
      mid.appendChild(lk);
      mid.appendChild(document.createElement("br"));
      mid.appendChild(rm);
      var pr = document.createElement("div");
      pr.className = "pr";
      pr.textContent = money(item.price * item.qty);
      row.appendChild(mid);
      row.appendChild(pr);
      box.appendChild(row);
    });
    var totalEl = document.getElementById("cartTotal");
    if (totalEl) totalEl.textContent = money(total);
    /* Savings line (wave 3 #11): shown only when the cart really
       saves money; hidden entirely when the total saving is $0. */
    var savingsEl = document.getElementById("cartSavings");
    if (savingsEl) {
      var saved = cartSavings(cart);
      if (saved > 0) {
        savingsEl.textContent =
          tr("cart_savings", "You save %s in this cart")
            .replace("%s", money(saved));
        savingsEl.hidden = false;
      } else {
        savingsEl.textContent = "";
        savingsEl.hidden = true;
      }
    }
  }

  function openDrawer() {
    renderCart();
    document.getElementById("drawer").classList.remove("hidden");
    document.getElementById("overlay").classList.remove("hidden");
  }
  function closeDrawer() {
    document.getElementById("drawer").classList.add("hidden");
    document.getElementById("overlay").classList.add("hidden");
  }

  /* Service worker + push opt-in (systems 9-10).
     The worker caches /static/ only, never HTML. Push is explicit
     opt-in: the button below appears only when the store configured a
     VAPID public key, and only after the visitor taps it. */
  function registerServiceWorker() {
    if (!("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js").catch(function () {});
  }

  function metaContent(name) {
    var m = document.querySelector('meta[name="' + name + '"]');
    return m ? m.getAttribute("content") : "";
  }

  function urlBase64ToUint8Array(base64String) {
    var padding = "=".repeat((4 - base64String.length % 4) % 4);
    var base64 = (base64String + padding).replace(/\-/g, "+").replace(/_/g, "/");
    var raw = window.atob(base64);
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  function addPushOptIn() {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) return;
    if (!metaContent("vapid-public-key")) return; // push not configured
    var footer = document.querySelector("footer.site .foot-in");
    if (!footer) return;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn ghost";
    btn.textContent = tr("enable_notif", "Enable notifications");
    btn.style.marginTop = "10px";
    btn.addEventListener("click", function () {
      if (!("Notification" in window)) return;
      Notification.requestPermission().then(function (perm) {
        if (perm !== "granted") return;
        navigator.serviceWorker.ready.then(function (reg) {
          return reg.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: urlBase64ToUint8Array(metaContent("vapid-public-key"))
          });
        }).then(function (sub) {
          return fetch("/api/push/subscribe", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRF-Token": metaContent("csrf-token")
            },
            body: JSON.stringify(sub.toJSON())
          });
        }).then(function () {
          btn.textContent = tr("notif_on", "Notifications enabled ✓");
          btn.disabled = true;
        }).catch(function () {});
      });
    });
    footer.appendChild(btn);
  }

  document.addEventListener("DOMContentLoaded", function () {
    updateBadge();
    updateWishBadge();
    syncWishButtons();
    recordView();
    renderRecent();
    renderWishlist();
    registerServiceWorker();
    addPushOptIn();

    /* Header button + the copy inside the mega menu (small screens). */
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var next = currentTheme() === "dark" ? "light" : "dark";
        try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
        applyTheme();
      });
    });

    var cartBtn = document.getElementById("cartBtn");
    if (cartBtn) cartBtn.addEventListener("click", openDrawer);
    var cartBtnMobile = document.getElementById("cartBtnMobile");
    if (cartBtnMobile) cartBtnMobile.addEventListener("click", openDrawer);
    var closeBtn = document.getElementById("drawerClose");
    if (closeBtn) closeBtn.addEventListener("click", closeDrawer);
    var overlay = document.getElementById("overlay");
    if (overlay) overlay.addEventListener("click", closeDrawer);

    /* Mega menu (wave 3 #13): tap/click toggles — never hover-only, so
       it works on touch. Escape closes and returns focus to the
       trigger; clicking outside or tabbing away closes it too. The
       panel also opens on :hover / :focus-within via CSS on desktop. */
    var megaMenu = document.getElementById("megaMenu");
    var megaTrigger = document.getElementById("megaTrigger");
    var catsNav = document.getElementById("cats");
    function setMega(open) {
      if (!megaMenu) return;
      megaMenu.classList.toggle("open", open);
      /* Every trigger (cats-row button + header hamburger) stays
         in sync for screen readers. */
      document.querySelectorAll("[data-mega-toggle], #megaTrigger")
        .forEach(function (t) {
          t.setAttribute("aria-expanded", open ? "true" : "false");
        });
      /* Lets the panel escape the horizontally scrolling category row
         on small screens while it is open. */
      if (catsNav) catsNav.classList.toggle("menu-open", open);
    }
    if (megaTrigger && megaMenu) {
      megaTrigger.addEventListener("click", function (ev) {
        ev.stopPropagation();
        setMega(!megaMenu.classList.contains("open"));
      });
      /* Header hamburger (small screens) toggles the same panel. */
      document.querySelectorAll("[data-mega-toggle]").forEach(function (btn) {
        btn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          setMega(!megaMenu.classList.contains("open"));
        });
      });
      megaMenu.addEventListener("focusout", function (ev) {
        if (!megaMenu.contains(ev.relatedTarget)) setMega(false);
      });
      document.addEventListener("click", function (ev) {
        if (megaMenu.classList.contains("open")
            && !megaMenu.contains(ev.target)) setMega(false);
      });
    }

    /* Image zoom lightbox (wave 3 #18): any [data-zoom-trigger] on the
       product page (zoom button, plain/fallback image, showcase) opens
       the full-size product image. Close via the button, clicking the
       backdrop, or Escape; focus returns to the trigger that opened
       it. The seller video and the showcase keep working untouched —
       the video element itself is never a zoom trigger. */
    var lightbox = document.getElementById("imageLightbox");
    var lightboxImg = document.getElementById("lightboxImg");
    var lastZoomTrigger = null;
    function openLightbox(src, trigger) {
      if (!lightbox) return;
      lastZoomTrigger = trigger || null;
      if (lightboxImg && src) lightboxImg.src = src;
      lightbox.classList.remove("hidden");
      document.body.style.overflow = "hidden";
      var closeBtn = lightbox.querySelector("[data-lightbox-close]");
      if (closeBtn) closeBtn.focus();
    }
    function closeLightbox() {
      if (!lightbox || lightbox.classList.contains("hidden")) return;
      lightbox.classList.add("hidden");
      document.body.style.overflow = "";
      if (lastZoomTrigger && lastZoomTrigger.focus) {
        lastZoomTrigger.focus();
      }
      lastZoomTrigger = null;
    }
    document.querySelectorAll("[data-zoom-trigger]").forEach(function (el) {
      el.addEventListener("click", function () {
        openLightbox(el.getAttribute("data-full-image"), el);
      });
    });
    if (lightbox) {
      lightbox.addEventListener("click", function (ev) {
        if (ev.target === lightbox) closeLightbox();
      });
      lightbox.querySelectorAll("[data-lightbox-close]").forEach(function (btn) {
        btn.addEventListener("click", closeLightbox);
      });
    }
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Escape") return;
      if (lightbox && !lightbox.classList.contains("hidden")) {
        closeLightbox();
      } else if (megaMenu && megaMenu.classList.contains("open")) {
        setMega(false);
        if (megaTrigger) megaTrigger.focus();
      }
    });

    /* Quick Add (wave 3 #6): event delegation, not a one-time
       querySelectorAll — product cards also render after page load
       (wishlist / recently-viewed strips built by buildCard), and
       delegation picks those buttons up too. itemFromButton carries
       the full fields (incl. old price) into the cart. On the product
       page the button itself carries only id/title/price/image, so
       missing fields are filled from the ancestor [data-product-view]
       that holds them. */
    document.addEventListener("click", function (ev) {
      var btn = ev.target && ev.target.closest
        ? ev.target.closest("[data-add-to-cart]") : null;
      if (!btn) return;
      var item = itemFromButton(btn);
      var host = btn.closest("[data-product-view]");
      if (host) {
        var hostItem = itemFromButton(host);
        ["category", "old", "rating", "discount", "reviews"]
          .forEach(function (k) {
            if (item[k] == null || item[k] === "") item[k] = hostItem[k];
          });
      }
      addToCart(item);
      var original = btn.textContent;
      btn.textContent = tr("added", "Added to cart ✓");
      setTimeout(function () { btn.textContent = original; }, 1200);
    });

    document.querySelectorAll("[data-wishlist-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var id = btn.getAttribute("data-id");
        var wish = getWish();
        if (isWished(id)) {
          setWish(wish.filter(function (x) { return x.id !== id; }));
        } else {
          wish.push(itemFromButton(btn));
          setWish(wish);
        }
      });
    });

    /* "Frequently bought together" bundle (wave 2b): live total for
       the checked items, and "Add selected to cart". */
    var bundleBox = document.getElementById("bundleList");
    if (bundleBox) {
      var totalEl = document.getElementById("bundleTotal");
      var addBtn = document.getElementById("bundleAdd");
      var updateBundleTotal = function () {
        var total = 0;
        bundleBox.querySelectorAll("input[data-bundle-price]:checked")
          .forEach(function (cb) {
            total += parseFloat(cb.getAttribute("data-bundle-price")) || 0;
          });
        if (totalEl) totalEl.textContent = money(total);
      };
      bundleBox.addEventListener("change", updateBundleTotal);
      updateBundleTotal();
      if (addBtn) addBtn.addEventListener("click", function () {
        bundleBox.querySelectorAll("input[data-bundle-price]:checked")
          .forEach(function (cb) {
            addToCart({
              id: cb.getAttribute("data-id"),
              title: cb.getAttribute("data-title"),
              price: parseFloat(cb.getAttribute("data-bundle-price")),
              image: cb.getAttribute("data-image") || ""
            });
          });
        var original = addBtn.textContent;
        addBtn.textContent = tr("added", "Added to cart ✓");
        setTimeout(function () { addBtn.textContent = original; }, 1200);
      });
    }

    document.querySelectorAll("[data-copy-link]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var url = btn.getAttribute("data-copy-link");
        var original = btn.textContent;
        function done() {
          btn.textContent = tr("copied", "Copied!");
          setTimeout(function () { btn.textContent = original; }, 2000);
        }
        function fallback() {
          var ta = document.createElement("textarea");
          ta.value = url;
          document.body.appendChild(ta);
          ta.select();
          try { document.execCommand("copy"); done(); } catch (e) { /* no clipboard */ }
          document.body.removeChild(ta);
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(url).then(done, fallback);
        } else {
          fallback();
        }
      });
    });
  });

  /* --- product video fallback + animated showcase (product page) --- */
  /* Seller video: if it fails to load (expired auth key, removed
     file), hide the broken player and show the product image. */
  document.querySelectorAll("video[data-video-fallback]").forEach(function (vid) {
    function fallback() {
      var fb = document.getElementById(vid.getAttribute("data-video-fallback"));
      vid.style.display = "none";
      if (fb) fb.style.display = "block";
    }
    vid.addEventListener("error", fallback);
    Array.prototype.forEach.call(vid.querySelectorAll("source"), function (src) {
      src.addEventListener("error", fallback);
    });
  });

  /* Showcase: Ken Burns slideshow over the product's own images.
     Cycles frames with a crossfade + slow zoom; pauses while the
     visitor hovers it. A single image just slowly zooms (no cycling).
     Without JS the first frame stays visible as a static image. */
  document.querySelectorAll("[data-showcase]").forEach(function (box) {
    var frames = box.querySelectorAll(".show-frame");
    if (frames.length < 2) return;
    var interval = parseInt(box.getAttribute("data-interval") || "5000", 10) || 5000;
    var idx = 0, timer = null;
    function show(next) {
      frames[idx].classList.remove("on");
      idx = next;
      frames[idx].classList.add("on");
    }
    function start() {
      if (timer) return;
      timer = setInterval(function () { show((idx + 1) % frames.length); }, interval);
    }
    function stop() {
      if (timer) { clearInterval(timer); timer = null; }
    }
    box.addEventListener("mouseenter", stop);
    box.addEventListener("mouseleave", start);
    start();
  });

  /* GA4: the store's only conversion is the outbound affiliate click
     — the visitor pressing "Continue to AliExpress" on the /go
     disclosure page. Fire once, on submit, with beacon transport so
     the hit survives the redirect navigation. Guarded: if gtag is
     blocked (ad blocker) the form still submits normally. */
  var goForm = document.getElementById("goContinueForm");
  if (goForm) {
    goForm.addEventListener("submit", function () {
      if (typeof window.gtag === "function") {
        window.gtag("event", "affiliate_click", {
          product_id: goForm.getAttribute("data-product-id") || "",
          value: parseFloat(goForm.getAttribute("data-price")) || 0,
          currency: "USD",
          transport_type: "beacon"
        });
      }
    });
  }

  /* GA4: product-page view, so product-page -> affiliate-click
     conversion can be computed. The product page carries a
     [data-product-view] hook (id + sale price); guarded like the
     click handler above. */
  var pd = document.querySelector("[data-product-view]");
  if (pd && typeof window.gtag === "function") {
    window.gtag("event", "view_item", {
      items: [{
        item_id: pd.getAttribute("data-id") || "",
        price: parseFloat(pd.getAttribute("data-price")) || 0,
        currency: "USD"
      }]
    });
  }
})();
