import sys
import subprocess
import time
import threading
import json
import sqlite3
import traceback
import os
from datetime import datetime

# ================= 0. BAZAVIY KUTUBXONALARNI AVTO-O'RNATISH =================
def ensure_pkg(pkg_name, import_name=None):
    mod = import_name or pkg_name
    try:
        __import__(mod)
    except ImportError:
        print(f"O'rnatilmoqda: {pkg_name}...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg_name])

ensure_pkg("pyTelegramBotAPI", "telebot")
ensure_pkg("openpyxl", "openpyxl")
ensure_pkg("flask", "flask")

import telebot
from telebot import types
from flask import Flask

# ================= 1. SOZLAMALAR =================
TOKEN = os.environ.get("BOT_TOKEN", "9096290942:AAFMBzdYu4mWl1lGqsrrf9eJpJLkt7OBf7g")

TEXNOLOG_IDS = [
    7469027037,
]

BULIM_BOSHLARI = [
    8705588910,
    1734657742,
    343862192,
]

SMENA_BOSHLARI = {
    8342550189: {"ism": "A-smena boshlig'i", "smena": "A"},
    6178365732: {"ism": "B-smena boshlig'i", "smena": "B"},
    8457154725: {"ism": "C-smena boshlig'i", "smena": "C"},
    6844885537: {"ism": "D-smena boshlig'i", "smena": "D"},
}

# ================= 2. DASTGOHLAR VA KG BO'LIMLARI =================
MACHINES = [
    ("titish", "Titish liniyasi", 1),
    ("taroq", "Taroq mashinalari", 18),
    ("lentochniy_1", "Lentochniy 1-perixod", 8),
    ("lap", "Lap-mashina", 2),
    ("qayta_taroq", "Qayta taroq", 12),
    ("lentochniy_2", "Lentochniy 2-perixod", 9),
    ("rovnichniy", "Rovnichniy", 6),
    ("yigiruv", "Yigiruv dastgohlari", 18),
    ("orov", "O'rov dastgohlari", 18),
    ("siger", "Qadoq - Siger apparati", 1),
]

KG_SECTIONS = [
    ("kg_taroq_pilta", "Taroq / Pilta (kg)"),
    ("kg_pilik", "Pilik / Rovnichniy (kg)"),
    ("kg_yigiruv", "Yigiruv (kg)"),
    ("kg_orov_siger", "O'rov / Siger qadoq (kg)"),
]

DB_NAME = "fabrika_nazorat_oddiy.db"
bot = telebot.TeleBot(TOKEN)
sessions = {}

# ================= 3. BAZA VA YORDAMCHI FUNKSIYALAR =================
def get_conn():
    return sqlite3.connect(DB_NAME, check_same_thread=False)

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS hisobotlar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sana TEXT,
            vaqt TEXT,
            smena TEXT,
            boshliq TEXT,
            jami_ishchi INTEGER,
            kelgan_ishchi INTEGER,
            dastgoh_json TEXT,
            kg_json TEXT,
            iqlim TEXT,
            izoh TEXT
        )
    """)
    conn.commit()
    conn.close()

def is_allowed(cid):
    return cid in SMENA_BOSHLARI or cid in TEXNOLOG_IDS or cid in BULIM_BOSHLARI

def get_recipients():
    return list(set(TEXNOLOG_IDS) | set(BULIM_BOSHLARI))

def get_name(message):
    cid = message.chat.id
    if cid in SMENA_BOSHLARI:
        return SMENA_BOSHLARI[cid]["ism"]
    return message.from_user.full_name or f"ID:{cid}"

def main_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        types.KeyboardButton("📝 Hisobot kiritish"),
        types.KeyboardButton("📊 Oxirgi hisobotlar"),
        types.KeyboardButton("📥 Excel yuklash"),
        types.KeyboardButton("🆔 Mening ID"),
    )
    return markup

def cancel_kb():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("❌ Bekor qilish")
    return markup

def check_cancel(message):
    if (message.text or "").strip() == "❌ Bekor qilish":
        sessions.pop(message.chat.id, None)
        bot.send_message(message.chat.id, "❎ Bekor qilindi.", reply_markup=main_menu())
        return True
    return False

# ================= 4. ASOSIY BUYRUQLAR =================
@bot.message_handler(commands=["start"])
def start(message):
    cid = message.chat.id
    if not is_allowed(cid):
        bot.send_message(
            cid,
            f"⛔ Sizga ruxsat berilmagan.\nSizning ID: <code>{cid}</code>\n"
            "Shu raqamni texnologga yuboring.",
            parse_mode="HTML",
        )
        return

    bot.send_message(
        cid,
        f"🏭 <b>YIGIRUV FABRIKASI — SMENA NAZORATI</b>\n"
        f"👤 {get_name(message)}\n\n"
        f"Pastdagi tugmalardan foydalaning:",
        parse_mode="HTML",
        reply_markup=main_menu(),
    )

@bot.message_handler(func=lambda m: m.text == "🆔 Mening ID")
def my_id(message):
    bot.send_message(
        message.chat.id,
        f"🆔 Sizning Telegram ID: <code>{message.chat.id}</code>",
        parse_mode="HTML",
        reply_markup=main_menu(),
    )

# ================= 5. HISOBOT KIRITISH =================
@bot.message_handler(func=lambda m: m.text == "📝 Hisobot kiritish")
def start_report(message):
    cid = message.chat.id
    if not is_allowed(cid):
        return

    sessions[cid] = {
        "sana": datetime.now().strftime("%d.%m.%Y"),
        "boshliq": get_name(message),
        "machines": {},
        "kg": {},
    }

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=4)
    markup.add("A-smena", "B-smena", "C-smena", "D-smena")
    markup.add("❌ Bekor qilish")

    msg = bot.send_message(
        cid,
        f"📅 Sana: <b>{sessions[cid]['sana']}</b>\nSmenani tanlang:",
        parse_mode="HTML",
        reply_markup=markup,
    )
    bot.register_next_step_handler(msg, step_smena)

def step_smena(message):
    if check_cancel(message):
        return
    cid = message.chat.id
    txt = (message.text or "").strip()
    if txt not in ["A-smena", "B-smena", "C-smena", "D-smena"]:
        msg = bot.send_message(cid, "⚠️ A-smena, B-smena, C-smena yoki D-smena tugmasini bosing:")
        bot.register_next_step_handler(msg, step_smena)
        return

    sessions[cid]["smena"] = txt
    msg = bot.send_message(
        cid,
        "👥 Ro'yxatdagi <b>umumiy ishchilar</b> sonini kiriting (masalan: 75):",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )
    bot.register_next_step_handler(msg, step_jami)

def step_jami(message):
    if check_cancel(message):
        return
    cid = message.chat.id
    txt = (message.text or "").strip()
    if not txt.isdigit():
        msg = bot.send_message(cid, "⚠️ Faqat raqam yozing (masalan: 75):")
        bot.register_next_step_handler(msg, step_jami)
        return

    sessions[cid]["jami_ishchi"] = int(txt)
    msg = bot.send_message(
        cid,
        "✅ <b>Ishga kelgan</b> ishchilar sonini kiriting (masalan: 70):",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )
    bot.register_next_step_handler(msg, step_kelgan)

def step_kelgan(message):
    if check_cancel(message):
        return
    cid = message.chat.id
    txt = (message.text or "").strip()
    if not txt.isdigit():
        msg = bot.send_message(cid, "⚠️ Faqat raqam yozing:")
        bot.register_next_step_handler(msg, step_kelgan)
        return

    kelgan = int(txt)
    if kelgan > sessions[cid]["jami_ishchi"]:
        msg = bot.send_message(
            cid,
            f"⚠️ Kelganlar soni umumiy ishchilardan ({sessions[cid]['jami_ishchi']}) ko'p bo'lmasin. Qayta kiriting:",
        )
        bot.register_next_step_handler(msg, step_kelgan)
        return

    sessions[cid]["kelgan_ishchi"] = kelgan
    ask_machine(cid, 0)

def ask_machine(cid, idx):
    if idx >= len(MACHINES):
        ask_kg(cid, 0)
        return

    key, label, total = MACHINES[idx]
    sessions[cid]["m_idx"] = idx

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=6)
    if total <= 18:
        nums = [str(i) for i in range(0, total + 1)]
        for i in range(0, len(nums), 6):
            markup.add(*nums[i : i + 6])
    markup.add("❌ Bekor qilish")

    msg = bot.send_message(
        cid,
        f"⚙️ <b>{idx + 1}/{len(MACHINES)}. {label}</b> (Jami: <b>{total} ta</b>)\n"
        f"▶️ <b>Ishlayotgan</b> sonini tanlang yoki yozing (0..{total}):",
        parse_mode="HTML",
        reply_markup=markup,
    )
    bot.register_next_step_handler(msg, save_machine)

def save_machine(message):
    if check_cancel(message):
        return
    cid = message.chat.id
    idx = sessions[cid]["m_idx"]
    key, label, total = MACHINES[idx]
    txt = (message.text or "").strip()

    if not txt.isdigit() or not (0 <= int(txt) <= total):
        msg = bot.send_message(cid, f"⚠️ 0 dan {total} gacha son kiriting:")
        bot.register_next_step_handler(msg, save_machine)
        return

    running = int(txt)
    stopped = total - running
    sessions[cid]["machines"][key] = {
        "label": label,
        "total": total,
        "running": running,
        "stopped": stopped,
    }
    ask_machine(cid, idx + 1)

def ask_kg(cid, idx):
    if idx >= len(KG_SECTIONS):
        markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
        markup.add("26°C / 55%", "27°C / 58%", "❌ Bekor qilish")
        msg = bot.send_message(
            cid,
            "🌡 <b>Harorat va namlikni</b> kiriting (masalan: 26°C / 56%):",
            parse_mode="HTML",
            reply_markup=markup,
        )
        bot.register_next_step_handler(msg, step_iqlim)
        return

    key, label = KG_SECTIONS[idx]
    sessions[cid]["kg_idx"] = idx

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("0 kg", "❌ Bekor qilish")

    msg = bot.send_message(
        cid,
        f"⚖️ <b>{idx + 1}/{len(KG_SECTIONS)}. {label}</b>\n"
        f"Hajmni kiriting (masalan: 1200 kg):",
        parse_mode="HTML",
        reply_markup=markup,
    )
    bot.register_next_step_handler(msg, save_kg)

def save_kg(message):
    if check_cancel(message):
        return
    cid = message.chat.id
    idx = sessions[cid]["kg_idx"]
    key, label = KG_SECTIONS[idx]
    sessions[cid]["kg"][key] = {
        "label": label,
        "value": (message.text or "").strip(),
    }
    ask_kg(cid, idx + 1)

def step_iqlim(message):
    if check_cancel(message):
        return
    cid = message.chat.id
    sessions[cid]["iqlim"] = (message.text or "").strip()

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("Barqaror — muammo yo'q", "❌ Bekor qilish")

    msg = bot.send_message(
        cid,
        "📝 <b>Izoh yoki to'xtalish sababini</b> yozing:",
        parse_mode="HTML",
        reply_markup=markup,
    )
    bot.register_next_step_handler(msg, finish)

def format_report(data, vaqt, rep_id=None):
    kelmagan = data["jami_ishchi"] - data["kelgan_ishchi"]
    title_id = f" #{rep_id}" if rep_id else ""

    lines = [
        f"🏭 <b>SMENA HISOBOTI{title_id}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📅 Sana: <b>{data['sana']}</b> | 🕒 Vaqt: <b>{vaqt}</b>",
        f"🔄 Smena: <b>{data['smena']}</b>",
        f"👤 Boshliq: <b>{data['boshliq']}</b>",
        f"👥 Davomat: <b>{data['kelgan_ishchi']}</b> / {data['jami_ishchi']}"
        f" (Kelmagan: {kelmagan})",
        "",
        "⚙️ <b>Dastgohlar (Ish / To'x / Jam):</b>",
        "<pre>",
        f"{'Dastgoh':<22} {'Ish':>3} {'To\'x':>4} {'Jam':>4}",
        f"{'-'*35}",
    ]

    for m in data["machines"].values():
        lines.append(
            f"{str(m['label'])[:22]:<22} {m['running']:>3} {m['stopped']:>4}"
            f" {m['total']:>4}"
        )

    lines.extend(["</pre>", "⚖️ <b>Bo'limlar KG:</b>"])
    for k in data["kg"].values():
        lines.append(f"• {k['label']}: <b>{k['value']}</b>")

    lines.extend([
        "",
        f"🌡 Iqlim: <b>{data['iqlim']}</b>",
        f"📝 Izoh: {data['izoh']}",
    ])
    return "\n".join(lines)

def finish(message):
    if check_cancel(message):
        return
    cid = message.chat.id
    data = sessions.get(cid)
    if not data:
        bot.send_message(cid, "Qayta boshlang.", reply_markup=main_menu())
        return

    data["izoh"] = (message.text or "").strip()
    vaqt = datetime.now().strftime("%H:%M")

    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO hisobotlar
        (sana, vaqt, smena, boshliq, jami_ishchi, kelgan_ishchi, dastgoh_json, kg_json, iqlim, izoh)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
        (
            data["sana"],
            vaqt,
            data["smena"],
            data["boshliq"],
            data["jami_ishchi"],
            data["kelgan_ishchi"],
            json.dumps(data["machines"], ensure_ascii=False),
            json.dumps(data["kg"], ensure_ascii=False),
            data["iqlim"],
            data["izoh"],
        ),
    )
    rep_id = cur.lastrowid
    conn.commit()
    conn.close()

    text_out = format_report(data, vaqt, rep_id)
    bot.send_message(
        cid,
        "✅ Hisobot saqlandi va boshliqlarga yuborildi!",
        reply_markup=main_menu(),
    )
    bot.send_message(cid, text_out, parse_mode="HTML")

    for uid in get_recipients():
        if uid != cid:
            try:
                bot.send_message(uid, text_out, parse_mode="HTML")
            except Exception as e:
                print(f"Yuborilmadi ({uid}): {e}")

    sessions.pop(cid, None)

# ================= 6. OXIRGI HISOBOTLAR =================
@bot.message_handler(func=lambda m: m.text == "📊 Oxirgi hisobotlar")
def recent(message):
    cid = message.chat.id
    if not is_allowed(cid):
        return

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, sana, vaqt, smena, boshliq, jami_ishchi, kelgan_ishchi, dastgoh_json, kg_json, iqlim, izoh
        FROM hisobotlar ORDER BY id DESC LIMIT 3
    """)
    rows = cur.fetchall()
    conn.close()

    if not rows:
        bot.send_message(cid, "📭 Hozircha hisobot yo'q.", reply_markup=main_menu())
        return

    for r in rows:
        d = {
            "sana": r[1],
            "smena": r[3],
            "boshliq": r[4],
            "jami_ishchi": r[5],
            "kelgan_ishchi": r[6],
            "machines": json.loads(r[7]),
            "kg": json.loads(r[8]),
            "iqlim": r[9],
            "izoh": r[10],
        }
        bot.send_message(cid, format_report(d, r[2], r[0]), parse_mode="HTML")

