import ccxt
import pandas as pd
import time
import json
import os
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters, ContextTypes

# ==================== НАСТРОЙКИ ====================
TELEGRAM_TOKEN = '8218751419:AAHaHrpizBUkHHzo5IVwKyOJEd42EReB-9o'

symbol = 'GIGGLEUSDT'
main_timeframe = '5m'
extra_timeframes = ['1h', '4h', '1d']

ema_fast, ema_slow = 9, 21
rsi_length = 14
rsi_long, rsi_short = 52, 48

exchange = ccxt.binanceusdm({'enableRateLimit': True})

DATA_FILE = "giggle_users.json"

# Загружаем данные при старте
if os.path.exists(DATA_FILE):
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        users = json.load(f)
    print(f"Загружено {len(users)} пользователей из {DATA_FILE}")
else:
    users = {}

# Сохраняем при любом изменении
def save_users():
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)

# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ====================
def get_user_data(chat_id):
    chat_id = str(chat_id)
    if chat_id not in users:
        users[chat_id] = {
            "in_position": False,
            "direction": None,
            "entry_price": None,
            "target_percent": 1.0,
            "last_strength": None,
            "last_signal_direction": None,
            "target_reached_sent": False
        }
        save_users()
    return users[chat_id]

def calculate_ema(series, length):
    return series.ewm(span=length, adjust=False).mean()

def calculate_rsi(series, length):
    delta = series.diff()
    gain = delta.where(delta > 0, 0).rolling(window=length).mean()
    loss = -delta.where(delta < 0, 0).rolling(window=length).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

def is_green_candle(df):
    if len(df) < 1: return None
    return df['close'].iloc[-1] > df['open'].iloc[-1]

async def get_current_price():
    try:
        return exchange.fetch_ticker(symbol)['last']
    except:
        return None

# ==================== ОТПРАВКА СИГНАЛА ====================
async def send_signal(context: ContextTypes.DEFAULT_TYPE, chat_id: int, direction: str, price: float, strength: str):
    user = get_user_data(chat_id)
    if user["in_position"] and user["direction"] == direction:
        return

    green_circle = "🟢"
    red_circle = "🔴"
    circle = green_circle if direction == "LONG" else red_circle

    if strength == "false":
        text = f"Монета GIGGLE - ложный сигнал {direction}, не обращай внимания 🍄"
        reply_markup = None
    else:
        button_text = f"Я уже зашёл в {direction} {circle}"
        keyboard = [[InlineKeyboardButton(button_text, callback_data=f"entered_{direction}_{strength}")]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        if strength == "weak":
            text = f"Монета GIGGLE - потенциально СЛАБЫЙ сигнал {circle}{direction}{circle}. Больше 2% вряд ли возьмёшь 💁‍♂️"
        elif strength == "good":
            text = f"Монета GIGGLE - потенциально НЕПЛОХОЙ сигнал {circle}{direction}{circle}. Есть вероятность взять 1-4% 👌"
        else:
            text = f"Монета GIGGLE - потенциально ХОРОШИЙ сигнал {circle}{direction}{circle}. Есть вероятность взять 1-9+% 🫦"
        text += f"\nЦена: {price:.4f}"

    await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)

# ==================== ОБНОВЛЕНИЯ И УВЕДОМЛЕНИЯ ====================
async def check_target_profit(context: ContextTypes.DEFAULT_TYPE):
    for chat_id, user in list(users.items()):
        if not user["in_position"] or user["target_reached_sent"]:
            continue
        price = await get_current_price()
        if not price: continue
        profit = (price - user["entry_price"]) / user["entry_price"] * 100 if user["direction"] == "LONG" else (user["entry_price"] - price) / user["entry_price"] * 100
        if profit >= user["target_percent"]:
            circle = "🟢" if user["direction"] == "LONG" else "🔴"
            await context.bot.send_message(
                chat_id=int(chat_id),
                text=f"На сейчас у нас {user['target_percent']}% прибыли по {user['direction']}! {circle}\nМожно зафиксировать половину суммы лимиткой и передвинуть стоп в безубыток."
            )
            user["target_reached_sent"] = True
            save_users()

