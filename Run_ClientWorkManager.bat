@echo off
title Client Work Manager - Skills with Hamid
cd /d "%~dp0"
python app.py
if errorlevel 1 (
    echo.
    echo App start nahi hui. Check karo ke Python 3.11 ya us se naya install hai.
    echo Python yahan se milega: https://www.python.org/downloads/
    echo Install karte waqt "Add Python to PATH" wala tick lazmi lagana.
    pause
)
