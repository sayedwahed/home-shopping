"""Multi-language UI strings for Home Shopping (EN / FR / ES / AR).

Owner's decision (2026-11-28): the store UI is available in English
(default), French, Spanish and Arabic. Prices stay USD-only — there is
NO currency conversion anywhere on the site.

Rules:
  * UI chrome (nav, hero, buttons, footer, disclosure, About page) is
    fully translated in all 4 languages.
  * Product content (name / description / category / sales note) is
    shown in the visitor's language ONLY when the data actually has it
    (the Arabic fields come from data/products.json via db.py).
    French and Spanish product content falls back to English — product
    data is never machine-translated or invented.
  * Unknown categories fall back to the stored (English) category name.
"""

import urllib.parse

COOKIE = "hs_lang"
SUPPORTED = ("en", "fr", "es", "ar")

# code -> {label shown in the switcher, native name, text direction}
LANGUAGES = {
    "en": {"label": "EN", "name": "English", "dir": "ltr"},
    "fr": {"label": "FR", "name": "Français", "dir": "ltr"},
    "es": {"label": "ES", "name": "Español", "dir": "ltr"},
    "ar": {"label": "عربي", "name": "العربية", "dir": "rtl"},
}

# Known store categories (stored in English in the DB) -> real translations.
# Anything not in this map is shown as stored (English).
CATEGORIES = {
    "Electronics": {
        "fr": "Électronique", "es": "Electrónica", "ar": "إلكترونيات"},
    "Fashion": {
        "fr": "Mode", "es": "Moda", "ar": "موضة"},
    "Gaming": {
        "fr": "Jeux vidéo", "es": "Videojuegos", "ar": "ألعاب"},
    "Home": {
        "fr": "Maison", "es": "Hogar", "ar": "المنزل"},
    "Phone Accessories": {
        "fr": "Accessoires de téléphone", "es": "Accesorios de teléfono",
        "ar": "إكسسوارات الهواتف"},
    "Sports": {
        "fr": "Sport", "es": "Deportes", "ar": "رياضة"},
    "Beauty": {
        "fr": "Beauté", "es": "Belleza", "ar": "الجمال"},
    "Car Accessories": {
        "fr": "Accessoires auto", "es": "Accesorios para auto",
        "ar": "إكسسوارات السيارات"},
    "Toys": {
        "fr": "Jouets", "es": "Juguetes", "ar": "ألعاب وهوايات"},
    "Baby": {
        "fr": "Bébé", "es": "Bebé", "ar": "الأطفال"},
    "Pet Supplies": {
        "fr": "Animalerie", "es": "Mascotas",
        "ar": "مستلزمات الحيوانات"},
    "Office": {
        "fr": "Bureau", "es": "Oficina", "ar": "المكتب"},
    "Shoes": {
        "fr": "Chaussures", "es": "Calzado", "ar": "أحذية"},
}

