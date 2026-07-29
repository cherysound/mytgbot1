import sqlite3
import json
import telebot
from telebot import types

# ==================== НАСТРОЙКИ ====================
TOKEN = "8973676350:AAGOVbcNj4WA1kLS1-WfQT0Sngv1tJOK388"  # Токен от @BotFather
ADMIN_ID = 5982697677            # Telegram ID владельца

# Ссылки для кнопки "О боте"
LINK_CHAT = "https://t.me/+jizvMylfqHk0M2Fi"       # Общий чат
LINK_CONTACT = "https://t.me/filfols"              # Связь со мной
LINK_PAYMENTS = "https://t.me/viplati2907"          # Канал с выплатами
# ===================================================

bot = telebot.TeleBot(TOKEN)

# Временное хранилище
pending_requisites = {}
temp_task_creation = {}  # Для загрузки медиа при создании/редактировании заданий
pending_submissions = {} # Для временного хранения отчётов пользователей перед отправкой

# Список текстов главных кнопок меню, чтобы отличать их от отчёта
MENU_BUTTONS = [
    "💵 Заработать", "🖥 Проверить баланс", 
    "👥 Реферальная программа", "📚 О боте",
    "➕ Создать задание", "📝 Управление заданиями"
]

# --- БАЗА ДАННЫХ ---
def init_db():
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    
    # Пользователи
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL DEFAULT 0.0,
            referrer_id INTEGER,
            requisites TEXT DEFAULT 'Не указаны'
        )
    """)
    
    # Задания
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            instruction TEXT,
            reward REAL,
            photos TEXT DEFAULT '[]'
        )
    """)
    
    cursor.execute("PRAGMA table_info(tasks)")
    columns = [col[1] for col in cursor.fetchall()]
    if 'photos' not in columns:
        cursor.execute("ALTER TABLE tasks ADD COLUMN photos TEXT DEFAULT '[]'")
    
    conn.commit()
    conn.close()

init_db()

# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---
def get_or_create_user(user_id, username=None, referrer_id=None):
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    
    if not user:
        cursor.execute(
            "INSERT INTO users (user_id, username, referrer_id) VALUES (?, ?, ?)",
            (user_id, username, referrer_id)
        )
        conn.commit()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        user = cursor.fetchone()
    elif username and user[1] != username:
        cursor.execute("UPDATE users SET username = ? WHERE user_id = ?", (username, user_id))
        conn.commit()
        
    conn.close()
    return user

def add_balance(user_id, amount):
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
    
    # Реферальная система (5%)
    cursor.execute("SELECT referrer_id FROM users WHERE user_id = ?", (user_id,))
    ref = cursor.fetchone()
    if ref and ref[0]:
        ref_id = ref[0]
        ref_bonus = amount * 0.05
        cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (ref_bonus, ref_id))
        try:
            bot.send_message(ref_id, f"💸 Начислено +{ref_bonus:.2f} руб. (5% от заработка вашего реферала)!")
        except:
            pass
            
    conn.commit()
    conn.close()

