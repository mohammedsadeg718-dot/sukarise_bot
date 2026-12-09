"""main.py — راه‌انداز یکپارچه: پنل + ربات در یک فرایند.

این فایل را در Pydroid 3 اجرا کن، بعد توی مرورگر برو:
    http://127.0.0.1:8000
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from panel import main

if __name__ == "__main__":
    main(autostart=True)