STRINGS = {
    # --- head / meta -------------------------------------------------------
    "site_title": {
        "en": "Home Shopping | Hand-Picked AliExpress Deals",
        "fr": "Home Shopping | Bons plans AliExpress",
        "es": "Home Shopping | Ofertas de AliExpress",
        "ar": "هوم شوبينج | منتجات مختارة من علي إكسبريس بخصومات كبيرة",
    },
    "site_desc": {
        "en": "Home Shopping: hand-picked AliExpress products with prices in USD, big discounts and direct buy links — new deals added daily in electronics, home and fashion.",
        "fr": "Home Shopping : des produits AliExpress choisis avec soin, prix en USD, grosses réductions et liens d'achat directs — nouvelles offres chaque jour.",
        "es": "Home Shopping: productos de AliExpress elegidos a mano, precios en USD, grandes descuentos y enlaces de compra directos — nuevas ofertas cada día.",
        "ar": "هوم شوبينج: منتجات مختارة بعناية من علي إكسبريس، أسعار بالدولار، خصومات كبيرة وروابط شراء مباشرة — عروض جديدة كل يوم في الإلكترونيات والمنزل والأزياء وغيرها.",
    },
    # --- header / announcement ----------------------------------------------
    # %s = live max_discount (context processor, db.max_discount_percent).
    # Never hardcode the number here again: the daily price refresh moves
    # the maximum (73% on Dec 2, 71% on Dec 3) and a stale claim on the
    # same page as the computed "Top deals — up to N% off" rail is a
    # visible contradiction. announce_nonum is the fallback when the
    # maximum is 0 (no DB / no discounted products).
    "announce": {
        "en": "Big discounts on selected products — up to %s%% off | See the deals below",
        "fr": "Grosses réductions sur une sélection de produits — jusqu'à -%s %% | Voir les offres ci-dessous",
        "es": "Grandes descuentos en productos seleccionados — hasta %s %% de descuento | Ver las ofertas",
        "ar": "خصومات كبيرة على منتجات مختارة — حتى %s%% | شاهد العروض بالأسفل",
    },
    "announce_nonum": {
        "en": "Big discounts on selected products | See the deals below",
        "fr": "Grosses réductions sur une sélection de produits | Voir les offres ci-dessous",
        "es": "Grandes descuentos en productos seleccionados | Ver las ofertas",
        "ar": "خصومات كبيرة على منتجات مختارة | شاهد العروض بالأسفل",
    },
    "search_placeholder": {
        "en": "Search products...",
        "fr": "Rechercher des produits...",
        "es": "Buscar productos...",
        "ar": "ابحث عن منتجات...",
    },
    "search_label": {
        "en": "Search products",
        "fr": "Rechercher des produits",
        "es": "Buscar productos",
        "ar": "ابحث عن منتجات",
    },
    "cart": {
        "en": "Cart",
        "fr": "Panier",
        "es": "Carrito",
        "ar": "السلة",
    },
    "all": {
        "en": "All",
        "fr": "Tout",
        "es": "Todos",
        "ar": "الكل",
    },
    "language": {
        "en": "Language",
        "fr": "Langue",
        "es": "Idioma",
        "ar": "اللغة",
    },
    # --- footer / drawer ------------------------------------------------------
    "footer_intro": {
        "en": "Home Shopping brings you the best AliExpress deals in one place — electronics, fashion and gaming at big discounts.",
        "fr": "Home Shopping rassemble les meilleures offres AliExpress au même endroit — électronique, mode et gaming à prix réduits.",
        "es": "Home Shopping reúne las mejores ofertas de AliExpress en un solo lugar — electrónica, moda y videojuegos con grandes descuentos.",
        "ar": "هوم شوبينج يجمع لك أفضل عروض علي إكسبريس في مكان واحد — إلكترونيات وموضة وألعاب بخصومات كبيرة.",
    },
    "about_link": {
        "en": "About",
        "fr": "À propos",
        "es": "Nosotros",
        "ar": "من نحن",
    },
    "faq_link": {
        "en": "FAQ",
        "fr": "FAQ",
        "es": "Preguntas frecuentes",
        "ar": "الأسئلة الشائعة",
    },
    "blog_link": {
        "en": "Visit our Blog — deals, guides & reviews",
        "fr": "Visitez notre blog — offres, guides et avis",
        "es": "Visita nuestro blog — ofertas, guías y reseñas",
        "ar": "زوروا مدونتنا — عروض وأدلة ومراجعات",
    },
    "disclosure": {
        "en": "Links are referral links. We may earn a commission when you buy at no extra cost to you. Prices change on AliExpress.",
        "fr": "Les liens sont des liens d'affiliation. Nous pouvons toucher une commission sur vos achats, sans frais supplémentaires pour vous. Les prix peuvent changer sur AliExpress.",
        "es": "Los enlaces son enlaces de afiliado. Es posible que ganemos una comisión cuando compres, sin costo adicional para ti. Los precios pueden cambiar en AliExpress.",
        "ar": "الروابط روابط إحالة. قد نحصل على عمولة عند الشراء من غير أي تكلفة إضافية عليك. الأسعار تتغير في AliExpress.",
    },
    # --- cookie consent (Consent Mode v2, Option B — Sayed's choice
    # 2026-12-02) ------------------------------------------------------
    "consent_text": {
        "en": "We use cookies for analytics — to see which deals visitors love — and nothing else. No ads, no selling your data.",
        "fr": "Nous utilisons des cookies pour l'analyse — pour voir quelles offres plaisent aux visiteurs — et rien d'autre. Pas de publicité, pas de vente de vos données.",
        "es": "Usamos cookies para analítica — para ver qué ofertas les gustan a los visitantes — y nada más. Sin anuncios, sin vender tus datos.",
        "ar": "نستخدم ملفات تعريف الارتباط للتحليلات — لنعرف أي العروض تعجب الزوار — ولا شيء غير ذلك. لا إعلانات، ولا نبيع بياناتك.",
    },
    "consent_accept": {
        "en": "Accept",
        "fr": "Accepter",
        "es": "Aceptar",
        "ar": "موافق",
    },
    "consent_decline": {
        "en": "Decline",
        "fr": "Refuser",
        "es": "Rechazar",
        "ar": "رفض",
    },
    "drawer_title": {
        "en": "Shopping Cart",
        "fr": "Panier",
        "es": "Carrito de compras",
        "ar": "سلة التسوق",
    },
    "drawer_total": {
        "en": "Total",
        "fr": "Total",
        "es": "Total",
        "ar": "الإجمالي",
    },
    "drawer_note": {
        "en": "Payment and shipping happen on AliExpress: tap a product to complete your purchase from its deal link.",
        "fr": "Le paiement et la livraison se font sur AliExpress : touchez un produit pour finaliser votre achat via son lien d'offre.",
        "es": "El pago y el envío se realizan en AliExpress: toca un producto para completar tu compra desde su enlace de oferta.",
        "ar": "الدفع والشحن يتم على علي إكسبريس: اضغط على منتج لإتمام الشراء من رابط العرض الخاص به.",
    },
    "nav_home": {
        "en": "Home",
        "fr": "Accueil",
        "es": "Inicio",
        "ar": "الرئيسية",
    },
    "nav_categories": {
        "en": "Categories",
        "fr": "Catégories",
        "es": "Categorías",
        "ar": "الفئات",
    },
    "nav_blog": {
        "en": "Blog",
        "fr": "Blog",
        "es": "Blog",
        "ar": "المدونة",
    },
    # --- homepage -------------------------------------------------------------
    # hero_eyebrow: %s = live max_discount (see "announce" above — same
    # staleness rule; hero_eyebrow_nonum is the 0 fallback).
    "hero_eyebrow": {
        "en": "AliExpress deals · Up to %s%% off",
        "fr": "Offres AliExpress · Jusqu'à -%s %%",
        "es": "Ofertas de AliExpress · Hasta %s %% de descuento",
        "ar": "عروض علي إكسبريس · خصم حتى %s%%",
    },
    "hero_eyebrow_nonum": {
        "en": "AliExpress deals",
        "fr": "Offres AliExpress",
        "es": "Ofertas de AliExpress",
        "ar": "عروض علي إكسبريس",
    },
    "hero_title": {
        "en": "Big AliExpress Deals, Hand-Picked for You",
        "fr": "Les meilleures offres AliExpress, sélectionnées pour vous",
        "es": "Las mejores ofertas de AliExpress, elegidas para ti",
        "ar": "أفضل عروض علي إكسبريس، مختارة لك",
    },
    "hero_sub": {
        "en": "We picked the best deals from AliExpress for you: electronics, fashion and gaming — real discounts and direct buy links.",
        "fr": "Nous avons sélectionné pour vous les meilleures offres AliExpress : électronique, mode et gaming — de vraies réductions et des liens d'achat directs.",
        "es": "Elegimos las mejores ofertas de AliExpress para ti: electrónica, moda y videojuegos — descuentos reales y enlaces de compra directos.",
        "ar": "اخترنا لك أفضل العروض من علي إكسبريس: إلكترونيات وموضة وألعاب — خصومات حقيقية وروابط شراء مباشرة.",
    },
    "hero_cta": {
        "en": "Shop the deals",
        "fr": "Voir les offres",
        "es": "Ver las ofertas",
        "ar": "تسوّق العروض",
    },
    "deal_of_day": {
        "en": "Deal of the Day",
        "fr": "Offre du jour",
        "es": "Oferta del día",
        "ar": "عرض اليوم",
    },
    "off": {
        "en": "OFF",
        "fr": "DE RÉDUCTION",
        "es": "DTO.",
        "ar": "خصم",
    },
    "shop_now": {
        "en": "Shop now",
        "fr": "Voir",
        "es": "Ver ahora",
        "ar": "تسوّق الآن",
    },
    # --- reference-design mobile homepage (sage + cream mockup) -----------
    "shop_by_category": {
        "en": "Shop by Category",
        "fr": "Acheter par catégorie",
        "es": "Comprar por categoría",
        "ar": "تسوّق حسب الفئة",
    },
    "promo_title": {
        "en": "Top deals — up to %s%% off",
        "fr": "Meilleures offres — jusqu'à %s %% de réduction",
        "es": "Mejores ofertas — hasta %s %% de descuento",
        "ar": "أفضل العروض — خصم حتى %s%%",
    },
    "promo_sub": {
        "en": "Hand-picked deals from AliExpress, updated daily.",
        "fr": "Des offres choisies sur AliExpress, mises à jour chaque jour.",
        "es": "Ofertas seleccionadas de AliExpress, actualizadas a diario.",
        "ar": "عروض مختارة من علي إكسبريس، تُحدَّث يوميًا.",
    },
    "nav_explore": {
        "en": "Explore",
        "fr": "Explorer",
        "es": "Explorar",
        "ar": "استكشف",
    },
    "add_short": {
        "en": "Add",
        "fr": "Ajouter",
        "es": "Añadir",
        "ar": "أضف",
    },
    "featured": {
        "en": "Featured products",
        "fr": "Produits à la une",
        "es": "Productos destacados",
        "ar": "منتجات مميزة",
    },
    "featured_sub": {
        "en": "All products below link straight to AliExpress.",
        "fr": "Tous les produits ci-dessous renvoient directement vers AliExpress.",
        "es": "Todos los productos a continuación enlazan directamente a AliExpress.",
        "ar": "كل المنتجات بالأسفل ترتبط مباشرة بعلي إكسبريس.",
    },
    "new_arrivals": {
        "en": "New arrivals",
        "fr": "Nouveautés",
        "es": "Novedades",
        "ar": "وصل حديثاً",
    },
    "new_arrivals_sub": {
        "en": "The latest deals added to the store.",
        "fr": "Les dernières offres ajoutées à la boutique.",
        "es": "Las últimas ofertas añadidas a la tienda.",
        "ar": "أحدث العروض المضافة إلى المتجر.",
    },
    "new_badge": {
        "en": "NEW",
        "fr": "NOUVEAU",
        "es": "NUEVO",
        "ar": "جديد",
    },
    "sort_featured": {
        "en": "Sort: Featured",
        "fr": "Trier : À la une",
        "es": "Ordenar: Destacados",
        "ar": "ترتيب: المميزة",
    },
    "sort_newest": {
        "en": "Sort: Newest",
        "fr": "Trier : Nouveautés",
        "es": "Ordenar: Más recientes",
        "ar": "ترتيب: الأحدث",
    },
    "sort_discount": {
        "en": "Biggest discount",
        "fr": "Plus grosse réduction",
        "es": "Mayor descuento",
        "ar": "أكبر خصم",
    },
    "sort_popular": {
        "en": "Most popular",
        "fr": "Les plus populaires",
        "es": "Más populares",
        "ar": "الأكثر رواجًا",
    },
    "sort_price_asc": {
        "en": "Price: Low to High",
        "fr": "Prix : croissant",
        "es": "Precio: de menor a mayor",
        "ar": "السعر: من الأقل للأعلى",
    },
    "sort_price_desc": {
        "en": "Price: High to Low",
        "fr": "Prix : décroissant",
        "es": "Precio: de mayor a menor",
        "ar": "السعر: من الأعلى للأقل",
    },
    "max_price": {
        "en": "Max price",
        "fr": "Prix max",
        "es": "Precio máx.",
        "ar": "أقصى سعر",
    },
    "usd_note": {
        "en": "Prices in USD. The final price is charged on AliExpress and may vary slightly.",
        "fr": "Prix en USD. Le prix final est facturé sur AliExpress et peut varier légèrement.",
        "es": "Precios en USD. El precio final se cobra en AliExpress y puede variar ligeramente.",
        "ar": "الأسعار بالدولار الأمريكي. السعر النهائي يُحاسَب على علي إكسبريس وقد يختلف قليلاً.",
    },
    "rating_out_of_5": {
        "en": "Rating %s out of 5",
        "fr": "Note %s sur 5",
        "es": "Valoración %s de 5",
        "ar": "التقييم %s من 5",
    },
    "details": {
        "en": "Details",
        "fr": "Détails",
        "es": "Detalles",
        "ar": "التفاصيل",
    },
    "add_to_cart": {
        "en": "Add to Cart",
        "fr": "Ajouter au panier",
        "es": "Añadir al carrito",
        "ar": "أضف إلى السلة",
    },
    "buy_now": {
        "en": "Buy Now",
        "fr": "Acheter",
        "es": "Comprar ahora",
        "ar": "اشترِ الآن",
    },
    # Benchmark 2026-12-02: "How to get this deal" — the 3-step box on
    # product pages (Brad's Deals detail-page format). Every step is
    # the store's real flow; nothing is promised beyond it.
    "howto_title": {
        "en": "How to get this deal",
        "fr": "Comment profiter de cette offre",
        "es": "Cómo conseguir esta oferta",
        "ar": "كيف تحصل على هذا العرض",
    },
    "howto_1": {
        "en": "Tap “Buy Now” above.",
        "fr": "Appuyez sur « Acheter » ci-dessus.",
        "es": "Toca «Comprar ahora» arriba.",
        "ar": "اضغط «اشترِ الآن» بالأعلى.",
    },
    "howto_2": {
        "en": "You'll see a short note explaining the store may earn a commission — then continue to AliExpress.",
        "fr": "Vous verrez une courte note expliquant que la boutique peut toucher une commission — puis vous continuerez vers AliExpress.",
        "es": "Verás una nota breve que explica que la tienda puede ganar una comisión, y luego continuarás a AliExpress.",
        "ar": "ستظهر لك ملاحظة قصيرة توضح أن المتجر قد يحصل على عمولة — ثم تتابع إلى علي إكسبريس.",
    },
    "howto_3": {
        "en": "Complete your purchase on AliExpress — same price, same seller.",
        "fr": "Terminez votre achat sur AliExpress — même prix, même vendeur.",
        "es": "Completa tu compra en AliExpress: mismo precio, mismo vendedor.",
        "ar": "أكمل عملية الشراء على علي إكسبريس — نفس السعر ونفس البائع.",
    },
    "empty": {
        "en": "No products match your search.",
        "fr": "Aucun produit ne correspond à votre recherche.",
        "es": "Ningún producto coincide con tu búsqueda.",
        "ar": "لا توجد منتجات تطابق بحثك.",
    },
    "pager_prev": {
        "en": "← Previous",
        "fr": "← Précédent",
        "es": "← Anterior",
        "ar": "السابق →",
    },
    "pager_next": {
        "en": "Next →",
        "fr": "Suivant →",
        "es": "Siguiente →",
        "ar": "← التالي",
    },
    "pager_page": {
        "en": "Page %s of %s (%s products)",
        "fr": "Page %s sur %s (%s produits)",
        "es": "Página %s de %s (%s productos)",
        "ar": "صفحة %s من %s (%s منتجات)",
    },
    "trust_secure": {
        "en": "Secure payment",
        "fr": "Paiement sécurisé",
        "es": "Pago seguro",
        "ar": "دفع آمن",
    },
    "trust_secure_sub": {
        "en": "Payment is processed securely on AliExpress.",
        "fr": "Le paiement est traité en toute sécurité sur AliExpress.",
        "es": "El pago se procesa de forma segura en AliExpress.",
        "ar": "يتم الدفع بشكل آمن على علي إكسبريس.",
    },
    "trust_buyer": {
        "en": "Buyer Protection",
        "fr": "Protection des acheteurs",
        "es": "Protección al comprador",
        "ar": "حماية المشتري",
    },
    "trust_buyer_sub": {
        "en": "AliExpress Buyer Protection covers your order.",
        "fr": "La Protection des acheteurs AliExpress couvre votre commande.",
        "es": "La Protección al Comprador de AliExpress cubre tu pedido.",
        "ar": "حماية المشتري من علي إكسبريس تغطي طلبك.",
    },
    "trust_ships": {
        "en": "Ships from seller",
        "fr": "Expédié par le vendeur",
        "es": "Envío del vendedor",
        "ar": "الشحن من البائع",
    },
    "trust_ships_sub": {
        "en": "Shipping and delivery follow the seller policy on AliExpress.",
        "fr": "L'expédition et la livraison suivent la politique du vendeur sur AliExpress.",
        "es": "El envío y la entrega siguen la política del vendedor en AliExpress.",
        "ar": "الشحن والتسليم حسب سياسة البائع على علي إكسبريس.",
    },
    # --- product page -----------------------------------------------------------
    "out_of_5": {
        "en": "%s out of 5",
        "fr": "%s sur 5",
        "es": "%s de 5",
        "ar": "%s من 5",
    },
    "positive_feedback": {
        "en": "%s%% positive feedback",
        "fr": "%s %% d'avis positifs",
        "es": "%s %% de opiniones positivas",
        "ar": "تقييمات إيجابية بنسبة %s%%",
    },
    "discount_label": {
        "en": "Discount: %s%%",
        "fr": "Réduction : %s %%",
        "es": "Descuento: %s %%",
        "ar": "الخصم: %s%%",
    },
    "category_label": {
        "en": "Category: %s",
        "fr": "Catégorie : %s",
        "es": "Categoría: %s",
        "ar": "الفئة: %s",
    },
    "share": {
        "en": "Share:",
        "fr": "Partager :",
        "es": "Compartir:",
        "ar": "شارك:",
    },
    "copy_link": {
        "en": "Copy link",
        "fr": "Copier le lien",
        "es": "Copiar enlace",
        "ar": "نسخ الرابط",
    },
    "also_like": {
        "en": "You may also like",
        "fr": "Vous aimerez aussi",
        "es": "También te puede gustar",
        "ar": "قد يعجبك أيضاً",
    },
    "video_label": {
        "en": "Product video",
        "fr": "Vidéo du produit",
        "es": "Video del producto",
        "ar": "فيديو المنتج",
    },
    "showcase_label": {
        "en": "Showcase",
        "fr": "Aperçu animé",
        "es": "Presentación",
        "ar": "عرض المنتج",
    },
    # --- /go disclosure page -----------------------------------------------------
    "go_title_prefix": {
        "en": "Continue to AliExpress —",
        "fr": "Continuer vers AliExpress —",
        "es": "Continuar a AliExpress —",
        "ar": "المتابعة إلى علي إكسبريس —",
    },
    "go_meta": {
        "en": "You are about to leave Home Shopping to view %s on AliExpress.",
        "fr": "Vous êtes sur le point de quitter Home Shopping pour voir %s sur AliExpress.",
        "es": "Estás a punto de salir de Home Shopping para ver %s en AliExpress.",
        "ar": "أنت على وشك مغادرة هوم شوبينج لعرض %s على علي إكسبريس.",
    },
    "go_notice_title": {
        "en": "⚠️ Affiliate link notice",
        "fr": "⚠️ Lien d'affiliation",
        "es": "⚠️ Aviso de enlace de afiliado",
        "ar": "⚠️ تنبيه رابط الإحالة",
    },
    "go_notice_body": {
        "en": "The button below is an affiliate (referral) link. If you buy through it, Home Shopping may earn a commission at no extra cost to you. You will leave this site and complete your purchase on AliExpress, where AliExpress terms and Buyer Protection apply. Prices on AliExpress may change.",
        "fr": "Le bouton ci-dessous est un lien d'affiliation. Si vous achetez via ce lien, Home Shopping peut toucher une commission, sans frais supplémentaires pour vous. Vous quitterez ce site et finaliserez votre achat sur AliExpress, où s'appliquent les conditions et la Protection des acheteurs AliExpress. Les prix sur AliExpress peuvent changer.",
        "es": "El botón de abajo es un enlace de afiliado. Si compras a través de él, Home Shopping puede ganar una comisión sin costo adicional para ti. Saldrás de este sitio y completarás tu compra en AliExpress, donde se aplican los términos y la Protección al Comprador de AliExpress. Los precios en AliExpress pueden cambiar.",
        "ar": "الزر بالأسفل رابط إحالة (تسويق بالعمولة). إذا اشتريت من خلاله، قد تحصل هوم شوبينج على عمولة دون أي تكلفة إضافية عليك. ستغادر هذا الموقع وتكمل الشراء على علي إكسبريس، حيث تنطبق شروط علي إكسبريس وحماية المشتري. الأسعار على علي إكسبريس قد تتغير.",
    },
    "go_destination": {
        "en": "Destination: %s",
        "fr": "Destination : %s",
        "es": "Destino: %s",
        "ar": "الوجهة: %s",
    },
    "go_continue": {
        "en": "Continue to AliExpress →",
        "fr": "Continuer vers AliExpress →",
        "es": "Continuar a AliExpress →",
        "ar": "← المتابعة إلى علي إكسبريس",
    },
    "go_back": {
        "en": "← Back to product",
        "fr": "← Retour au produit",
        "es": "← Volver al producto",
        "ar": "العودة إلى المنتج →",
    },
    # --- about page ---------------------------------------------------------------
    "about_title": {
        "en": "About Home Shopping",
        "fr": "À propos de Home Shopping",
        "es": "Acerca de Home Shopping",
        "ar": "عن هوم شوبينج",
    },
    "about_meta": {
        "en": "Home Shopping: hand-picked AliExpress deals in one place — electronics, fashion and gaming at big discounts, with prices in USD.",
        "fr": "Home Shopping : des offres AliExpress choisies avec soin au même endroit — électronique, mode et gaming à prix réduits, en USD.",
        "es": "Home Shopping: ofertas de AliExpress elegidas a mano en un solo lugar — electrónica, moda y videojuegos con grandes descuentos, precios en USD.",
        "ar": "هوم شوبينج: عروض مختارة من علي إكسبريس في مكان واحد — إلكترونيات وموضة وألعاب بخصومات كبيرة، بأسعار بالدولار.",
    },
    "about_p1": {
        "en": "Home Shopping is a small store of hand-picked deals from AliExpress. We search the marketplace for electronics, fashion and gaming products with real discounts, good ratings and a lot of sales — and we list only the ones we would buy ourselves.",
        "fr": "Home Shopping est une petite boutique d'offres AliExpress choisies avec soin. Nous cherchons sur la marketplace des produits d'électronique, de mode et de gaming avec de vraies réductions, de bonnes notes et beaucoup de ventes — et nous ne listons que ceux que nous achèterions nous-mêmes.",
        "es": "Home Shopping es una pequeña tienda de ofertas de AliExpress elegidas a mano. Buscamos en el marketplace productos de electrónica, moda y videojuegos con descuentos reales, buenas valoraciones y muchas ventas — y solo publicamos los que compraríamos nosotros mismos.",
        "ar": "هوم شوبينج متجر صغير لعروض مختارة بعناية من علي إكسبريس. نبحث في السوق عن منتجات إلكترونيات وموضة وألعاب بخصومات حقيقية وتقييمات جيدة ومبيعات كثيرة — ونعرض فقط ما كنا سنشتريه لأنفسنا.",
    },
    "about_how_title": {
        "en": "How it works",
        "fr": "Comment ça marche",
        "es": "Cómo funciona",
        "ar": "كيف يعمل المتجر",
    },
    "about_how_p": {
        "en": "Every product on this store links to AliExpress. The links are referral (affiliate) links: if you buy through one, we may earn a commission — at no extra cost to you. The price you pay is the same as on AliExpress. Prices are shown in USD; the final price is charged on AliExpress and may vary slightly.",
        "fr": "Chaque produit de cette boutique renvoie vers AliExpress. Les liens sont des liens d'affiliation : si vous achetez via l'un d'eux, nous pouvons toucher une commission — sans frais supplémentaires pour vous. Le prix payé est le même que sur AliExpress. Les prix sont affichés en USD ; le prix final est facturé sur AliExpress et peut varier légèrement.",
        "es": "Cada producto de esta tienda enlaza a AliExpress. Los enlaces son enlaces de afiliado: si compras a través de uno, es posible que ganemos una comisión, sin costo adicional para ti. El precio que pagas es el mismo que en AliExpress. Los precios se muestran en USD; el precio final se cobra en AliExpress y puede variar ligeramente.",
        "ar": "كل منتج في هذا المتجر يرتبط بعلي إكسبريس. الروابط روابط إحالة (تسويق بالعمولة): إذا اشتريت من خلال أحدها، قد نحصل على عمولة — دون أي تكلفة إضافية عليك. السعر الذي تدفعه هو نفس سعر علي إكسبريس. الأسعار معروضة بالدولار؛ والسعر النهائي يُحاسَب على علي إكسبريس وقد يختلف قليلاً.",
    },
    "about_safe_title": {
        "en": "Buying safely",
        "fr": "Acheter en sécurité",
        "es": "Comprar con seguridad",
        "ar": "الشراء بأمان",
    },
    "about_safe_p": {
        "en": "Your purchase is completed on AliExpress, not on this store. Payment and shipping are handled by AliExpress and the seller, and every order is covered by AliExpress Buyer Protection. If an item does not arrive or is not as described, you can open a dispute with AliExpress.",
        "fr": "Votre achat est finalisé sur AliExpress, pas sur cette boutique. Le paiement et la livraison sont gérés par AliExpress et le vendeur, et chaque commande est couverte par la Protection des acheteurs AliExpress. Si un article n'arrive pas ou n'est pas conforme, vous pouvez ouvrir un litige auprès d'AliExpress.",
        "es": "Tu compra se completa en AliExpress, no en esta tienda. El pago y el envío los gestionan AliExpress y el vendedor, y cada pedido está cubierto por la Protección al Comprador de AliExpress. Si un artículo no llega o no es como se describe, puedes abrir una disputa con AliExpress.",
        "ar": "يتم إتمام الشراء على علي إكسبريس، وليس في هذا المتجر. الدفع والشحن من مسؤولية علي إكسبريس والبائع، وكل طلب مغطى بحماية المشتري من علي إكسبريس. إذا لم يصل المنتج أو لم يكن كما هو موصوف، يمكنك فتح نزاع مع علي إكسبريس.",
    },
    "about_new_title": {
        "en": "New deals every day",
        "fr": "De nouvelles offres chaque jour",
        "es": "Nuevas ofertas cada día",
        "ar": "عروض جديدة كل يوم",
    },
    "about_new_p": {
        "en": "New products are added automatically every day — the newest arrivals are marked NEW on the homepage. Discounts shown are real discounts from the original AliExpress price; we never invent prices, discounts or reviews.",
        "fr": "De nouveaux produits sont ajoutés automatiquement chaque jour — les nouveautés sont marquées NOUVEAU sur la page d'accueil. Les réductions affichées sont de vraies réductions par rapport au prix d'origine AliExpress ; nous n'inventons jamais ni prix, ni réductions, ni avis.",
        "es": "Se añaden productos nuevos automáticamente cada día; las novedades se marcan como NUEVO en la página principal. Los descuentos mostrados son descuentos reales sobre el precio original de AliExpress; nunca inventamos precios, descuentos ni reseñas.",
        "ar": "تُضاف منتجات جديدة تلقائياً كل يوم — وأحدث المنتجات تحمل علامة «جديد» على الصفحة الرئيسية. الخصومات المعروضة خصومات حقيقية من السعر الأصلي على علي إكسبريس؛ ولا نخترع أبداً أسعاراً أو خصومات أو مراجعات.",
    },
    "about_blog_title": {
        "en": "Our blog",
        "fr": "Notre blog",
        "es": "Nuestro blog",
        "ar": "مدونتنا",
    },
    "about_blog_p": {
        "en": "For deals, guides and reviews, visit our blog:",
        "fr": "Pour des offres, des guides et des avis, visitez notre blog :",
        "es": "Para ofertas, guías y reseñas, visita nuestro blog:",
        "ar": "للعروض والأدلة والمراجعات، زوروا مدونتنا:",
    },
    # --- privacy page ---------------------------------------------------------------
    "privacy_link": {
        "en": "Privacy Policy",
        "fr": "Politique de confidentialité",
        "es": "Política de privacidad",
        "ar": "سياسة الخصوصية",
    },
    "privacy_title": {
        "en": "Privacy Policy — Home Shopping",
        "fr": "Politique de confidentialité — Home Shopping",
        "es": "Política de privacidad — Home Shopping",
        "ar": "سياسة الخصوصية — هوم شوبينج",
    },
    "privacy_meta": {
        "en": "How Home Shopping handles your data: what we collect (and what we never collect), cookies, affiliate links and contact.",
        "fr": "Comment Home Shopping traite vos données : ce que nous collectons (et ce que nous ne collectons jamais), cookies, liens d'affiliation et contact.",
        "es": "Cómo trata Home Shopping tus datos: qué recopilamos (y qué nunca recopilamos), cookies, enlaces de afiliado y contacto.",
        "ar": "كيف يتعامل هوم شوبينج مع بياناتك: ما الذي نجمعه (وما الذي لا نجمعه أبداً)، وملفات تعريف الارتباط، وروابط الإحالة، والتواصل.",
    },
    # --- terms page -------------------------------------------------------------------
    "terms_link": {
        "en": "Terms of Service",
        "fr": "Conditions d'utilisation",
        "es": "Términos de servicio",
        "ar": "شروط الاستخدام",
    },
    "terms_title": {
        "en": "Terms of Service — Home Shopping",
        "fr": "Conditions d'utilisation — Home Shopping",
        "es": "Términos de servicio — Home Shopping",
        "ar": "شروط الاستخدام — هوم شوبينج",
    },
    "terms_meta": {
        "en": "The terms for using Home Shopping: an affiliate deals showcase — no checkout or payments on this store, links go to AliExpress, prices in USD.",
        "fr": "Les conditions d'utilisation de Home Shopping : une vitrine d'offres affiliées — aucun paiement sur ce site, les liens mènent vers AliExpress, prix en USD.",
        "es": "Los términos de uso de Home Shopping: una tienda de ofertas de afiliados — sin pagos en esta tienda, los enlaces van a AliExpress, precios en USD.",
        "ar": "شروط استخدام هوم شوبينج: متجر عروض تابع — لا دفع في هذا المتجر، الروابط تؤدي إلى AliExpress، والأسعار بالدولار الأمريكي.",
    },
    # --- TikTok callback page ---------------------------------------------------------
    "tiktok_callback_title": {
        "en": "TikTok Authorization — Home Shopping",
        "fr": "Autorisation TikTok — Home Shopping",
        "es": "Autorización de TikTok — Home Shopping",
        "ar": "تفويض تيك توك — هوم شوبينج",
    },
    "tiktok_callback_meta": {
        "en": "TikTok authorization completed. Return to the Home Shopping store.",
        "fr": "Autorisation TikTok terminée. Retournez à la boutique Home Shopping.",
        "es": "Autorización de TikTok completada. Vuelve a la tienda Home Shopping.",
        "ar": "اكتمل تفويض تيك توك. عُد إلى متجر هوم شوبينج.",
    },
    # --- subscribe / message / 404 --------------------------------------------------
    "subscribe_title": {
        "en": "Subscribe to deal alerts",
        "fr": "S'abonner aux alertes offres",
        "es": "Suscribirse a alertas de ofertas",
        "ar": "اشترك في تنبيهات العروض",
    },
    "subscribe_meta": {
        "en": "Subscribe to Home Shopping deal alerts. Double opt-in: we send a confirmation email first.",
        "fr": "Abonnez-vous aux alertes offres de Home Shopping. Double confirmation : nous envoyons d'abord un e-mail de confirmation.",
        "es": "Suscríbete a las alertas de ofertas de Home Shopping. Doble confirmación: primero enviamos un correo de confirmación.",
        "ar": "اشترك في تنبيهات عروض هوم شوبينج. تأكيد مزدوج: نرسل أولاً بريداً للتأكيد.",
    },
    "subscribe_sub": {
        "en": "One email when a good deal appears. We never share your address. Every email carries an unsubscribe link, and we only email addresses that confirmed their subscription.",
        "fr": "Un e-mail quand une bonne offre apparaît. Nous ne partageons jamais votre adresse. Chaque e-mail contient un lien de désinscription, et nous n'écrivons qu'aux adresses ayant confirmé leur abonnement.",
        "es": "Un correo cuando aparece una buena oferta. Nunca compartimos tu dirección. Cada correo incluye un enlace para cancelar la suscripción, y solo escribimos a direcciones que confirmaron su suscripción.",
        "ar": "بريد واحد عندما يظهر عرض جيد. لا نشارك عنوانك أبداً. كل بريد يحمل رابط إلغاء اشتراك، ولا نراسل إلا العناوين التي أكدت اشتراكها.",
    },
    "email_label": {
        "en": "Email address",
        "fr": "Adresse e-mail",
        "es": "Correo electrónico",
        "ar": "عنوان البريد الإلكتروني",
    },
    "subscribe_btn": {
        "en": "Subscribe",
        "fr": "S'abonner",
        "es": "Suscribirse",
        "ar": "اشترك",
    },
    "sub_invalid_email": {
        "en": "Please enter a valid email address.",
        "fr": "Veuillez saisir une adresse e-mail valide.",
        "es": "Introduce una dirección de correo válida.",
        "ar": "من فضلك أدخل عنوان بريد إلكتروني صحيح.",
    },
    "sub_already": {
        "en": "This email is already subscribed.",
        "fr": "Cette adresse e-mail est déjà abonnée.",
        "es": "Este correo ya está suscrito.",
        "ar": "هذا البريد مشترك بالفعل.",
    },
    "sub_sent": {
        "en": "Thanks! A confirmation email was sent to %s. Open the link inside it to confirm.",
        "fr": "Merci ! Un e-mail de confirmation a été envoyé à %s. Ouvrez le lien qu'il contient pour confirmer.",
        "es": "¡Gracias! Se envió un correo de confirmación a %s. Abre el enlace que contiene para confirmar.",
        "ar": "شكراً! تم إرسال بريد تأكيد إلى %s. افتح الرابط الموجود فيه للتأكيد.",
    },
    "sub_save_fail": {
        "en": "Your address was saved, but the confirmation email could not be sent (%s). Please try again later.",
        "fr": "Votre adresse a été enregistrée, mais l'e-mail de confirmation n'a pas pu être envoyé (%s). Veuillez réessayer plus tard.",
        "es": "Tu dirección se guardó, pero no se pudo enviar el correo de confirmación (%s). Inténtalo de nuevo más tarde.",
        "ar": "تم حفظ عنوانك، لكن تعذّر إرسال بريد التأكيد (%s). حاول مرة أخرى لاحقاً.",
    },
    "sub_not_configured": {
        "en": "Email sending is not configured on this store yet, so no confirmation email was sent. Your address was saved as pending — it will be confirmed once email sending is enabled.",
        "fr": "L'envoi d'e-mails n'est pas encore configuré sur cette boutique, donc aucun e-mail de confirmation n'a été envoyé. Votre adresse a été enregistrée en attente — elle sera confirmée une fois l'envoi d'e-mails activé.",
        "es": "El envío de correo aún no está configurado en esta tienda, por lo que no se envió ningún correo de confirmación. Tu dirección quedó guardada como pendiente; se confirmará cuando se active el envío de correo.",
        "ar": "إرسال البريد غير مُعدّ في هذا المتجر بعد، لذا لم يُرسَل بريد تأكيد. تم حفظ عنوانك كمعلّق — وسيتم تأكيده فور تفعيل إرسال البريد.",
    },
    # Free email capture (2026-12-02, last benchmark item): no SMTP, so
    # the address is saved confirmed straight away (capture-only).
    "sub_captured": {
        "en": "Thanks — you're on the list. You'll be first to hear about the best deals.",
        "fr": "Merci — vous êtes sur la liste. Vous serez le premier informé des meilleures offres.",
        "es": "Gracias — ya estás en la lista. Serás el primero en enterarte de las mejores ofertas.",
        "ar": "شكراً — تمت إضافتك إلى القائمة. ستكون أول من يعرف عن أفضل العروض.",
    },
    "sub_form_title": {
        "en": "Get the best deals in your inbox",
        "fr": "Recevez les meilleures offres par e-mail",
        "es": "Recibe las mejores ofertas en tu correo",
        "ar": "احصل على أفضل العروض في بريدك",
    },
    "sub_form_sub": {
        "en": "One short email when a great deal lands — no spam, unsubscribe anytime.",
        "fr": "Un court e-mail quand une belle offre arrive — pas de spam, désinscription à tout moment.",
        "es": "Un correo corto cuando llegue una gran oferta — sin spam, cancela cuando quieras.",
        "ar": "رسالة قصيرة عند وصول عرض رائع — بلا إزعاج، ويمكنك إلغاء الاشتراك في أي وقت.",
    },
    "confirm_ok_title": {
        "en": "Subscription confirmed",
        "fr": "Abonnement confirmé",
        "es": "Suscripción confirmada",
        "ar": "تم تأكيد الاشتراك",
    },
    "confirm_ok_msg": {
        "en": "Thanks — your subscription is confirmed. You will only get deal alerts, and every email carries an unsubscribe link.",
        "fr": "Merci — votre abonnement est confirmé. Vous ne recevrez que des alertes offres, et chaque e-mail contient un lien de désinscription.",
        "es": "Gracias — tu suscripción está confirmada. Solo recibirás alertas de ofertas, y cada correo incluye un enlace para cancelar la suscripción.",
        "ar": "شكراً — تم تأكيد اشتراكك. ستصلك تنبيهات العروض فقط، وكل بريد يحمل رابط إلغاء اشتراك.",
    },
    "confirm_fail_title": {
        "en": "Confirmation failed",
        "fr": "Échec de la confirmation",
        "es": "Error de confirmación",
        "ar": "فشل التأكيد",
    },
    "confirm_fail_msg": {
        "en": "This confirmation link is invalid or has expired. Please subscribe again to get a fresh link.",
        "fr": "Ce lien de confirmation est invalide ou a expiré. Veuillez vous abonner à nouveau pour recevoir un nouveau lien.",
        "es": "Este enlace de confirmación no es válido o ha caducado. Suscríbete de nuevo para recibir un enlace nuevo.",
        "ar": "رابط التأكيد هذا غير صالح أو منتهي الصلاحية. اشترك مرة أخرى للحصول على رابط جديد.",
    },
    "unsub_ok_title": {
        "en": "Unsubscribed",
        "fr": "Désabonné",
        "es": "Suscripción cancelada",
        "ar": "تم إلغاء الاشتراك",
    },
    "unsub_ok_msg": {
        "en": "You have been unsubscribed. No more emails will be sent to this address.",
        "fr": "Vous avez été désabonné. Plus aucun e-mail ne sera envoyé à cette adresse.",
        "es": "Te has dado de baja. No se enviarán más correos a esta dirección.",
        "ar": "تم إلغاء اشتراكك. لن تُرسَل أي رسائل أخرى إلى هذا العنوان.",
    },
    "unsub_fail_title": {
        "en": "Unsubscribe failed",
        "fr": "Échec de la désinscription",
        "es": "Error al cancelar la suscripción",
        "ar": "فشل إلغاء الاشتراك",
    },
    "unsub_fail_msg": {
        "en": "This unsubscribe link is invalid or was already used.",
        "fr": "Ce lien de désinscription est invalide ou a déjà été utilisé.",
        "es": "Este enlace de cancelación no es válido o ya fue utilizado.",
        "ar": "رابط إلغاء الاشتراك هذا غير صالح أو تم استخدامه من قبل.",
    },
    "notfound_title": {
        "en": "Page not found",
        "fr": "Page introuvable",
        "es": "Página no encontrada",
        "ar": "الصفحة غير موجودة",
    },
    "notfound_p": {
        "en": "The page you are looking for does not exist or was moved.",
        "fr": "La page que vous cherchez n'existe pas ou a été déplacée.",
        "es": "La página que buscas no existe o fue movida.",
        "ar": "الصفحة التي تبحث عنها غير موجودة أو تم نقلها.",
    },
    "back_to_store": {
        "en": "Back to the store",
        "fr": "Retour à la boutique",
        "es": "Volver a la tienda",
        "ar": "العودة إلى المتجر",
    },
    "back_to_store_arrow": {
        "en": "← Back to the store",
        "fr": "← Retour à la boutique",
        "es": "← Volver a la tienda",
        "ar": "العودة إلى المتجر →",
    },
    # --- wave 2b: wishlist / best seller / rails / bundle / filters / dark mode / recently viewed ---
    "view_deal": {
        "en": "View deal →",
        "fr": "Voir l'offre →",
        "es": "Ver la oferta →",
        "ar": "← شاهد العرض",
    },
    "wishlist": {
        "en": "Wishlist",
        "fr": "Liste de souhaits",
        "es": "Lista de deseos",
        "ar": "قائمة الأمنيات",
    },
    "wishlist_empty": {
        "en": "Your wishlist is empty — tap the heart on any product to save it here.",
        "fr": "Votre liste de souhaits est vide — touchez le cœur d'un produit pour l'enregistrer ici.",
        "es": "Tu lista de deseos está vacía — toca el corazón de un producto para guardarlo aquí.",
        "ar": "قائمة أمنياتك فارغة — اضغط على القلب في أي منتج لحفظه هنا.",
    },
    "wishlist_add": {
        "en": "Add to wishlist",
        "fr": "Ajouter aux favoris",
        "es": "Añadir a la lista de deseos",
        "ar": "أضف إلى قائمة الأمنيات",
    },
    "wishlist_remove": {
        "en": "Remove from wishlist",
        "fr": "Retirer de la liste de souhaits",
        "es": "Quitar de la lista de deseos",
        "ar": "أزل من قائمة الأمنيات",
    },
    "wishlist_count": {
        "en": "%s items",
        "fr": "%s articles",
        "es": "%s artículos",
        "ar": "%s منتجات",
    },
    "best_seller": {
        "en": "Best Seller",
        "fr": "Meilleure vente",
        "es": "Más vendido",
        "ar": "الأكثر مبيعاً",
    },
    "top_deals": {
        "en": "Top Deals",
        "fr": "Meilleures offres",
        "es": "Mejores ofertas",
        "ar": "أفضل العروض",
    },
    "top_deals_sub": {
        "en": "Today's biggest discounts — real prices from AliExpress.",
        "fr": "Les plus grosses réductions du jour — de vrais prix AliExpress.",
        "es": "Los mayores descuentos de hoy — precios reales de AliExpress.",
        "ar": "أكبر خصومات اليوم — أسعار حقيقية من علي إكسبريس.",
    },
    # US Stores section (Dec 4, 2026): hand-picked top US products sold
    # on Walmart / Amazon. Promotion only — no affiliate links yet.
    "us_stores_title": {
        "en": "Shop US Stores",
        "fr": "Boutiques américaines",
        "es": "Tiendas de EE. UU.",
        "ar": "تسوّق من المتاجر الأمريكية",
    },
    "us_stores_sub": {
        "en": "Top products Americans buy on Walmart and Amazon — the same type, for less, on AliExpress.",
        "fr": "Les produits les plus achetés par les Américains sur Walmart et Amazon — le même type, moins cher, sur AliExpress.",
        "es": "Los productos más comprados por los estadounidenses en Walmart y Amazon — el mismo tipo, más barato, en AliExpress.",
        "ar": "أكثر المنتجات التي يشتريها الأمريكيون من وولمارت وأمازون — نفس النوع، بسعر أقل، على علي إكسبريس.",
    },
    "us_stores_compare": {
        "en": "Same type on AliExpress for",
        "fr": "Même type sur AliExpress pour",
        "es": "Mismo tipo en AliExpress por",
        "ar": "نفس النوع على علي إكسبريس بسعر",
    },
    "us_stores_buy_walmart": {
        "en": "Buy on Walmart",
        "fr": "Acheter sur Walmart",
        "es": "Comprar en Walmart",
        "ar": "اشترِ من وولمارت",
    },
    "us_stores_buy_amazon": {
        "en": "Buy on Amazon",
        "fr": "Acheter sur Amazon",
        "es": "Comprar en Amazon",
        "ar": "اشترِ من أمازون",
    },
    "us_stores_prices_note": {
        "en": "US prices checked Dec 4, 2026 — they can change on the retailer's site.",
        "fr": "Prix américains vérifiés le 4 déc. 2026 — ils peuvent changer sur le site du vendeur.",
        "es": "Precios de EE. UU. verificados el 4 dic. 2026 — pueden cambiar en el sitio del vendedor.",
        "ar": "الأسعار الأمريكية تم التحقق منها في 4 ديسمبر 2026 — وقد تتغير على موقع المتجر.",
    },
    # Benchmark 2026-12-02: /deals landing page (Amazon Today's Deals /
    # Slickdeals FrontPage format) — the full list behind the Top Deals
    # rail, 50% off or more, sorted by discount. The count in deals_sub
    # is the page's real product count, formatted by the template.
    "deals_title": {
        "en": "Today's Biggest Discounts",
        "fr": "Les plus grosses réductions du jour",
        "es": "Los mayores descuentos de hoy",
        "ar": "أكبر خصومات اليوم",
    },
    "deals_sub": {
        "en": "%s deals at 50%% off or more — real prices from AliExpress, checked daily.",
        "fr": "%s offres à -50 %% ou plus — de vrais prix AliExpress, vérifiés chaque jour.",
        "es": "%s ofertas con 50 %% o más de descuento — precios reales de AliExpress, revisados a diario.",
        "ar": "%s عروض بخصم 50%% أو أكثر — أسعار حقيقية من علي إكسبريس، تُراجَع يوميًا.",
    },
    "deals_empty": {
        "en": "No 50%+ deals right now — new deals arrive daily, check back tomorrow.",
        "fr": "Aucune offre à -50 % pour le moment — de nouvelles offres arrivent chaque jour, revenez demain.",
        "es": "No hay ofertas de 50 % o más por ahora: llegan ofertas nuevas cada día, vuelve mañana.",
        "ar": "لا توجد عروض بخصم 50% أو أكثر الآن — عروض جديدة تصل كل يوم، عُد غدًا.",
    },
    # Benchmark 2026-12-02: "How we pick every deal" (Slickdeals
    # editorial verification / Brad's Deals hand-picked format). The
    # four checks ARE the finder's BALANCED filter — rating, orders,
    # discount — plus the daily price refresh. No sponsored listings.
    "how_pick_title": {
        "en": "How we pick every deal",
        "fr": "Comment nous choisissons chaque offre",
        "es": "Cómo elegimos cada oferta",
        "ar": "كيف نختار كل عرض",
    },
    "how_pick_sub": {
        "en": "No sponsored listings. Every product here passed the same four checks before it was listed.",
        "fr": "Aucune annonce sponsorisée. Chaque produit a passé les quatre mêmes contrôles avant d'être listé.",
        "es": "Sin anuncios patrocinados. Cada producto pasó las mismas cuatro comprobaciones antes de publicarse.",
        "ar": "بدون إعلانات مدفوعة. كل منتج اجتاز نفس الفحوصات الأربعة قبل نشره.",
    },
    "how_pick_rating": {
        "en": "★ 4.5 or higher — or 90%+ positive feedback",
        "fr": "★ 4,5 ou plus — ou 90 % d'avis positifs",
        "es": "★ 4,5 o más — o 90 % de opiniones positivas",
        "ar": "★ 4.5 أو أعلى — أو 90%+ تقييمات إيجابية",
    },
    "how_pick_orders": {
        "en": "1,000+ orders from real buyers",
        "fr": "Plus de 1 000 commandes d'acheteurs réels",
        "es": "Más de 1.000 pedidos de compradores reales",
        "ar": "أكثر من 1000 طلب من مشترين حقيقيين",
    },
    "how_pick_discount": {
        "en": "20%+ real discount off the original price",
        "fr": "20 % de réduction réelle ou plus sur le prix d'origine",
        "es": "20 % o más de descuento real sobre el precio original",
        "ar": "خصم حقيقي 20% أو أكثر من السعر الأصلي",
    },
    "how_pick_fresh": {
        "en": "Prices re-checked every day",
        "fr": "Prix revérifiés chaque jour",
        "es": "Precios revisados cada día",
        "ar": "الأسعار تُراجَع كل يوم",
    },
    "how_pick_more": {
        "en": "How the store works →",
        "fr": "Comment fonctionne la boutique →",
        "es": "Cómo funciona la tienda →",
        "ar": "كيف يعمل المتجر ←",
    },
    "under_10": {
        "en": "Under $10",
        "fr": "Moins de 10 $",
        "es": "Menos de $10",
        "ar": "أقل من 10$",
    },
    "under_10_sub": {
        "en": "Great deals for under ten dollars.",
        "fr": "De bonnes affaires à moins de dix dollars.",
        "es": "Buenas ofertas por menos de diez dólares.",
        "ar": "عروض رائعة بأقل من عشرة دولارات.",
    },
    "bundle_title": {
        "en": "Frequently bought together",
        "fr": "Souvent achetés ensemble",
        "es": "Comprados juntos con frecuencia",
        "ar": "غالباً ما تُشترى معاً",
    },
    "bundle_sub": {
        "en": "Add them all to your cart — each item is bought on AliExpress.",
        "fr": "Ajoutez-les tous au panier — chaque article s'achète sur AliExpress.",
        "es": "Añádelos todos al carrito — cada artículo se compra en AliExpress.",
        "ar": "أضفها كلها إلى السلة — كل منتج يُشترى على علي إكسبريس.",
    },
    "bundle_total": {
        "en": "Total for selected",
        "fr": "Total des articles sélectionnés",
        "es": "Total de los seleccionados",
        "ar": "الإجمالي للمحدد",
    },
    "bundle_add": {
        "en": "Add selected to cart",
        "fr": "Ajouter la sélection au panier",
        "es": "Añadir seleccionados al carrito",
        "ar": "أضف المحدد إلى السلة",
    },
    "bundle_this": {
        "en": "This item",
        "fr": "Cet article",
        "es": "Este artículo",
        "ar": "هذا المنتج",
    },
    "rating_min": {
        "en": "Min rating",
        "fr": "Note min",
        "es": "Valoración mín.",
        "ar": "أدنى تقييم",
    },
    "rating_any": {
        "en": "Any rating",
        "fr": "Toutes les notes",
        "es": "Cualquier valoración",
        "ar": "أي تقييم",
    },
    "deals_only": {
        "en": "Deals only",
        "fr": "Offres seulement",
        "es": "Solo ofertas",
        "ar": "العروض فقط",
    },
    "recently_viewed": {
        "en": "Recently viewed",
        "fr": "Vus récemment",
        "es": "Vistos recientemente",
        "ar": "شاهدته مؤخراً",
    },
    "dark_mode": {
        "en": "Dark mode",
        "fr": "Mode sombre",
        "es": "Modo oscuro",
        "ar": "الوضع الداكن",
    },
    "light_mode": {
        "en": "Light mode",
        "fr": "Mode clair",
        "es": "Modo claro",
        "ar": "الوضع الفاتح",
    },
    "also_viewed": {
        "en": "Customers also viewed",
        "fr": "Les clients ont aussi vu",
        "es": "Los clientes también vieron",
        "ar": "شاهده عملاء آخرون أيضًا",
    },
    "also_viewed_sub": {
        "en": "The most-clicked products in the store.",
        "fr": "Les produits les plus cliqués de la boutique.",
        "es": "Los productos más visitados de la tienda.",
        "ar": "أكثر المنتجات نقرًا في المتجر.",
    },
    "gifts_under_10": {
        "en": "Gifts under $10",
        "fr": "Idées cadeaux à moins de 10 $",
        "es": "Regalos por menos de $10",
        "ar": "هدايا بأقل من 10$",
    },
    "gifts_under_10_sub": {
        "en": "Small gifts, small prices — all under ten dollars.",
        "fr": "Petits cadeaux, petits prix — tous à moins de dix dollars.",
        "es": "Pequeños regalos, precios pequeños — todos por menos de diez dólares.",
        "ar": "هدايا صغيرة بأسعار صغيرة — كلها بأقل من عشرة دولارات.",
    },
    "gaming_setup": {
        "en": "Gaming setup",
        "fr": "Setup gaming",
        "es": "Setup gaming",
        "ar": "تجهيزات الألعاب",
    },
    "gaming_setup_sub": {
        "en": "Gear for your gaming setup.",
        "fr": "L'équipement pour votre setup gaming.",
        "es": "Accesorios para tu setup gaming.",
        "ar": "معدات لتجهيز الألعاب الخاص بك.",
    },
    "home_office": {
        "en": "Home office",
        "fr": "Bureau à domicile",
        "es": "Oficina en casa",
        "ar": "مكتب منزلي",
    },
    "home_office_sub": {
        "en": "Everything for a comfortable home office.",
        "fr": "Tout pour un bureau à domicile confortable.",
        "es": "Todo para una oficina en casa cómoda.",
        "ar": "كل ما تحتاجه لمكتب منزلي مريح.",
    },
    # --- wave 3 #14: value-proposition strip (honest claims only) --------
    "value_prop_buyer": {
        "en": "Buyer Protection on AliExpress",
        "fr": "Protection des acheteurs sur AliExpress",
        "es": "Protección al comprador en AliExpress",
        "ar": "حماية المشتري على علي إكسبريس",
    },
    "value_prop_discounts": {
        "en": "Real discounts",
        "fr": "Vraies réductions",
        "es": "Descuentos reales",
        "ar": "خصومات حقيقية",
    },
    "value_prop_daily": {
        "en": "New deals daily",
        "fr": "Nouvelles offres chaque jour",
        "es": "Nuevas ofertas cada día",
        "ar": "عروض جديدة كل يوم",
    },
    # Benchmark 2026-12-02: freshness proof (Krazy Coupon Lady hourly
    # updates / Slickdeals "new today" format). Both counts come from
    # the real created_at dates — never invented.
    "fresh_week": {
        "en": "%s new deals this week",
        "fr": "%s nouvelles offres cette semaine",
        "es": "%s ofertas nuevas esta semana",
        "ar": "%s عروض جديدة هذا الأسبوع",
    },
    "fresh_today": {
        "en": "%s added today",
        "fr": "%s ajoutées aujourd'hui",
        "es": "%s añadidas hoy",
        "ar": "%s أُضيفت اليوم",
    },
    "prices_checked_daily": {
        "en": "Prices checked daily",
        "fr": "Prix vérifiés chaque jour",
        "es": "Precios revisados a diario",
        "ar": "الأسعار تُراجَع يوميًا",
    },
    # --- wave 3 #18: product image zoom -----------------------------------
    "zoom_image": {
        "en": "View larger image",
        "fr": "Voir l'image en grand",
        "es": "Ver la imagen más grande",
        "ar": "عرض الصورة بحجم أكبر",
    },
    "zoom_close": {
        "en": "Close image viewer",
        "fr": "Fermer la visionneuse d'image",
        "es": "Cerrar el visor de imágenes",
        "ar": "إغلاق عارض الصور",
    },
}