# ================= 7. EXCEL YUKLASH =================
@bot.message_handler(func=lambda m: m.text == "📥 Excel yuklash")
def excel_export(message):
    cid = message.chat.id
    if not is_allowed(cid):
        return

    import openpyxl

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, sana, vaqt, smena, boshliq, jami_ishchi, kelgan_ishchi, dastgoh_json, kg_json, iqlim, izoh
        FROM hisobotlar ORDER BY id ASC
    """)
    rows = cur.fetchall()
    conn.close()

    if not rows:
        bot.send_message(cid, "📭 Baza bo'sh.", reply_markup=main_menu())
        return

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hisobotlar"

    headers = [
        "ID", "Sana", "Vaqt", "Smena", "Boshliq",
        "Jami ishchi", "Kelgan", "Kelmagan",
    ]
    for _, label, _ in MACHINES:
        headers.append(f"{label} (Ish)")
        headers.append(f"{label} (To'x)")
    for _, label in KG_SECTIONS:
        headers.append(label)
    headers.extend(["Iqlim", "Izoh"])
    ws.append(headers)

    for r in rows:
        machines = json.loads(r[7])
        kgs = json.loads(r[8])
        row = [r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[5] - r[6]]
        for key, _, _ in MACHINES:
            m = machines.get(key, {})
            row.append(m.get("running", 0))
            row.append(m.get("stopped", 0))
        for key, _ in KG_SECTIONS:
            row.append(kgs.get(key, {}).get("value", ""))
        row.extend([r[9], r[10]])
        ws.append(row)

    fname = f"Hisobot_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    wb.save(fname)
    with open(fname, "rb") as f:
        bot.send_document(cid, f, caption="📊 Smena hisobotlari (Excel)")

# ================= 8. BITTA BUYRUQ BILAN ISHGA TUSHIRISH =================
app = Flask(__name__)

@app.route("/")
def home():
    return "OK"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

def run_bot():
    init_db()
    while True:
        try:
            print("Bot ishga tushdi...")
            bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)
        except Exception:
            print("\n--- XATO ---")
            traceback.print_exc()
            print("------------")
            time.sleep(5)

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    run_bot()
