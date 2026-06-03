import sys
import io
import os
import threading
import base64
import time

from dotenv import load_dotenv

# Завантажуємо дефолтні значення з .env.example (якщо там з'явились нові ключі)
if os.path.exists(".env.example"):
    load_dotenv(".env.example")
# Перезаписуємо їх значеннями з вашого особистого .env (якщо він існує)
if os.path.exists(".env"):
    load_dotenv(".env", override=True)

import mss
import requests
from PIL import Image
from mistralai.client import Mistral

BOT_TOKEN          = os.getenv("BOT_TOKEN")
CHAT_ID            = os.getenv("CHAT_ID")
MISTRAL_API_KEY    = os.getenv("MISTRAL_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
GEMINI_API_KEY     = os.getenv("GEMINI_API_KEY")

# Налаштування з .env
HOTKEY             = os.getenv("HOTKEY", "ctrl+q")
QUIT_HOTKEY        = os.getenv("QUIT_HOTKEY", "ctrl+esc")
SOLVER_MODEL       = os.getenv("SOLVER_MODEL", "mistral-large-latest")
AI_PROVIDER        = os.getenv("AI_PROVIDER", "mistral").lower()

IS_WIN = sys.platform == "win32"

if IS_WIN:
    import ctypes
    ctypes.windll.user32.ShowWindow(
        ctypes.windll.kernel32.GetConsoleWindow(), 0
    )

_mistral = Mistral(api_key=MISTRAL_API_KEY)

if AI_PROVIDER == "gemini":
    if GEMINI_API_KEY and GEMINI_API_KEY != "ваш_ключ_від_google_studio_тут":
        # Використовуємо офіційний Google Gemini API
        from google import genai
        from google.genai import types
        
        _gemini_client = genai.Client(api_key=GEMINI_API_KEY)
        # Встановлюємо Flash Lite (gemini-2.0-flash-lite-preview-02-27 або gemini-2.5-flash-lite)
        # Оскільки 3.1 ще не існує, використовую найновішу доступну версію Flash Lite від Google
        _gemini_model = "gemini-3.1-flash-lite"
        _use_openrouter = False
    else:
        # Використовуємо OpenRouter як fallback
        from openai import OpenAI
        if not OPENROUTER_API_KEY:
            print("❌ Помилка: OPENROUTER_API_KEY не знайдено!")
        
        _openrouter = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=OPENROUTER_API_KEY or "not-found",
        )
        # Для OpenRouter
        _gemini_model = "google/gemini-2.0-flash-lite-preview-02-27:free"
        _use_openrouter = True


def make_screenshot() -> io.BytesIO:
    with mss.MSS() as sct:
        shot = sct.grab(sct.monitors[0])
        img  = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        buf  = io.BytesIO()
        img.save(buf, "JPEG", quality=90, optimize=True)
        buf.seek(0)
        return buf


_EXTRACT_PROMPT = (
    "Витягни з цього скріншота текст питання або завдання дослівно. "
    "Якщо є варіанти відповідей — перерахуй їх також. "
    "Не вирішуй самостійно, лише точно перепиши текст з екрану."
)

_SOLVE_PROMPT_MISTRAL = (
    "Дай правильну відповідь і поясни її у двох реченнях. "
    "Якщо є варіанти — вкажи який правильний і чому. "
    "Якщо правильних варіантів декілька, то назви всі правильні. "
    "ВАЖЛИВО: не використовуй LaTeX-розмітку (\\frac, \\cdot, \\[ тощо). "
    "Пиши математику звичайним текстом: дроби як 11/3, "
    "степені як 3^10, множення як ×, корінь як √."
)

_SOLVE_PROMPT_GEMINI = (
    "Виріши завдання детально, перевір відповідь крок за кроком. "
    "Переконайся, що обрано правильний варіант. "
    "Не використовуй LaTeX: дроби як 11/3, степені як 3^10, множення як ×."
)

_COMPRESS_PROMPT = (
    "Ось рішення завдання:\n\n{solution}\n\n"
    "Якщо правильних варіантів декілька, то назви всі правильні. "
    "ВАЖЛИВО: не використовуй LaTeX-розмітку (\\frac, \\cdot, \\[ тощо). "
    "Пиши математику звичайним текстом: дроби як 11/3, "
    "степені як 3^10, множення як ×, корінь як √."
    "Видай ТІЛЬКИ фінальну відповідь одним рядком. "
    "Якщо є літера варіанту — напиши її та значення. Приклад: 'Б — 180 см' або 'Д — 42'. "
    "Якщо варіантів немає — реченням. "
    "Жодних пояснень, жодних обчислень."
)