# Strings the client-side cart drawer needs (injected as window.HS_I18N).
JS_KEYS = (
    "cart_empty",
    "buy_on",
    "remove",
    "added",
    "add_to_cart",
    "cart_savings",
    "copied",
    "enable_notif",
    "notif_on",
    "wishlist_add",
    "wishlist_remove",
    "wishlist",
    "wishlist_empty",
    "wishlist_count",
    "details",
)
JS_STRINGS = {
    "cart_empty": {
        "en": "Your cart is empty — add products from the store.",
        "fr": "Votre panier est vide — ajoutez des produits depuis la boutique.",
        "es": "Tu carrito está vacío — añade productos desde la tienda.",
        "ar": "سلتك فارغة — أضف منتجات من المتجر.",
    },
    "buy_on": {
        "en": "Buy on AliExpress",
        "fr": "Acheter sur AliExpress",
        "es": "Comprar en AliExpress",
        "ar": "اشترِ على علي إكسبريس",
    },
    "remove": {
        "en": "Remove",
        "fr": "Retirer",
        "es": "Quitar",
        "ar": "إزالة",
    },
    "added": {
        "en": "Added to cart ✓",
        "fr": "Ajouté au panier ✓",
        "es": "Añadido al carrito ✓",
        "ar": "أُضيف إلى السلة ✓",
    },
    "add_to_cart": {
        "en": "Add to Cart",
        "fr": "Ajouter au panier",
        "es": "Añadir al carrito",
        "ar": "أضف إلى السلة",
    },
    "cart_savings": {
        "en": "You save %s in this cart",
        "fr": "Vous économisez %s dans ce panier",
        "es": "Ahorras %s en este carrito",
        "ar": "وفّرت %s في هذه السلة",
    },
    "copied": {
        "en": "Copied!",
        "fr": "Copié !",
        "es": "¡Copiado!",
        "ar": "تم النسخ!",
    },
    "enable_notif": {
        "en": "Enable notifications",
        "fr": "Activer les notifications",
        "es": "Activar notificaciones",
        "ar": "تفعيل الإشعارات",
    },
    "notif_on": {
        "en": "Notifications enabled ✓",
        "fr": "Notifications activées ✓",
        "es": "Notificaciones activadas ✓",
        "ar": "تم تفعيل الإشعارات ✓",
    },
    "wishlist_add": {
        "en": "Add to wishlist",
        "fr": "Ajouter aux favoris",
        "es": "Añadir a la lista de deseos",
        "ar": "أضف إلى قائمة الأمنيات",
    },
    "wishlist_remove": {
        "en": "Remove from wishlist",
        "fr": "Retirer de la liste de souhaits",
        "es": "Quitar de la lista de deseos",
        "ar": "أزل من قائمة الأمنيات",
    },
    "wishlist": {
        "en": "Wishlist",
        "fr": "Liste de souhaits",
        "es": "Lista de deseos",
        "ar": "قائمة الأمنيات",
    },
    "wishlist_empty": {
        "en": "Your wishlist is empty — tap the heart on any product to save it here.",
        "fr": "Votre liste de souhaits est vide — touchez le cœur d'un produit pour l'enregistrer ici.",
        "es": "Tu lista de deseos está vacía — toca el corazón de un producto para guardarlo aquí.",
        "ar": "قائمة أمنياتك فارغة — اضغط على القلب في أي منتج لحفظه هنا.",
    },
    "wishlist_count": {
        "en": "%s items",
        "fr": "%s articles",
        "es": "%s artículos",
        "ar": "%s منتجات",
    },
    "details": {
        "en": "Details",
        "fr": "Détails",
        "es": "Detalles",
        "ar": "التفاصيل",
    },
}


