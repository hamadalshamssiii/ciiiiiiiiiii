# -*- coding: utf-8 -*-
"""
نظام الأحوال — تعبئة بيانات تجريبية (غير حقيقية)
تشغيل:  python seed_demo.py
يمسح البيانات الحالية ويملأ النظام بنماذج واقعية: مستخدمين، سجلات أحوال،
بلاغات، موقوفين مع صور رمزية بأسلوب صور التوقيف، ومهام سرية.
حساب المدير يبقى: admin123 / 12345678 — وكل حسابات الموظفين كلمة مرورها: 123456
"""
import os
import random
import secrets
import time

from PIL import Image, ImageDraw, ImageFont
from werkzeug.security import generate_password_hash

import database

random.seed(77)
NOW = int(time.time() * 1000)
DAY = 24 * 60 * 60 * 1000
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "uploads")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf"


def ago(days=0, hours=0, minutes=0):
    return NOW - int(days * DAY + hours * 3600000 + minutes * 60000)


def datestr(ts):
    return time.strftime("%Y-%m-%d", time.localtime(ts / 1000))


def timestr(ts):
    return time.strftime("%H:%M", time.localtime(ts / 1000))


# ---------------------------------------------------------------- صور رمزية
def make_mugshot(path, case_no, variant):
    """صورة توقيف رمزية: خلفية بخطوط قياس الطول + ظل شخص + لوحة رقم القضية."""
    W = H = 480
    bgs = ["#4a5563", "#51595f", "#45505e", "#4e5763", "#485462"]
    tones = ["#97a3b0", "#8b97a5", "#a0a9b4", "#8f9aa8"]
    bg, tone = bgs[variant % len(bgs)], tones[variant % len(tones)]
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)

    # خطوط قياس الطول
    for i, y in enumerate(range(40, H - 90, 44)):
        d.line([(0, y), (W, y)], fill="#5b6673", width=2)
        d.line([(0, y + 22), (26, y + 22)], fill="#5b6673", width=1)
        d.line([(W - 26, y + 22), (W, y + 22)], fill="#5b6673", width=1)

    cx = W / 2
    rnd = random.Random(variant)
    head_w = rnd.randint(150, 175)
    head_h = int(head_w * rnd.uniform(1.05, 1.18))
    head_top = rnd.randint(60, 85)
    neck_w = int(head_w * 0.42)
    sh_w = rnd.randint(300, 360)

    # الكتفان والجذع
    d.rounded_rectangle([cx - sh_w / 2, head_top + head_h - 18, cx + sh_w / 2, H - 60],
                        radius=60, fill=tone)
    # الرقبة
    d.rectangle([cx - neck_w / 2, head_top + head_h - 40, cx + neck_w / 2, head_top + head_h + 6], fill=tone)
    # الرأس
    d.ellipse([cx - head_w / 2, head_top, cx + head_w / 2, head_top + head_h], fill=tone)
    # شعر متنوع
    hair = "#39424e"
    style = variant % 4
    if style == 0:
        d.chord([cx - head_w / 2, head_top - 6, cx + head_w / 2, head_top + head_h * 0.62], 180, 360, fill=hair)
    elif style == 1:
        d.chord([cx - head_w / 2 - 6, head_top - 14, cx + head_w / 2 + 6, head_top + head_h * 0.75], 180, 360, fill=hair)
    elif style == 2:
        d.chord([cx - head_w / 2, head_top + 2, cx + head_w / 2, head_top + head_h * 0.5], 180, 360, fill=hair)
    # لحية لبعض الأشكال
    if variant % 3 == 0:
        d.chord([cx - head_w / 2 + 14, head_top + head_h * 0.45, cx + head_w / 2 - 14, head_top + head_h + 10],
                0, 180, fill=hair)

    # لوحة رقم القضية
    d.rounded_rectangle([cx - 170, H - 84, cx + 170, H - 24], radius=8, fill="#20262e", outline="#141920", width=3)
    try:
        f = ImageFont.truetype(FONT, 34)
    except Exception:
        f = ImageFont.load_default()
    txt = f"CASE {case_no}"
    tw = d.textlength(txt, font=f)
    d.text((cx - tw / 2, H - 76), txt, font=f, fill="#dfe6ee")
    img.save(path, "JPEG", quality=88)


