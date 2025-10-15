
@echo off
python -m pip install -r requirements.txt
if not exist ".env" copy .env.example .env
setlocal enabledelayedexpansion
for /f "tokens=1,2 delims==" %%a in (.env) do (
  if NOT "%%a"=="" (
    set %%a=%%b
  )
)
python app.py
