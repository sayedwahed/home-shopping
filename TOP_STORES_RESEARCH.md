# Top 3 E-Commerce Stores — Research for Home Shopping

**Date:** 2026-11-28
**Purpose:** Study the strongest e-commerce stores in the world, find exactly what makes them strong, and take the best ideas that fit Home Shopping — a Flask affiliate store (visitors browse here, buy on AliExpress through Sayed's affiliate links; the store itself has no checkout).

**Hard limits (never violate):** no fake reviews, no fake countdowns / fake urgency, no invented data, no paid services, nothing that needs Sayed's credentials (no SMTP, no payment gateway). On-site checkout does NOT fit — purchases happen on AliExpress.

---

## The 3 picks (and why)

| # | Store | URL | Why this one |
|---|-------|-----|--------------|
| 1 | **Amazon** | amazon.com | The world's largest store and the conversion benchmark. Its product page is the most-studied sales page on the internet — recommendations, reviews, trust signals. |
| 2 | **AliExpress** | aliexpress.com | The source platform itself. Home Shopping sells AliExpress products, so AliExpress's own deals presentation (Flash Deals, Choice badge, layered discounts, Buyer Protection) is the most directly reusable playbook. |
| 3 | **Gymshark** | gymshark.com | The defining Shopify Plus DTC success story (£646M sales FY2025). Best-in-class for mobile-first UX, wishlist, quick-add, bundles and community-led shopping — the design/UX benchmark for a small store that wants to look world-class. |

**Method note:** amazon.com's homepage fetch returned almost no readable text (JS-heavy page) and aliexpress.com's fetch failed entirely (no extractable content). The Amazon and AliExpress sections below are grounded in the cited analyses and deal guides listed under Sources, not in a direct page read. Gymshark findings come from the cited Shopify case studies. Re-verify visually in a live browser before copying any exact layout.

---

## 1. Amazon — what makes it strong

### Homepage structure
- **Search-first, not hero-first.** The search bar is the hero. No big editorial banner — utility wins.
- Category tiles + a "Deals" entry point + personalized rows ("Based on your browsing history", "Top sellers in your category").
- A clear delivery promise is visible immediately ("Deliver to …") — the visitor knows shipping is handled before they browse.

### Product page — a layered architecture, not one long document
(From Digia's analysis of Amazon's embedded upsell system.)
- **Zone 1 — above the fold, zero upsell:** title, primary image, price, ratings summary, delivery promise, buy box. Amazon does NOT interrupt the primary purchase decision with add-on offers.
- **Zone 2 — just below the buy box, after the visitor has nearly decided:** "Frequently Bought Together" (one checkbox per item, one combined price), protection-plan offers.
- **Zone 3 — mid-page, confidence building:** customer reviews, A+ content (rich brand storytelling), full specifications.
- **Zone 4 — post-review, discovery:** "Customers who bought this also bought", "Similar items to consider", "Customers also viewed".
- Lesson: **the add-on that converts best reads as information, not as an offer.** Every upsell is embedded in the page the visitor is already reading — no modals, no popups.

### Deals, discounts and price
- Strikethrough old price + current price + "You save $X (Y%)" stated plainly.
- **All costs shown upfront on the product page** (shipping + import fees) — no surprise at checkout.
- Best Seller badge on the top-selling listing in each sub-category (real sales data, not a design sticker).
- Availability stated honestly ("In Stock", delivery date).

### Search and discovery
- Search with autocomplete + filters (price, rating, brand, Prime, etc.) on every results page.
- Recommendations engine: item-to-item collaborative filtering (2003 Linden/Smith/York paper). A 2017 Salesforce study of 150M sessions found the **7% of visitors who clicked recommendations drove 26% of revenue** — because those clickers were already high-intent.

### Reviews and trust
- Stars + review count **directly under the title** — the first trust signal, before any scrolling.
- Desktop hover shows the full rating breakdown (5★/4★/3★… distribution).
- Reviews are the confidence zone: photos, "verified purchase", Q&A section.

### Cart and checkout
- Inline recommendation strip inside the cart (completion bias — the visitor is already in "finish this" mode).
- 1-Click / Buy Now for returning buyers; guest checkout available.
- (On-site checkout does NOT fit Home Shopping — affiliate model.)

### Mobile UX
- Long layered page; the buy box stays thumb-friendly; image gallery with zoom (up to 9 images, first 7 visible).

### What NOT to take from Amazon
- Countdown timers / "only X left" urgency — Amazon uses them; **forbidden here** (fake FOMO).
- Subscribe & Save pre-selected as the default — the source analysis flags this as a dark pattern.
- On-site checkout, 1-Click purchase, Prime-style membership — do not fit an affiliate store.

---

## 2. AliExpress — what makes it strong

### Homepage structure — deals first
- The homepage is a **deals machine**, not a catalogue: Flash Deals, SuperDeals, Choice, and sale events are the first thing a visitor sees.
- Category navigation + a Coupon Center (all collectable coupons aggregated by category).

### Deals and discounts — layered, and shown as layers
- **Flash Deals:** 30–90% off, limited hours or until stock runs out.
- **SuperDeals:** up to 80% off, hand-picked, refreshed daily.
- **Layered discounts that stack:** store coupon + platform coupon + coins — and the page shows each layer ("extra 5% off with coins"), so the visitor sees the savings being built.
- **Choice badge:** fast shipping + free returns + quality promise, in one badge — a trust shortcut.
- Welcome deals for new shoppers (up to 90% off the first order) — a first-visit hook.
- Bundle deals: "buy more, pay less", free shipping on 3+ items.
- Mega-sale calendar (11.11 Singles' Day, Black Friday, seasonal sales) — event merchandising that gives people a reason to come back.

### Product cards — proof as numbers
- Every card shows **rating + orders count** ("4.9 | 10,000+ sold"). Social proof is a number, not a claim.
- Strikethrough old price, big % off, and the final price in large type.

### Trust signals
- **Buyer Protection stated plainly:** full refund if the order does not arrive within 30 days; $1 coupon if delivery is late.
- Seller ratings and "Top Brand" / verified-seller badges.
- Free returns on Choice items.

### Search and discovery
- Search + heavy faceting (price range, rating, orders, shipping, Choice filter).
- "Top picks for you" personalization rows.

### Engagement loops (mostly NOT transferable)
- Coins (daily check-in, tasks, games) redeemable for discounts; app-exclusive prices (5–10% lower in the app).
- These need user accounts + a currency system — **do not fit** free hosting with no accounts.

### What NOT to take from AliExpress
- Countdown timers on Flash Deals — real on AliExpress, **forbidden here** unless the discount genuinely expires (our discounts come from the API and have no expiry we can verify).
- Coins / loyalty currency — needs accounts.
- Anything that implies the store itself sells or ships — it doesn't; AliExpress does.

---

## 3. Gymshark — what makes it strong

### Homepage structure
- Full-width banners for the latest collection with one clear CTA — the new drop is the hero.
- New releases split by men / women — the visitor self-segments in one tap.
- Influencer collaborations shown full-width; recommendation widgets styled like the influencer's own lookbook/wishlist.
- **Mega menu:** categories + collections + activity (training use-cases) + "Must Haves" recommendations in one dropdown.

### Product pages
- Large, zoomable, high-quality images **and videos**; products shown in real use (athletes training), not only on a plain background.
- Color swatches + size selector showing sold-out sizes + size guide — decision support, not just options.
- Reviews broken down by **quality, value, sizing and comfort** — transparency at a glance.
- **"Get the Look" bundles** — complete-the-outfit cross-sell, styled as an outfit, not a list.
- UGC (user-generated content) beside studio shots — real customers wearing the product.

### Quick buying
- **Quick Add with variant selector straight from the product card** — no extra click to the product page.
- "Add to Bag" + "Buy Now" side by side on the product page.

### Wishlist and personalization
- Heart icon on every card and product page; wishlist with **restock notifications**; ratings visible on cards.
- "Your Edit" / "We Recommend" carousels personalized from browsing history.
- Bag shows a **progress bar toward free delivery** and recommendations that save straight to the wishlist.
- Grid / list view toggle on listing pages; promo tiles at the top of collections.

### Mobile UX (the benchmark)
- Fixed bottom navigation (discover / favorites / cart / profile) — the same pattern Home Shopping already uses.
- Mobile app as the hub: early access to drops, app-only collections, push alerts for launches, loyalty program.
- "Trending" sections and content-commerce hybrids keep people browsing.

### Community and content
- A free Training App (1,000+ workouts) feeds the Shopping App — content earns the visit, commerce closes it.
- Athlete/influencer collections turn people into a merchandising system.

### What NOT to take from Gymshark
- On-site checkout, saved payment methods, Klarna/Afterpay — do not fit.
- App-only drops / loyalty program — needs an app and accounts.
- Influencer program — needs budget and people.

---

## What Home Shopping already has (do not duplicate)

Verified in the code on 2026-11-28: search + category filter + sort (featured/newest/discount/price) + max-price filter + pagination (24/page); cart drawer (localStorage); **related products "You may also like" on the product page**; **lazy-loading images**; Deal of the Day; NEW badges; share buttons (X/Facebook/Pinterest/WhatsApp + copy link); About page; dynamic sitemap + JSON-LD; PWA (manifest + service worker); analytics + click tracking; image optimization; multi-language EN/FR/ES/AR in progress (wave 2a); admin panel.

Still missing (the gap this research fills): wishlist, compare, breadcrumbs, recently viewed, rating/"deals only" filters, dark-mode toggle, per-product SEO meta, Best Seller badges, "frequently bought together" bundles, Top Deals rails, quick-add from cards, Buy Now shortcut.

---

## Features to TAKE — prioritized

### Top 5 — implement first

**1. Wishlist (heart on cards + product page, header count, /wishlist page)**
- From: Gymshark (wishlist + restock alerts) and Amazon (lists).
- Why it fits: free, needs no account (localStorage, like the cart), gives visitors a reason to come back, and Gymshark proves it is the highest-value retention feature for a browse-heavy store. Restock alerts do NOT fit (no accounts) — the wishlist itself does.
- Effort: **small**.

**2. "Frequently bought together" / complete-the-look bundle on the product page**
- From: Amazon Zone 2 ("Frequently Bought Together") + Gymshark "Get the Look".
- Why it fits: placed just below the buy area, after the visitor has nearly decided — the highest-converting placement on the internet. For an affiliate store the "bundle" is a multi-item cart (each item still goes to AliExpress through its own link). Pairs must be genuinely complementary (same category, high rating) — never invented.
- Effort: **medium**.

**3. Best Seller / Top Rated badges + orders count on cards**
- From: Amazon (Best Seller badge) + AliExpress ("10,000+ sold" on every card).
- Why it fits: the data already exists (rating + sales/orders from the AliExpress API). A badge that says "Best Seller in Electronics" or "12,400+ sold" is honest social proof that costs nothing to show. Only ever from real API numbers — never assign a badge by hand.
- Effort: **small**.

**4. "Top Deals" and "Under $X" deal rails on the homepage**
- From: AliExpress Flash Deals / SuperDeals + Amazon Deals.
- Why it fits: Home Shopping IS a deals store — the homepage should shout the biggest real discounts instead of hiding them in a sort dropdown. Filter by discount ≥ 50% (Top Deals) and price ≤ $5 / $10 (Under $10). **No countdown timers, no fake expiry** — label them "Today's biggest discounts", which is true whenever the list is generated from live API data.
- Effort: **small**.

**5. Rating + review-count prominence on the product page**
- From: Amazon (stars + count directly under the title, distribution on hover) + Gymshark (quality/value/sizing/comfort breakdown).
- Why it fits: the API already returns rating and orders; showing "4.9 ★ · 12,400+ sold" under the title is the single cheapest trust upgrade available. Review *text* only if the API returns real reviews — never invent review text.
- Effort: **small** (display what the API gives); **medium** if a distribution breakdown is added later.

### Next — high value, still cheap

**6. Quick Add from product cards** (Gymshark). "Add to cart" directly on the card, no extra click to the product page. Fits: the cart is local, nothing is purchased here. **Small.**
**7. Breadcrumbs — Home / Category / Product** (all three stores). Helps navigation and SEO. **Small.**
**8. Per-product SEO meta + Product JSON-LD** (Amazon / Allbirds pattern). Title, description and OG image per product page. **Small.**
**9. Rating filter + "Deals only" filter** (Amazon faceted search). Extends the existing filter bar. **Small.**
**10. Recently viewed** (Amazon "based on your browsing history"). localStorage, a row on the homepage when there is history. **Small.**
**11. Cart savings summary** (adapted from Gymshark's free-delivery progress bar). A free-shipping bar does NOT fit (shipping is AliExpress-side and varies), but a "You save $X in this cart" total — computed from real old vs. new prices — is honest and motivating. **Small.**
**12. "Customers also viewed" carousel on the homepage** (Amazon Zone 4). Fits once the catalogue is large; uses the click data the store already tracks. **Medium.**
**13. Mega menu — categories + Top Deals + New arrivals in the header dropdown** (Gymshark / Amazon). Fits when the catalogue passes ~50 products. **Medium.**
**14. Value-proposition strip above the fold** (all three). One line that is already true: "Buyer Protection on AliExpress · Real discounts · New deals daily". **Small.**
**15. "Buy Now" shortcut next to Add to Cart** (Amazon 1-Click, adapted). One tap → the existing /go disclosure page → AliExpress. Keeps the legal disclosure, removes one step. **Small.**
**16. Shop-the-look / occasion collections** (Gymshark activity-led collections). Curated rows from real products: "Gifts under $10", "Gaming setup", "Home office". **Medium.**
**17. Dark-mode toggle** (not from the three — none of them lead with it). Sayed explicitly allowed dark colors; keep light sage as the default and offer dark as a choice. **Small–medium.**
**18. Product image zoom on the product page** (Amazon / Gymshark). The API gives one image per product, so zoom of that image is the cheap version; a multi-image gallery needs extra API fields. **Small** (zoom) / **medium** (gallery, later).

### Does NOT fit — explicitly excluded

| Feature | From | Why not |
|---|---|---|
| On-site checkout / 1-Click purchase | Amazon, Gymshark | Affiliate model: purchases happen on AliExpress. |
| Countdown timers / "only X left" | Amazon, AliExpress | Fake urgency is forbidden; stock counts are not reliably available from the API. |
| Coins / loyalty points | AliExpress | Needs user accounts + a currency system; no backend for it on free hosting. |
| Email capture with offers | Gymshark, Amazon | Needs SMTP credentials from Sayed; the subscribe stub exists but is blocked on that. |
| Live chat / concierge | Gymshark, luxury stores | Needs a paid service. |
| App-only drops / early access | Gymshark | Needs a mobile app. |
| Influencer / UGC program | Gymshark | Needs budget and people. |
| Pre-selected add-ons in the buy box | Amazon (Subscribe & Save) | Flagged as a dark pattern in the source analysis. |
| "Free shipping" progress bar | Gymshark | Shipping is AliExpress-side and varies per product; use the cart savings total instead (#11). |

### Ongoing — performance (all three obsess over it)
- Sub-2.5s loads: every 1s of delay costs ~7% conversion (Portent 2025, cited in the sources). Home Shopping already has optimized images + lazy-loading + PWA caching; keep new product images small as the catalogue grows to 50/day. **Ongoing, medium.**

---

## Sources (used verbatim)

- https://webmedic.com/ecommerce-website-examples
- https://www.cloudways.com/blog/top-ecommerce-websites/
- https://toimi.pro/blog/best-ecommerce-website-designs/
- https://www.digia.tech/post/amazon-embedded-upsell-strategy-ui-patterns-that-convert/
- https://ontrack.agency/2020/03/31/11-conversion-rate-optimization-tactics-you-can-steal-from-amazons-product-page/
- https://shopify.tenten.co/elevate-shopify-design-from-gymshark
- https://simicart.com/templates/gymshark-app-design-ui/
- https://www.appbrew.com/blogs/gymshark-marketing-strategy
- https://www.clerk.io/blog/shopify-fashion-store-examples-excellent-user-experience
- https://www.1digitalagency.com/best-shopify-plus-stores-2026/
- https://searchandhelp.com/find-the-best-deals-on-aliexpress/
- https://daily.slickdeals.net/stores/aliexpress-promo-code-coupons-deals/