def extract_question(buf: io.BytesIO) -> str:
    if AI_PROVIDER == "mistral":
        image_b64 = base64.b64encode(buf.read()).decode()
        response = _mistral.chat.complete(
            model="pixtral-12b-2409",
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                    {"type": "text", "text": _EXTRACT_PROMPT}
                ]
            }]
        )
        return response.choices[0].message.content
    else:
        if _use_openrouter:
            image_b64 = base64.b64encode(buf.read()).decode()
            response = _openrouter.chat.completions.create(
                model=_gemini_model,
                max_tokens=1000,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                        {"type": "text", "text": _EXTRACT_PROMPT}
                    ]
                }]
            )
            return response.choices[0].message.content
        else:
            # Офіційний Google GenAI API
            img = Image.open(buf)
            response = _gemini_client.models.generate_content(
                model=_gemini_model,
                contents=[
                    img,
                    _EXTRACT_PROMPT
                ]
            )
            return response.text


def solve_question(question: str) -> str:
    if AI_PROVIDER == "mistral":
        response = _mistral.chat.complete(
            model=SOLVER_MODEL,
            messages=[{"role": "user", "content": f"{question}\n\n{_SOLVE_PROMPT_MISTRAL}"}]
        )
        return response.choices[0].message.content
    else:
        if _use_openrouter:
            response = _openrouter.chat.completions.create(
                model=_gemini_model,
                max_tokens=3000,
                messages=[{"role": "user", "content": f"{question}\n\n{_SOLVE_PROMPT_GEMINI}"}]
            )
            return response.choices[0].message.content
        else:
            # Офіційний Google GenAI API
            response = _gemini_client.models.generate_content(
                model=_gemini_model,
                contents=[
                    f"{question}\n\n{_SOLVE_PROMPT_GEMINI}"
                ]
            )
            return response.text


def compress_answer(solution: str) -> str:
    response = _mistral.chat.complete(
        model=SOLVER_MODEL,
        messages=[{"role": "user", "content": _COMPRESS_PROMPT.format(solution=solution)}]
    )
    return response.choices[0].message.content


def send_message(text: str):
    if not text:
        print("⚠️ Попередження: текст для відправки порожній!")
        return

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={"chat_id": CHAT_ID, "text": text},
            timeout=30,
        )
        if response.status_code != 200:
            print(f"⚠️ Помилка від Telegram API: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"Помилка відправки в Telegram: {e}")


def on_hotkey():
    def worker():
        try:
            print(f"📸 Скріншот! AI: {AI_PROVIDER}")
            buf = make_screenshot()
            
            print("⏳ Зчитую текст із зображення...")
            question = extract_question(buf)
            
            print("⏳ Генерую відповідь...")
            answer = solve_question(question)
            
            if AI_PROVIDER == "gemini":
                answer = compress_answer(answer)
                
            print("📩 Відправляю в Telegram...")
            send_message(answer)
            print("✅ Готово!")
        except Exception as e:
            print(f"❌ Помилка під час обробки: {e}")
            send_message(f"Помилка: {e}")
    threading.Thread(target=worker, daemon=True).start()


def _to_pynput(hotkey: str) -> str:
    parts = hotkey.lower().split("+")
    res = []
    for p in parts:
        if p in ('ctrl', 'alt', 'shift', 'cmd', 'super', 'win', 'option', 'esc'):
            res.append(f"<{p}>")
        elif len(p) > 1 and not p.startswith('<'):
            res.append(f"<{p}>")
        else:
            res.append(p)
    return "+".join(res)


def main():
    if not BOT_TOKEN or BOT_TOKEN == "None":
        print("❌ Помилка: BOT_TOKEN не знайдено! Перевірте файл .env")
        return
        
    print(f"🚀 Програма працює у фоні!")
    print(f"👉 Натисніть '{HOTKEY}' щоб зробити скріншот.")
    print(f"👉 Натисніть '{QUIT_HOTKEY}' щоб повністю вийти.")

    if IS_WIN:
        import keyboard
        keyboard.add_hotkey(HOTKEY, on_hotkey, suppress=True)
        _stop = threading.Event()
        keyboard.add_hotkey(QUIT_HOTKEY, _stop.set, suppress=True)
        _stop.wait()
        keyboard.unhook_all()
    else:
        from pynput import keyboard as kb

        def on_quit():
            print("🛑 Вихід з програми...")
            # Примусово вбиваємо процес, якщо м'яка зупинка не спрацювала
            os._exit(0)

        h = kb.GlobalHotKeys({
            _to_pynput(HOTKEY): on_hotkey,
            _to_pynput(QUIT_HOTKEY): on_quit
        })
        h.run()


if __name__ == "__main__":
    main()