# --- КЛАВИАТУРЫ ---
def main_keyboard(user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if user_id == ADMIN_ID:
        markup.add("➕ Создать задание", "📝 Управление заданиями")
    else:
        markup.add("💵 Заработать", "🖥 Проверить баланс")
        markup.add("👥 Реферальная программа", "📚 О боте")
    return markup

# --- КОМАНДА /START ---
@bot.message_handler(commands=['start'])
def start_cmd(message):
    bot.clear_step_handler_by_chat_id(message.chat.id)
    uid = message.from_user.id
    uname = message.from_user.username
    
    referrer_id = None
    args = message.text.split()
    if len(args) > 1 and args[1].isdigit():
        possible_ref = int(args[1])
        if possible_ref != uid:
            referrer_id = possible_ref

    get_or_create_user(uid, uname, referrer_id)
    bot.send_message(
        message.chat.id,
        "Добро пожаловать! Выберите нужный раздел в меню ниже:",
        reply_markup=main_keyboard(uid)
    )

# --- ОБРАБОТЧИК КНОПОК МЕНЮ ---
@bot.message_handler(func=lambda m: True)
def menu_handler(message):
    uid = message.from_user.id
    text = message.text
    get_or_create_user(uid, message.from_user.username)

    # === КЛИЕНТСКАЯ ЧАСТЬ ===
    if text == "💵 Заработать":
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("SELECT id, title, reward FROM tasks")
        tasks = cursor.fetchall()
        conn.close()

        if not tasks:
            bot.send_message(message.chat.id, "На данный момент доступных заданий нет.")
            return

        markup = types.InlineKeyboardMarkup()
        for t_id, title, reward in tasks:
            markup.add(types.InlineKeyboardButton(f"{title} — {reward} руб.", callback_data=f"user_task_{t_id}"))
        bot.send_message(message.chat.id, "Выберите задание из списка:", reply_markup=markup)

    elif text == "🖥 Проверить баланс":
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("SELECT balance, requisites FROM users WHERE user_id = ?", (uid,))
        bal, req = cursor.fetchone()
        conn.close()

        markup = types.InlineKeyboardMarkup(row_width=1)
        markup.add(
            types.InlineKeyboardButton("⚙️ Добавить/Изменить реквизиты", callback_data="change_req"),
            types.InlineKeyboardButton("💳 Вывести средства", callback_data="request_payout")
        )
        
        msg_text = (
            f"💰 **Ваш баланс:** {bal:.2f} руб.\n\n"
            f"📌 **Ваши реквизиты:** `{req}`\n\n"
            f"ℹ️ *Минимальная сумма вывода — 100 рублей.*"
        )
        bot.send_message(message.chat.id, msg_text, parse_mode="Markdown", reply_markup=markup)

    elif text == "👥 Реферальная программа":
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users WHERE referrer_id = ?", (uid,))
        ref_count = cursor.fetchone()[0]
        conn.close()

        bot_info = bot.get_me()
        ref_link = f"https://t.me/{bot_info.username}?start={uid}"
        
        msg_text = (
            f"👥 **Реферальная программа**\n\n"
            f"Приглашайте друзей и получайте **5%** от каждого их заработка!\n\n"
            f"🔗 **Ваша ссылка:** `{ref_link}`\n"
            f"📊 **Приглашено человек:** {ref_count}"
        )
        bot.send_message(message.chat.id, msg_text, parse_mode="Markdown")

    elif text == "📚 О боте":
        markup = types.InlineKeyboardMarkup(row_width=1)
        markup.add(
            types.InlineKeyboardButton("💬 Общий чат", url=LINK_CHAT),
            types.InlineKeyboardButton("👨‍💻 Связь со мной", url=LINK_CONTACT),
            types.InlineKeyboardButton("📈 Выплаты", url=LINK_PAYMENTS)
        )
        bot.send_message(message.chat.id, "Информация и полезные ссылки:", reply_markup=markup)

    # === ЧАСТЬ ВЛАДЕЛЬЦА ===
    elif text == "➕ Создать задание" and uid == ADMIN_ID:
        msg = bot.send_message(message.chat.id, "Введите название задания:")
        bot.register_next_step_handler(msg, admin_add_title)

    elif text == "📝 Управление заданиями" and uid == ADMIN_ID:
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("SELECT id, title FROM tasks")
        tasks = cursor.fetchall()
        conn.close()

        if not tasks:
            bot.send_message(message.chat.id, "Список заданий пуст.")
            return

        markup = types.InlineKeyboardMarkup()
        for t_id, title in tasks:
            markup.add(
                types.InlineKeyboardButton(f"✏️ {title}", callback_data=f"edittask_{t_id}"),
                types.InlineKeyboardButton("❌ Удалить", callback_data=f"deltask_{t_id}")
            )
        bot.send_message(message.chat.id, "Выберите задание для редактирования или удаления:", reply_markup=markup)

# --- ИЗМЕНЕНИЕ И ПОДТВЕРЖДЕНИЕ РЕКВИЗИТОВ ---
@bot.callback_query_handler(func=lambda call: call.data == "change_req")
def change_req_callback(call):
    msg = bot.send_message(call.message.chat.id, "Укажите ваши реквизиты (номер карты/телефона, банк):")
    bot.register_next_step_handler(msg, ask_confirm_requisites)

def ask_confirm_requisites(message):
    req_text = message.text
    uid = message.from_user.id
    
    pending_requisites[uid] = req_text
    
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton("✅ Да, верно", callback_data="confirm_req_yes"),
        types.InlineKeyboardButton("❌ Изменить", callback_data="change_req")
    )
    
    bot.send_message(
        message.chat.id,
        f"Вы указали правильные реквизиты?\n\n📌 **Ваши реквизиты:** `{req_text}`",
        parse_mode="Markdown",
        reply_markup=markup
    )

