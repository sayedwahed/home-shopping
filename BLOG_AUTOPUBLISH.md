# النشر التلقائي على المدونة — بوست لكل منتج (أفضل ٣ في اليوم)

قرار سيد (٢٠٢٦-١١-٢٨): كل منتج جديد يدخل المتجر يتنشر عنه بوست على
المدونة — بوست منفصل لكل منتج، وأفضل ٣ منتجات جديدة في اليوم فقط
(مش كل الـ ٥٠، عشان جوجل ما تشوفش المدونة محتوى ضعيف ومتكرر).

## كيف يعمل

١. كل يوم ٠٧:٠٠ UTC الـ workflow بتاع `find-products.yml` بيشغّل
   الـ finder وبيضيف لحد ٥٠ منتج جديد لـ `data/products.json`
   (بشرط: تقييم ≥ ٤.٥، مبيعات ≥ ١٠٠، عمولة ≥ ٥٪، خصم ≥ ٢٠٪).
٢. بعدها مباشرة بيتشغّل `scripts/publish_top_products.py`:
   - بيختار أفضل ٣ منتجات **جديدة** (اتضافت النهاردة) حسب نفس
     معادلة ترتيب الـ finder (عمولة × خصم × تقييم × log للمبيعات).
   - لو مفيش منتجات جديدة النهاردة، بياخد أحدث ٣ منتجات لسه
     ما اتنشرتش.
   - كل منتج بيتنشر عنه بوست: العنوان «الاسم — نسبة الخصم٪ Off on
     AliExpress»، الصورة، وصف صادق من وصف المنتج، السعر (كان بكام)،
     التقييم، لينك «Buy on AliExpress» (رابط العمولة بتاعك)، وفي
     الآخر الإفصاح عن روابط العمولة. التصنيفات: تصنيف المنتج + Deals.
   - منتج من غير رابط عمولة **مش بيتنشر أبداً** ولا بيتم اختراع
     رابط له.
٣. `data/blog_posts.json` بيسجّل كل منتج اتنشر (الـ post_id ورابط
   البوست وتاريخ النشر)، وبيتكتب بعد كل بوست ناجح. منتج موجود في
   الملف ده **مش بيتنشر تاني أبداً**.
٤. الـ workflow بيعمل commit للملف ده، فالمتجر والمدونة ماشيين مع
   بعض كل يوم.

## الإعداد لمرة واحدة (قبل أول نشر تلقائي)

النشر على Blogger **مش ممكن بمفتاح API عادي** — المفتاح بيقرأ بس.
الكتابة محتاجة OAuth 2.0 (ده من توثيق جوجل الرسمي:
developers.google.com/blogger/docs/3.0/using — «الطلبات اللي
محتاجة تفويض لازم تبعت OAuth 2.0 token»، و«لازم تكون موثّق عشان
تنشئ بوست»). الخطوات بالترتيب:

١. افتح Google Cloud Console بحساب wahedsayed21@gmail.com
   (console.cloud.google.com) واعمل مشروع جديد (مثلاً «Home
   Shopping») أو اختار مشروع موجود.
٢. APIs & Services ← Library ← دوّر على «Blogger API v3» ← Enable.
٣. APIs & Services ← OAuth consent screen:
   - نوع المستخدم: External. اسم التطبيق: «Home Shopping».
   - **مهم جداً — انشر التطبيق قبل ما تطلع التوكن:**
     Audience ← Publishing status ← Publish app (يبقى In production).
     طول ما التطبيق في وضع Testing، جوجل بتلغي الـ refresh token
     بعد **٧ أيام**، والتوكن اللي اتعمل في Testing بيفضل على الساعة
     دي حتى لو نشرت التطبيق بعدين. فلازم تنشر الأول، وبعدين تطلع
     التوكن. (لو الكونسول عارض وضع «Personal» للمستخدم الواحد، ده
     كمان بيتجنب مشكلة الـ ٧ أيام.)
   - Data Access ← ضيف الصلاحية
     `https://www.googleapis.com/auth/blogger`.
٤. APIs & Services ← Credentials ← Create credentials ←
   OAuth client ID ← نوع التطبيق «Desktop app» ← Create.
   - **انسخ الـ Client ID والـ Client secret فوراً.** جوجل بتعرض
     الـ secret مرة واحدة بس — لو ضاع، امسح الـ client واعمل واحد
     جديد. ومتحطش الـ secret في الشات أو في أي ملف.
