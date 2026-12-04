@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在抓最新資料（arena-planner、nikke-deck、nikke.top）、合併角色庫、補齊頭像並重新產生 HTML...
python -X utf8 build\build.py --update
if errorlevel 1 (
  echo.
  echo 更新失敗。請確認已安裝 Python 且網路正常。
) else (
  python -X utf8 build\fetch_avatars.py
  echo.
  echo 完成，重新打開 NIKKE-PVP-解隊助手.html 即可。
)
pause