@bot.callback_query_handler(func=lambda call: call.data == "confirm_req_yes")
def save_confirmed_requisites(call):
    uid = call.from_user.id
    
    req_text = pending_requisites.get(uid)
    if req_text:
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET requisites = ? WHERE user_id = ?", (req_text, uid))
        conn.commit()
        conn.close()
        del pending_requisites[uid]

    bot.answer_callback_query(call.id, "Реквизиты сохранены!")
    bot.send_message(call.message.chat.id, "✅ Реквизиты успешно сохранены!")

# --- ВЫВОД СРЕДСТВ ---
@bot.callback_query_handler(func=lambda call: call.data == "request_payout")
def start_payout(call):
    uid = call.from_user.id
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    cursor.execute("SELECT balance, requisites FROM users WHERE user_id = ?", (uid,))
    row = cursor.fetchone()
    conn.close()

    bal = row[0] if row else 0.0
    req = row[1] if row else "Не указаны"

    # 1. ЖЁСТКАЯ ПРОВЕРКА НА НАЛИЧИЕ РЕКВИЗИТОВ
    if not req or req.strip() == "" or req == "Не указаны":
        bot.answer_callback_query(
            call.id, 
            "❌ Вывод недоступен! Сначала укажите реквизиты.", 
            show_alert=True
        )
        
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("⚙️ Указать реквизиты", callback_data="change_req"))
        
        bot.send_message(
            call.message.chat.id,
            "⚠️ **Вывод средств заблокирован!**\n\n"
            "Вы не можете вывести деньги, пока не укажете свои реквизиты.\n"
            "Нажмите на кнопку ниже, чтобы добавить карту или номер:",
            parse_mode="Markdown",
            reply_markup=markup
        )
        return  # Прерываем выполнение

    # 2. ПРОВЕРКА МИНИМАЛЬНОГО БАЛАНСА
    if bal < 100:
        bot.answer_callback_query(call.id, "Недостаточно средств!", show_alert=True)
        bot.send_message(
            call.message.chat.id, 
            f"❌ Минимальная сумма вывода — 100 руб.\nУ вас на балансе: {bal:.2f} руб."
        )
        return

    msg = bot.send_message(
        call.message.chat.id,
        f"Введите сумму вывода (от 100 до {bal:.2f} руб.):"
    )
    bot.register_next_step_handler(msg, process_payout_amount, bal, req)

def process_payout_amount(message, max_bal, req):
    uid = message.from_user.id
    username = f"@{message.from_user.username}" if message.from_user.username else f"ID: {uid}"

    try:
        amount = float(message.text.replace(',', '.'))
    except ValueError:
        bot.send_message(message.chat.id, "❌ Неверный формат. Введите число. Вывод отменен.")
        return

    if amount < 100:
        bot.send_message(message.chat.id, "❌ Минимальная сумма вывода — 100 рублей. Вывод отменен.")
        return

    if amount > max_bal:
        bot.send_message(message.chat.id, f"❌ У вас нет такой суммы. Максимум доступно: {max_bal:.2f} руб. Вывод отменен.")
        return

    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (amount, uid))
    cursor.execute("SELECT balance FROM users WHERE user_id = ?", (uid,))
    new_bal = cursor.fetchone()[0]
    conn.commit()
    conn.close()

    bot.send_message(
        message.chat.id,
        "✅ **Заявка на вывод успешно создана!**\n\n"
        "Ваши деньги придут в течение 72 часов (обычно раньше).",
        parse_mode="Markdown"
    )

    # Кнопки подтверждения/отклонения вывода для администратора
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton("✅ Одобрить", callback_data=f"po_app_{uid}_{amount}"),
        types.InlineKeyboardButton("❌ Не одобрить", callback_data=f"po_rej_{uid}_{amount}")
    )

    admin_alert = (
        f"🚨 **НОВАЯ ЗАЯВКА НА ВЫВОД!**\n\n"
        f"👤 **Пользователь:** {username}\n"
        f"🆔 **ID:** `{uid}`\n"
        f"💰 **Сумма вывода:** {amount:.2f} руб.\n"
        f"💳 **Реквизиты:** `{req}`\n"
        f"📊 **Остаток на балансе:** {new_bal:.2f} руб."
    )
    bot.send_message(ADMIN_ID, admin_alert, parse_mode="Markdown", reply_markup=markup)