٥. شغّل المساعد لمرة واحدة على جهازك:
   ```
   BLOGGER_CLIENT_ID=<الـ client id> \
   BLOGGER_CLIENT_SECRET=<الـ client secret> \
   python scripts/blogger_auth.py
   ```
   - هتتفتح صفحة تسجيل دخول جوجل: ادخل بحساب
     wahedsayed21@gmail.com واضغط Allow.
   - المساعد هيطبع الـ **refresh token** بس. انسخه وحطه في
     GitHub Secrets باسم `BLOGGER_REFRESH_TOKEN`.
   - المساعد مش بيطبع الـ client secret ولا بيحفظ أي سر في ملف.
٦. في GitHub ← sayedwahed/home-shopping ← Settings ← Secrets ←
   Actions، ضيف الأربع أسرار دي (أسماء بس — القيم سرية):
   `BLOGGER_CLIENT_ID`، `BLOGGER_CLIENT_SECRET`،
   `BLOGGER_REFRESH_TOKEN`، `BLOGGER_BLOG_ID`
   (رقم المدونة: `4491922013386524706`).

بعد كده النشر التلقائي يشتغل لوحده كل يوم. لو الـ refresh token
مات فجأة بخطأ `invalid_grant` بعد أسبوع تقريباً، فده معناه إن
التوكن اتعمل والتطبيق لسه في Testing — انشر التطبيق (خطوة ٣)،
وامسح الـ OAuth client، واعمل واحد جديد، وعيد خطوة ٥.

## ملاحظات مهمة

- البوستات اليدوية الحالية: بوست الحساس متسجّل في
  `data/blog_posts.json`. بوستي الساعة والجريب اتنشروا يدوياً ليلة
  ٢٠٢٦-١١-٢٨ عن طريق المتصفح — **أول ما روابطهم تتأكد، ضيفهم
  للملف ده**، وإلا الناشر التلقائي هينشرهم تاني.
- ملف الـ workflow (`.github/workflows/find-products.yml`) **مش
  ممكن يترفع عن طريق GitHub API** — لازم يتحدّث من واجهة GitHub
  على الويب.
- لحد ما الأسرار الأربعة تتضاف، خطوة النشر في الـ workflow
  هتفشل **بعد** ما منتجات الـ finder تتعمل commit — المنتجات مش
  بتضيع، البوستات بس اللي بتتخطى.
- تجربة بدون نشر: `python scripts/publish_top_products.py --dry-run`
  (بيطبع اللي هيتنشر من غير أي اتصال بالشبكة).
- الاختبارات: `python scripts/test_publish_top_products.py`.

## Search descriptions (2026-11-29)

FINDING: the Blogger API v3 **cannot** set a post's Search
Description. The Post resource has no `searchDescription` field —
verified in the official reference
(developers.google.com/blogger/docs/3.0/reference/posts) and the
live discovery document
(googleapis.com/discovery/v1/apis/blogger/v3/rest). insert/patch/
update all take that same Post schema, so a `searchDescription`
sent in any API body is silently ignored. (One third-party Apps
Script tutorial shows patching it, with no proof it stuck.)
The ONLY way to set the field is the Blogger dashboard, one post
at a time: open the post -> Post settings -> Search Description ->
paste the text -> Update.

WHAT WE DO INSTEAD (automatic): `build_search_description()` in
scripts/publish_top_products.py builds a 1-2 sentence description
from real product data only (name, sale price, discount %, rating;
nothing invented — no "free shipping", no "best price", capped at
150 chars) and puts it as the FIRST paragraph of every new post.
Blogger auto-generates a post's description from its first text
(verified live: the desktop-charger post's BlogPosting
description is exactly its first text, "Price: $17.60 (was
$42.79, 58% off) Rating: 4.5 ..."), and Google's snippet comes
from page content when no meta description exists — so new posts
get a proper snippet automatically. The dry-run log prints the
search line for each selected product.

BACKFILL — the 3 live posts (paste each text into its post's
Search Description field in the dashboard):
1. Y2k jacket — post 3853443558652035100
   https://homeshopping-deals.blogspot.com/2026/11/autumnwinter-y2k-women-56-off-on.html
   "Autumn/Winter Y2k Women Aesthetic Harajuku Faux Fur Collar — now $21.82 (56% off) on AliExpress, rated 4.9/5. Top deal from Home Shopping."
2. Winter boots — post 1022971954394024513
   https://homeshopping-deals.blogspot.com/2026/11/fashion-winter-soft-sole-59-off-on.html
   "Fashion Winter Soft Sole Women's Slipper Boots Fuzzy — now $7.53 (59% off) on AliExpress, rated 4.9/5. Top deal from Home Shopping."
3. Desktop charger — post 4845112355048326633
   https://homeshopping-deals.blogspot.com/2026/11/desktop-3-in-1-wireless-58-off-on.html
   "Desktop 3-in-1 Wireless Charger Station For Samsung S26 S25 — now $17.60 (58% off) on AliExpress, rated 4.5/5. Top deal from Home Shopping."