async def send_profit_update(context: ContextTypes.DEFAULT_TYPE):
    for chat_id, user in list(users.items()):
        if not user["in_position"]: continue
        price = await get_current_price()
        if not price: continue
        profit = (price - user["entry_price"]) / user["entry_price"] * 100 if user["direction"] == "LONG" else (user["entry_price"] - price) / user["entry_price"] * 100
        sign = "+" if profit >= 0 else ""
        circle = "🟢" if user["direction"] == "LONG" else "🔴"
        keyboard = [[InlineKeyboardButton(f"Я уже вышел из {user['direction']} {circle}", callback_data="exit_position")]]
        await context.bot.send_message(
            chat_id=int(chat_id),
            text=f"Текущая нереализованная прибыль по {user['direction']}: {sign}{profit:.2f}%\nВход: {user['entry_price']:.4f} → Сейчас: {price:.4f}",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

# ==================== ОБРАБОТЧИКИ ====================
async def start(update: ContextTypes.DEFAULT_TYPE, context: ContextTypes.DEFAULT_TYPE):
    get_user_data(update.effective_chat.id)  # создаём запись
    await update.message.reply_text("Привет! 👋 \n Я буду отправлять тебе сигналы для входа в лонг или шорт по монете GIGGLE. Я беру данные из фьючей на Бинансе, так что лучше торговать там \n\nСигналы будут четырех видов: ЛОЖНЫЙ, СЛАБЫЙ, НЕПЛОХОЙ и ХОРОШИЙ \n\nДля начала советую входить только в ХОРОШИЕ сигналы, обычно их бывает 2-5 в день. Когда освоишься, можно попробовать входить в НЕПЛОХИЕ \n\nСигналы типа ЛОЖНЫЙ или СЛАБЫЙ могут говорить лишь о скорой МАЛОВЕРОЯТНОЙ смене тренда, когда ты находишься в позиции. Просто так лучше в них НЕ ЗАХОДИТЬ \n\nЕсли ты уже зашел в сделку и получаешь ЛОЖНЫЙ или СЛАБЫЙ сигнал ПРОТИВОПОЛОЖНЫЙ твоей позиции, можно для своего спокойствия передвинуть стоп-лосс в безубыток, если он еще не там \n\nЕсли же ты, например, сидишь в ЛОНГЕ, а приходит противоположный НЕПЛОХОЙ или ХОРОШИЙ сигнал на ШОРТ- значит скорее всего произошел слом тренда и тебе стоит побыстрее закрыть текущую позицию и открыться в ШОРТ \n\n‼️ ВАЖНО: если НЕПЛОХОЙ или ХОРОШИЙ сигнал приходит от меня во время сильной свечи (0,7% и больше) на 5-минутном фрейме, или предыдущая свеча перед сигнальной была большой, то в такой сигнал заходим на малую сумму и с небольшим плечом. Или вообще нуевонах  \n\nТеперь жди сигнала, я отпишу когда что-то появится 🤙")

async def button_entered(update: ContextTypes.DEFAULT_TYPE, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.message.chat_id
    if not query.data.startswith("entered_"): return
    direction, strength = query.data.split("_")[1:]
    user = get_user_data(chat_id)
    user.update({
        "direction": direction,
        "last_strength": strength,
        "last_signal_direction": direction,
        "target_reached_sent": False
    })
    save_users()
    await query.edit_message_reply_markup(reply_markup=None)
    await query.message.reply_text("Напиши мне по какой цене зашёл в позицию, чтобы я следил за обстановкой. Например, 135.50")

async def button_exit(update: ContextTypes.DEFAULT_TYPE, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.message.chat_id
    user = get_user_data(chat_id)
    if not user["in_position"]: return
    price = await get_current_price() or 0
    profit = (price - user["entry_price"]) / user["entry_price"] * 100 if user["direction"] == "LONG" else (user["entry_price"] - price) / user["entry_price"] * 100
    sign = "+" if profit >= 0 else ""
    result = "Поздравляю" if profit >= 0 else "Сорян"
    await query.edit_message_text(
        f"{result}, на {user['direction']} мы заработали около {sign}{profit:.2f}%\nВход: {user['entry_price']:.4f} → Выход: {price:.4f}"
    )
    # Полный сброс
    users[str(chat_id)] = {
        "in_position": False, "direction": None, "entry_price": None,
        "target_percent": 1.0, "last_strength": None, "last_signal_direction": None,
        "target_reached_sent": False
    }
    save_users()

async def price_handler(update: ContextTypes.DEFAULT_TYPE, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = get_user_data(chat_id)
    if not user.get("direction"): return
    try:
        entry_price = float(update.message.text.strip().replace(",", "."))
    except:
        await update.message.reply_text("Пришли цену числом, например: 135.50")
        return
    target = 2.0 if user.get("last_strength") == "strong" else 1.0
    user.update({
        "in_position": True,
        "entry_price": entry_price,
        "target_percent": target,
        "target_reached_sent": False
    })
    save_users()
    await update.message.reply_text(
        f"Понял, ты зашёл в {user['direction']} по {entry_price}\n\n"
        f"Минимальная цель: {target}%. Буду присылать обновления каждые 5 минут и напишу при достижении цели"
    )

# ==================== ОСНОВНОЙ ЦИКЛ ====================
async def main_loop_once(context: ContextTypes.DEFAULT_TYPE):
    try:
        bars = exchange.fetch_ohlcv(symbol, main_timeframe, limit=100)
        df = pd.DataFrame(bars, columns=['timestamp','open','high','low','close','volume'])
        if len(df) < 50: return

        close = df['close']
        ema9 = calculate_ema(close, ema_fast)
        ema21 = calculate_ema(close, ema_slow)
        rsi = calculate_rsi(close, rsi_length)

        curr_ema9, curr_ema21 = ema9.iloc[-1], ema21.iloc[-1]
        prev_ema9, prev_ema21 = ema9.iloc[-2], ema21.iloc[-2]
        curr_rsi = rsi.iloc[-1]
        price = close.iloc[-1]

        bull = prev_ema9 <= prev_ema21 and curr_ema9 > curr_ema21
        bear = prev_ema9 >= prev_ema21 and curr_ema9 < curr_ema21
        long_entry = bull and curr_rsi > rsi_long
        short_entry = bear and curr_rsi < rsi_short
        if not (long_entry or short_entry): return

        bot_data = context.application.bot_data
        if time.time() - bot_data.get("last_signal_time", 0) < 60: return
        bot_data["last_signal_time"] = time.time()

        direction = "LONG" if long_entry else "SHORT"

        tf_results = {tf: is_green_candle(pd.DataFrame(exchange.fetch_ohlcv(symbol, tf, limit=3),
                     columns=['timestamp','open','high','low','close','volume'])) for tf in extra_timeframes}

        h1_green = tf_results.get('1h', False)
        signal_is_long = long_entry

        if (signal_is_long and not h1_green) or (not signal_is_long and h1_green):
            strength = "false"
        else:
            matches = sum(1 for tf in ['4h', '1d'] if tf_results.get(tf, False) == signal_is_long)
            strength = "weak" if matches == 0 else "good" if matches == 1 else "strong"

        for chat_id in users.keys():
            await send_signal(context, int(chat_id), direction, price, strength)

    except Exception as e:
        print(f"Ошибка в цикле: {e}")

# ==================== ЗАПУСК ====================
def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_entered, pattern="^entered_"))
    app.add_handler(CallbackQueryHandler(button_exit, pattern="^exit_position$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, price_handler))

    app.job_queue.run_repeating(main_loop_once, interval=12, first=5)
    app.job_queue.run_repeating(send_profit_update, interval=300, first=30)   # каждые 5 минут
    app.job_queue.run_repeating(check_target_profit, interval=15, first=15)  # проверка 1-2%

    print("GIGGLE БОТ С JSON-СОХРАНЕНИЕМ ЗАПУЩЕН! Все позиции вечные.")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()