# --- ОБРАБОТКА ВЫВОДА АДМИНИСТРАТОРОМ ---
@bot.callback_query_handler(func=lambda call: call.data.startswith(("po_app_", "po_rej_")))
def handle_payout_approval(call):
    data = call.data.split("_")
    action = data[1]
    client_id = int(data[2])
    amount = float(data[3])

    if action == "app":
        # Убираем кнопки и обновляем текст у админа
        new_text = call.message.text + "\n\n✅ **ВЫВОД СОВЕРШЕН (ОДОБРЕНО)**"
        bot.edit_message_text(new_text, call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=None)
        
        # Уведомляем пользователя
        try:
            bot.send_message(
                client_id,
                f"🎉 **Заявка на вывод выполнена!**\n\n"
                f"Ваш вывод на сумму **{amount:.2f} руб.** успешно совершен и отправлен по вашим реквизитам.",
                parse_mode="Markdown"
            )
        except:
            pass
        bot.answer_callback_query(call.id, "Вывод одобрен!")

    elif action == "rej":
        bot.answer_callback_query(call.id)
        msg = bot.send_message(ADMIN_ID, "Укажите причину отказа в выводе средств:")
        bot.register_next_step_handler(msg, process_payout_rejection_reason, client_id, amount, call.message)

def process_payout_rejection_reason(message, client_id, amount, orig_message):
    reason = message.text

    # Возвращаем деньги на баланс пользователя
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, client_id))
    conn.commit()
    conn.close()

    # Обновляем сообщение у админа
    new_text = orig_message.text + f"\n\n❌ **ВЫВОД ОТКЛОНЕН**\nПричина: {reason}"
    bot.edit_message_text(new_text, orig_message.chat.id, orig_message.message_id, parse_mode="Markdown", reply_markup=None)

    # Уведомляем пользователя и сообщаем о возврате средств
    try:
        bot.send_message(
            client_id,
            f"❌ **Вывод средств не удался**\n\n"
            f"Ваша заявка на вывод **{amount:.2f} руб.** была отклонена.\n"
            f"**Причина:** {reason}\n\n"
            f"💰 Средства вернулись на ваш баланс.",
            parse_mode="Markdown"
        )
    except:
        pass

    bot.send_message(ADMIN_ID, "Уведомление об отказе отправлено, средства возвращены на баланс пользователя.")

# --- ПРОСМОТР И ВЫПОЛНЕНИЕ ЗАДАНИЯ ---
@bot.callback_query_handler(func=lambda call: call.data.startswith("user_task_"))
def show_task_callback(call):
    t_id = int(call.data.split("_")[2])
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    cursor.execute("SELECT title, reward FROM tasks WHERE id = ?", (t_id,))
    task = cursor.fetchone()
    conn.close()

    if task:
        title, reward = task
        text = f"📌 **Задание:** {title}\n💰 **Оплата:** {reward} руб."
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("✅ Выполнить", callback_data=f"submit_task_{t_id}"))
        bot.send_message(call.message.chat.id, text, parse_mode="Markdown", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith("submit_task_"))
