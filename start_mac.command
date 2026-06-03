#!/bin/bash
cd "$(dirname "$0")"

# Встановлюємо залежності з файлу requirements_mac.txt
echo "Встановлюю залежності..."
pip3 install -r requirements_mac.txt

# Якщо у вас встановлено pip/python через Homebrew, іноді пакети ставляться в інше місце.
# Це перевірить чи є проблеми з пакетами:
python3 -c "import google.genai" 2>/dev/null || echo "⚠️ Не вдалося знайти google-genai, пробую інший спосіб..." && pip3 install google-genai

# Запускаємо основний скрипт
echo "Запускаю програму..."
# Запускаємо Python так, щоб термінал не закривався одразу в разі помилок
python3 screen_tg.py || (echo "Програма завершилася з помилкою. Натисніть Enter для виходу..." && read)