def t(lang, key):
    """UI string for `key` in `lang`; falls back to English, then the key."""
    table = STRINGS.get(key)
    if not table:
        return key
    return table.get(lang) or table.get("en") or key


def dir_of(lang):
    """'rtl' for Arabic, 'ltr' otherwise."""
    return LANGUAGES.get(lang, LANGUAGES["en"])["dir"]


def resolve_locale(request):
    """Pick the UI language: ?lang= wins, then the hs_lang cookie, else en.

    Returns (lang, lang_from_param) — lang_from_param is the ?lang= value
    when it was present and valid, so the caller can persist it in a
    cookie; otherwise None.
    """
    q = (request.args.get("lang") or "").strip().lower()
    if q in SUPPORTED:
        return q, q
    c = (request.cookies.get(COOKIE) or "").strip().lower()
    if c in SUPPORTED:
        return c, None
    return "en", None


def lang_urls(request, base_url=None):
    """{code: current URL in that language} for the header switcher.

    Keeps the current path and query string, only (re)setting lang, so
    switching language never loses a search, filter or page.

    English is the bare URL (no ?lang=en): the canonical is bare too,
    and Google ignores a hreflang cluster whose canonical URL does
    not appear in it — so `en` (and x-default, which points at `en`)
    must be the bare URL. fr/es/ar keep ?lang=xx.

    When `base_url` is given, the scheme+host of every URL is replaced
    with it (used for hreflang: the PythonAnywhere mirror's language
    variants point at the canonical Vercel store, like its canonical
    link does). Without it the URLs keep the request's own host.
    """
    urls = {}
    try:
        parsed = urllib.parse.urlparse(request.url)
        query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    except Exception:
        return {code: ("" if code == "en" else "?lang=" + code)
                for code in SUPPORTED}
    override = None
    if base_url:
        try:
            override = urllib.parse.urlparse(base_url)
        except Exception:
            override = None
    for code in SUPPORTED:
        kept = [(k, v) for k, v in query if k != "lang"]
        if code != "en":
            kept.append(("lang", code))
        url = urllib.parse.urlunparse(
            parsed._replace(query=urllib.parse.urlencode(kept)))
        if override:
            u = urllib.parse.urlparse(url)
            url = urllib.parse.urlunparse(
                u._replace(scheme=override.scheme, netloc=override.netloc))
        urls[code] = url
    return urls


def category_label(category_en, lang):
    """Translated display name for a stored (English) category.

    Known categories are translated; anything else is shown as stored.
    """
    if not category_en:
        return ""
    entry = CATEGORIES.get(category_en)
    if entry:
        return entry.get(lang) or category_en
    return category_en


def localize_product(product, lang):
    """Localize one product dict in place (name/description/category/
    sales note). Arabic uses the stored *_ar fields when present;
    French/Spanish fall back to the English fields — product data is
    never translated on the fly.
    """
    if lang == "ar":
        if product.get("title_ar"):
            product["title"] = product["title_ar"]
        if product.get("description_ar"):
            product["description"] = product["description_ar"]
        if product.get("category_ar"):
            product["category"] = product["category_ar"]
        if product.get("reviews_ar"):
            product["reviews"] = product["reviews_ar"]
    return product


def js_strings(lang):
    """{key: string} for the client-side cart drawer in `lang`."""
    return {k: (JS_STRINGS[k].get(lang) or JS_STRINGS[k]["en"])
            for k in JS_KEYS}