def submit_task_start(call):
    t_id = int(call.data.split("_")[2])
    
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    cursor.execute("SELECT title, instruction, photos FROM tasks WHERE id = ?", (t_id,))
    task = cursor.fetchone()
    conn.close()

    if not task:
        bot.answer_callback_query(call.id, "Задание не найдено.")
        return

    title, inst, photos_json = task
    photos = json.loads(photos_json) if photos_json else []

    bot.send_message(call.message.chat.id, f"📖 **Инструкция к заданию «{title}»:**", parse_mode="Markdown")

    # Картинки инструкции
    if photos:
        if len(photos) == 1:
            bot.send_photo(call.message.chat.id, photos[0])
        else:
            media = [types.InputMediaPhoto(p) for p in photos]
            bot.send_media_group(call.message.chat.id, media)

    # Текст инструкции
    if inst:
        bot.send_message(call.message.chat.id, inst)

    cancel_markup = types.InlineKeyboardMarkup()
    cancel_markup.add(types.InlineKeyboardButton("❌ Отказаться от выполнения", callback_data="cancel_task_execution"))

    msg = bot.send_message(
        call.message.chat.id, 
        "💬 **Отправьте подтверждение выполнения по инструкции:**", 
        parse_mode="Markdown",
        reply_markup=cancel_markup
    )
    bot.register_next_step_handler(msg, process_submission, t_id)

# --- ОТМЕНА ВЫПОЛНЕНИЯ ПО КНОПКЕ ---
@bot.callback_query_handler(func=lambda call: call.data == "cancel_task_execution")
def cancel_task_execution(call):
    bot.clear_step_handler_by_chat_id(call.message.chat.id)
    if call.from_user.id in pending_submissions:
        del pending_submissions[call.from_user.id]
    bot.answer_callback_query(call.id, "Выполнение отменено")
    bot.send_message(call.message.chat.id, "🚫 Вы отказались от выполнения задания.")

# --- ОБРАБОТКА СДАЧИ ОТЧЕТА (ПОДТВЕРЖДЕНИЕ) ---
def process_submission(message, t_id):
    uid = message.from_user.id

    # Если пользователь нажал на кнопку главного меню
    if message.text in MENU_BUTTONS:
        cancel_markup = types.InlineKeyboardMarkup()
        cancel_markup.add(types.InlineKeyboardButton("❌ Отказаться от выполнения", callback_data="cancel_task_execution"))
        
        msg = bot.send_message(
            message.chat.id,
            "⚠️ **Вы всё ещё находитесь в процессе сдачи задания!**\n\n"
            "💬 Отправьте подтверждение выполнения по инструкции:\n"
            "Если вы хотите выйти в меню — нажмите кнопку «Отказаться от выполнения» ниже 👇",
            parse_mode="Markdown",
            reply_markup=cancel_markup
        )
        bot.register_next_step_handler(msg, process_submission, t_id)
        return

    # Сохраняем временно отчёт юзера
    pending_submissions[uid] = {
        'task_id': t_id,
        'photo': message.photo[-1].file_id if message.photo else None,
        'caption': message.caption or "",
        'text': message.text if not message.photo else None
    }

    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("📤 Отправить", callback_data="confirm_send_task"),
        types.InlineKeyboardButton("↩️ Вернуться к выполнению", callback_data=f"retry_task_{t_id}")
    )

    bot.send_message(
        message.chat.id,
        "❓ **Отправить выполненное задание?**",
        parse_mode="Markdown",
        reply_markup=markup
    )

# --- КНОПКА "ВЕРНУТЬСЯ К ВЫПОЛНЕНИЮ" ---
@bot.callback_query_handler(func=lambda call: call.data.startswith("retry_task_"))
def retry_task_execution(call):
    uid = call.from_user.id
    t_id = int(call.data.split("_")[2])
    
    if uid in pending_submissions:
        del pending_submissions[uid]

    bot.answer_callback_query(call.id)
    
    cancel_markup = types.InlineKeyboardMarkup()
    cancel_markup.add(types.InlineKeyboardButton("❌ Отказаться от выполнения", callback_data="cancel_task_execution"))

    msg = bot.send_message(
        call.message.chat.id,
        "💬 **Отправьте подтверждение выполнения по инструкции:**",
        parse_mode="Markdown",
        reply_markup=cancel_markup
    )
    bot.register_next_step_handler(msg, process_submission, t_id)