# ---------------------------------------------------------------- التعبئة
def seed():
    # قاعدة نظيفة
    db_file = database.DB_PATH
    if os.path.exists(db_file):
        os.remove(db_file)
    for ext in ("-wal", "-shm"):
        p = db_file + ext
        if os.path.exists(p):
            os.remove(p)
    if os.path.isdir(UPLOAD_DIR):
        for f in os.listdir(UPLOAD_DIR):
            os.remove(os.path.join(UPLOAD_DIR, f))
    database.init_db()
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    conn = database.get_connection()

    # ---------- المستخدمون ----------
    users = [
        ("admin123", "مدير النظام", "12345678", "admin"),
        ("hamad",    "حمد الشحي",    "123456", "officer"),
        ("sultan",   "سلطان النعيمي", "123456", "officer"),
        ("fahad",    "فهد الظنحاني",  "123456", "officer"),
        ("salem",    "سالم اليماحي",  "123456", "officer"),
    ]
    ids = {}
    for i, (u, n, p, r) in enumerate(users):
        cur = conn.execute(
            "INSERT INTO users (username, full_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
            (u, n, generate_password_hash(p), r, ago(days=30 - i)))
        ids[u] = cur.lastrowid
    officers = ["hamad", "sultan", "fahad", "salem"]

    # ---------- سجل الأحوال: 12 تسجيلًا على 6 أيام ----------
    shifts = ["صباحية", "مسائية", "ليلية"]
    notes_pool = [
        ("الوضع العام مستقر، تمت جولات التفتيش الدورية على جميع البوابات دون ملاحظات تُذكر.",
         "إنجاز 3 جولات تفتيش، تحديث كشف الحضور، فحص أجهزة الاتصال اللاسلكي",
         "الاستمرار على نفس المستوى"),
        ("استلام الوردية بشكل نظامي، ورود بلاغين بسيطين تمت معالجتهما خلال الوردية.",
         "تسليم عهدة المفاتيح، مرافقة فريق الصيانة للطابق الثالث، تحرير محضري بلاغ",
         ""),
        ("ازدحام على البوابة الرئيسية وقت الذروة وتمت إدارته بتوزيع الأفراد، الوضع تحت السيطرة.",
         "تنظيم حركة الدخول والخروج، جولة مسائية على مواقف المركبات",
         "تعزيز البوابة الرئيسية بفردين إضافيين وقت الذروة"),
        ("هدوء تام خلال الوردية الليلية، جميع الأنظمة تعمل بشكل طبيعي.",
         "جولتان ليليتان شاملتان، فحص كاميرات المحيط الخارجي، تثبيت الإنارة الاحتياطية",
         ""),
        ("تم استقبال زيارة تفتيشية من الإدارة العليا وسارت دون ملاحظات.",
         "تجهيز سجلات العرض، مرافقة لجنة التفتيش، تحديث لوحة المتابعة",
         "شكر وتقدير للمناوبين على الجاهزية"),
        ("انقطاع كهربائي جزئي لمدة 20 دقيقة وعمل المولد الاحتياطي تلقائيًا.",
         "متابعة تشغيل المولد، إبلاغ الصيانة، تحرير تقرير الحادثة",
         "متابعة تقرير الصيانة النهائي غدًا"),
    ]
    sup_names = ["النقيب أحمد العتيبي", "الملازم أول خالد الزحمي", "الملازم راشد الكندي", "المساعد عبيد الحفيتي"]
    for k in range(12):
        ts = ago(days=5 - k // 3, hours=(k % 3) * 8 + 6, minutes=random.randint(0, 50))
        n, t, c = notes_pool[k % len(notes_pool)]
        conn.execute(
            """INSERT INTO status_logs (log_date, log_time, shift, supervisor, employee_count,
               reports_count, notes, tasks_done, chief_notes, recorded_by, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (datestr(ts), timestr(ts), shifts[k % 3], sup_names[k % len(sup_names)],
             random.randint(5, 12), random.randint(0, 4), n, t, c,
             ids[officers[k % 4]], ts))

    # ---------- البلاغات: 10 بحالات ودرجات متنوعة ----------
    incidents = [
        ("محاولة دخول غير مصرح من السياج الشرقي", "critical", "السياج الشرقي - قطاع 4",
         "رصدت كاميرات المراقبة شخصًا يحاول تسلق السياج، انتقلت الدورية فورًا وتم ضبط الموقف.", False, 0.3),
        ("مشاجرة بين نزيلين في عنبر B-2", "critical", "عنبر B-2",
         "تدخل الأفراد لفض المشاجرة وتم عزل الطرفين وتحرير محضر بالواقعة.", True, 1.2),
        ("عطل في كاميرات المراقبة", "medium", "الطابق الثاني - الجناح الغربي",
         "انقطاع البث عن 3 كاميرات، تم إبلاغ قسم الصيانة وجارٍ الإصلاح.", False, 0.8),
        ("اشتباه في طرد متروك", "critical", "البوابة الرئيسية",
         "تم إخلاء المنطقة احترازيًا وتبين أنه حقيبة أغراض شخصية منسية.", True, 2.5),
        ("إنذار حريق كاذب", "low", "المبنى الإداري - الطابق الأول",
         "انطلق الإنذار بسبب أبخرة المطبخ، تمت إعادة ضبط النظام.", True, 3.1),
        ("تعطل البوابة الإلكترونية الجنوبية", "medium", "البوابة الجنوبية",
         "تحويل الحركة للبوابة الرئيسية مؤقتًا لحين إصلاح العطل.", True, 3.4),
        ("فقدان بطاقة دخول موظف", "low", "قسم الاستقبال",
         "تم إيقاف صلاحية البطاقة فورًا وإصدار بديل مؤقت.", True, 4.2),
        ("تجمهر غير اعتيادي قرب المواقف", "medium", "مواقف الزوار",
         "تبين أنه تجمع لمشاهدة حادث مروري بسيط خارج المنشأة، تمت التفرقة بهدوء.", True, 4.8),
        ("انقطاع كهربائي جزئي", "medium", "الجناح الشرقي",
         "عمل المولد الاحتياطي تلقائيًا واستمر الانقطاع 20 دقيقة.", True, 5.1),
        ("ملاحظة خلل في إنارة المحيط", "low", "المحيط الخارجي - الجهة الشمالية",
         "3 أعمدة إنارة مطفأة، تم رفع طلب صيانة.", False, 5.6),
    ]
    for j, (title, sev, loc, desc, closed, days_ago) in enumerate(incidents):
        ts = ago(days=days_ago, minutes=random.randint(0, 300))
        by = ids[officers[j % 4]]
        cur = conn.execute(
            """INSERT INTO incidents (title, severity, location, description, status,
               recorded_by, closed_by, closed_at, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (title, sev, loc, desc, "resolved" if closed else "open",
             by, ids["admin123"] if closed else None,
             ts + random.randint(1, 8) * 3600000 if closed else None, ts))

    # ---------- الموقوفون: 6 حالات مع صور ----------
    detainees = [
        ("سعيد م. الكعبي", "حيازة ممنوعات", "B-2", "البوابة الشمالية",
         "تم التحفظ على المضبوطات وتسليمها للضابط المناوب، وتحرير محضر رسمي.", False, 0.4, 2),
        ("راشد ع. البلوشي", "إثارة شغب ومشاجرة", "B-2", "الساحة الداخلية",
         "طرف ثانٍ في مشاجرة عنبر B-2، تم عزله لحين انتهاء التحقيق.", False, 1.2, 1),
        ("مجهول الهوية", "محاولة تسلل من السياج الشرقي", "C-1", "السياج الشرقي - قطاع 4",
         "بدون أوراق ثبوتية، جارٍ التنسيق مع الجهات المختصة للتعرف على هويته.", False, 0.3, 3),
        ("عبدالله س. الحمادي", "التعدي على موظف", "A-3", "قسم الاستقبال",
         "تمت السيطرة على الموقف دون إصابات، وأُحيل للجهات المختصة.", True, 2.8, 1),
        ("خميس ر. الزيودي", "التخريب المتعمد لممتلكات", "A-1", "مواقف المركبات",
         "أتلف زجاج مركبتين، تم توثيق الأضرار بالصور وتسليمه للشرطة.", True, 3.6, 2),
        ("ناصر ج. الشامسي", "انتحال صفة", "C-2", "البوابة الرئيسية",
         "حاول الدخول ببطاقة موظف مفقودة، تبين انتحاله الصفة وسُلّم للجهات المختصة.", True, 4.5, 1),
    ]
    photo_variant = 0
    for m, (name, reason, ward, loc, notes, handed, days_ago, n_photos) in enumerate(detainees):
        ts = ago(days=days_ago, minutes=random.randint(0, 240))
        by = ids[officers[m % 4]]
        cur = conn.execute(
            """INSERT INTO detainees (name, time_in, reason, ward, location, notes, status,
               time_out, handed_by, recorded_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (name, timestr(ts), reason, ward, loc, notes,
             "handed" if handed else "pending",
             timestr(ts + random.randint(2, 9) * 3600000) if handed else None,
             ids["admin123"] if handed else None, by, ts))
        det_id = cur.lastrowid
        for _ in range(n_photos):
            photo_variant += 1
            case_no = f"2026-{1000 + det_id * 7 + photo_variant}"
            fname = f"det{det_id}_{secrets.token_hex(8)}.jpg"
            make_mugshot(os.path.join(UPLOAD_DIR, fname), case_no, photo_variant)
            conn.execute("INSERT INTO detainee_photos (detainee_id, filename, created_at) VALUES (?,?,?)",
                         (det_id, fname, ts))

    # ---------- المهام السرية ----------
    tasks = [
        ("متابعة خاصة للمنطقة الشرقية بعد محاولة التسلل", "الرقيب سعد", "عالية",
         "تكثيف المراقبة الليلية على قطاع 4 وتقديم تقرير يومي مباشر.", "open", 0.5),
        ("التحقق من بلاغ داخلي بخصوص مخالفات إدارية", "المساعد عبيد", "عالية",
         "جمع المعلومات بسرية تامة ورفعها للمدير مباشرة دون إدراجها في السجل العام.", "open", 1.5),
        ("تقييم جاهزية خطة الإخلاء دون إشعار مسبق", "الملازم راشد", "عادية",
         "تنفيذ تجربة مفاجئة الأسبوع القادم وتوثيق زمن الاستجابة.", "open", 2.2),
        ("مراجعة صلاحيات الدخول للمقاولين", "حمد الشحي", "عادية",
         "تدقيق قائمة البطاقات المؤقتة وإلغاء غير المستخدم منها.", "done", 5.0),
    ]
    for title, assignee, pr, details, stt, days_ago in tasks:
        ts = ago(days=days_ago, minutes=random.randint(0, 200))
        conn.execute(
            """INSERT INTO secret_tasks (title, assignee, priority, details, status, recorded_by, created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (title, assignee, pr, details, stt, ids["admin123"], ts))

    conn.commit()
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("users", "status_logs", "incidents", "detainees", "detainee_photos", "secret_tasks")}
    conn.close()
    print("✓ تمت التعبئة:", counts)
    print("  المدير: admin123 / 12345678  —  الموظفون (hamad, sultan, fahad, salem): 123456")


if __name__ == "__main__":
    seed()