# --- КНОПКА "ОТПРАВИТЬ" (ОТПРАВКА АДМИНУ) ---
@bot.callback_query_handler(func=lambda call: call.data == "confirm_send_task")
def confirm_send_task(call):
    uid = call.from_user.id
    submission = pending_submissions.get(uid)

    if not submission:
        bot.answer_callback_query(call.id, "Ошибка! Отчёт не найден.", show_alert=True)
        return

    bot.answer_callback_query(call.id)
    bot.edit_message_text("Ожидайте проверки задания ⌛️", call.message.chat.id, call.message.message_id)

    t_id = submission['task_id']
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    cursor.execute("SELECT title FROM tasks WHERE id = ?", (t_id,))
    t_title_res = cursor.fetchone()
    t_title = t_title_res[0] if t_title_res else "Задание"
    conn.close()

    user_info = f"@{call.from_user.username}" if call.from_user.username else f"ID: {uid}"

    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton("✅ Одобрить", callback_data=f"app_{uid}_{t_id}"),
        types.InlineKeyboardButton("❌ Отклонить", callback_data=f"rej_{uid}")
    )

    admin_msg = (
        f"📥 **Новый отчёт на проверку!**\n\n"
        f"📌 **Задание:** {t_title}\n"
        f"👤 **Исполнитель:** {user_info}"
    )
    bot.send_message(ADMIN_ID, admin_msg, parse_mode="Markdown")

    if submission['photo']:
        bot.send_photo(ADMIN_ID, submission['photo'], caption=submission['caption'], reply_markup=markup)
    else:
        bot.send_message(ADMIN_ID, f"💬 **Текст отчета:**\n{submission['text']}", reply_markup=markup)

    del pending_submissions[uid]

# --- ПРОВЕРКА ОТЧЕТА ВЛАДЕЛЬЦЕМ ---
@bot.callback_query_handler(func=lambda call: call.data.startswith(("app_", "rej_")))
def handle_approval(call):
    data = call.data.split("_")
    action = data[0]
    client_id = int(data[1])

    if action == "app":
        t_id = int(data[2])
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("SELECT reward FROM tasks WHERE id = ?", (t_id,))
        reward = cursor.fetchone()[0]
        conn.close()

        add_balance(client_id, reward)
        bot.send_message(client_id, "Задание выполнено успешно ✅")
        bot.answer_callback_query(call.id, "Задание одобрено!")
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)

    elif action == "rej":
        msg = bot.send_message(ADMIN_ID, "Укажите причину отклонения:")
        bot.register_next_step_handler(msg, send_rejection_reason, client_id)
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)

def send_rejection_reason(message, client_id):
    reason = message.text
    bot.send_message(client_id, f"Задание отклонено ❌\nПричина: {reason}")
    bot.send_message(ADMIN_ID, "Уведомление об отклонении отправлено пользователю.")

# --- УДАЛЕНИЕ ЗАДАНИЯ ---
@bot.callback_query_handler(func=lambda call: call.data.startswith("deltask_"))
def admin_delete_task(call):
    t_id = int(call.data.split("_")[1])
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM tasks WHERE id = ?", (t_id,))
    conn.commit()
    conn.close()
    bot.answer_callback_query(call.id, "Удалено")
    bot.send_message(ADMIN_ID, "🗑 Задание успешно удалено!")

# --- РЕДАКТИРОВАНИЕ ЗАДАНИЯ ВЛАДЕЛЬЦЕМ ---
@bot.callback_query_handler(func=lambda call: call.data.startswith("edittask_"))
def admin_edit_task_start(call):
    t_id = int(call.data.split("_")[1])
    msg = bot.send_message(ADMIN_ID, "Введите новое название задания:")
    bot.register_next_step_handler(msg, admin_edit_title, t_id)

def admin_edit_title(message, t_id):
    title = message.text
    msg = bot.send_message(ADMIN_ID, "Введите новую сумму оплаты (число):")
    bot.register_next_step_handler(msg, admin_edit_reward, t_id, title)

def admin_edit_reward(message, t_id, title):
    try:
        reward = float(message.text.replace(',', '.'))
        
        msg = bot.send_message(
            ADMIN_ID, 
            "Отправьте текст инструкции и/или картинки для задания:"
        )
        
        temp_task_creation[ADMIN_ID] = {
            'title': title,
            'reward': reward,
            'instruction': "",
            'photos': [],
            'is_edit': True,
            't_id': t_id
        }
        bot.register_next_step_handler(msg, admin_collect_inst)
    except ValueError:
        bot.send_message(ADMIN_ID, "Ошибка: введите число. Редактирование отменено.")

# --- ДОБАВЛЕНИЕ ЗАДАНИЯ ВЛАДЕЛЬЦЕМ ---
def admin_add_title(message):
    title = message.text
    msg = bot.send_message(ADMIN_ID, "Введите сумму оплаты (число):")
    bot.register_next_step_handler(msg, admin_add_reward, title)

def admin_add_reward(message, title):
    try:
        reward = float(message.text.replace(',', '.'))
        
        msg = bot.send_message(
            ADMIN_ID, 
            "Отправьте текст инструкции и/или картинки для задания:"
        )
        
        temp_task_creation[ADMIN_ID] = {
            'title': title,
            'reward': reward,
            'instruction': "",
            'photos': [],
            'is_edit': False,
            't_id': 0
        }
        bot.register_next_step_handler(msg, admin_collect_inst)
    except ValueError:
        bot.send_message(ADMIN_ID, "Ошибка: введите число. Добавление отменено.")

def admin_collect_inst(message):
    if ADMIN_ID not in temp_task_creation:
        return

    data = temp_task_creation[ADMIN_ID]

    if message.photo:
        data['photos'].append(message.photo[-1].file_id)
        if message.caption:
            data['instruction'] += message.caption + "\n"
    elif message.text:
        data['instruction'] += message.text + "\n"

    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("✅ Сохранить инструкцию", callback_data="confirm_save_instruction"),
        types.InlineKeyboardButton("↩️ Вернуться к написанию инструкции", callback_data="retry_write_instruction")
    )

    bot.send_message(
        ADMIN_ID,
        "❓ **Сохранить инструкцию?**",
        parse_mode="Markdown",
        reply_markup=markup
    )

@bot.callback_query_handler(func=lambda call: call.data == "retry_write_instruction")
def retry_write_instruction(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(
        ADMIN_ID,
        "💬 **Отправьте дополнение к инструкции (текст или картинки):**",
        parse_mode="Markdown"
    )
    bot.register_next_step_handler(msg, admin_collect_inst)

@bot.callback_query_handler(func=lambda call: call.data == "confirm_save_instruction")
def confirm_save_instruction(call):
    data = temp_task_creation.get(ADMIN_ID)
    if not data:
        bot.answer_callback_query(call.id, "Данные не найдены.", show_alert=True)
        return

    title = data['title']
    reward = data['reward']
    inst = data['instruction'].strip()
    photos_json = json.dumps(data['photos'])
    is_edit = data.get('is_edit', False)
    t_id = data.get('t_id', 0)

    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()

    if not is_edit:
        cursor.execute(
            "INSERT INTO tasks (title, instruction, reward, photos) VALUES (?, ?, ?, ?)",
            (title, inst, reward, photos_json)
        )
        bot.send_message(ADMIN_ID, f"✅ Задание «{title}» со стоимостью {reward} руб. успешно добавлено!")
    else:
        cursor.execute(
            "UPDATE tasks SET title = ?, instruction = ?, reward = ?, photos = ? WHERE id = ?",
            (title, inst, reward, photos_json, t_id)
        )
        bot.send_message(ADMIN_ID, f"✅ Задание «{title}» успешно обновлено!")

    conn.commit()
    conn.close()

    del temp_task_creation[ADMIN_ID]
    bot.clear_step_handler_by_chat_id(ADMIN_ID)
    bot.answer_callback_query(call.id, "Сохранено!")

# --- ЗАПУСК ---
if __name__ == "__main__":
    print("Бот успешно запущен!")
    import os
from threading import Thread
from flask import Flask

# Вшитый простой веб-сервер, чтобы Render думал, что это сайт
app = Flask(__name__)


@app.route('/')
def home():
  return 'Bot is running!'


def run():
  # Render автоматически передаёт номер порта в переменную окружения PORT
  port = int(os.environ.get('PORT', 8080))
  app.run(host='0.0.0.0', port=port)


if __name__ == '__main__':
  # Запускаем веб-сервер в отдельном потоке
  t = Thread(target=run)
  t.start()

  print('Бот успешно запущен!')
  # Запускаем самого бота
  bot.infinity_polling()
