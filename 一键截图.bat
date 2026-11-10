@echo off
chcp 936 >nul
cd /d "%~dp0"

set "PY=%~dp0..\MaaFGO\python\python.exe"
if not exist "%PY%" set "PY=python"

:menu
cls
echo ============================================
echo         FGO 界面截图采集
echo ============================================
echo   1. 登录页面（标题 / 公告 / 登录奖励）
echo   2. 日常页面（友情池 / 每日一抽 / 种树）
echo   3. 核心页面（主界面 / 迦勒底之门 / 战斗等）
echo   4. 扩展页面（召唤 / 礼物盒 / 助战等）
echo   5. 全部 18 张
echo   6. 只看截图清单
echo   0. 退出
echo ============================================
set /p choice=请选择 [0-6]:

if "%choice%"=="0" goto end
if "%choice%"=="6" goto list
if "%choice%"=="1" set "flags=--group login"
if "%choice%"=="2" set "flags=--group daily"
if "%choice%"=="3" set "flags=--group core"
if "%choice%"=="4" set "flags=--group extra"
if "%choice%"=="5" set "flags=--all"
if not defined flags goto menu

chcp 65001 >nul
"%PY%" tools\capture_screens.py %flags%
chcp 936 >nul
set "flags="
echo.
pause
goto menu

:list
chcp 65001 >nul
"%PY%" tools\capture_screens.py --list
chcp 936 >nul
echo.
pause
goto menu

:end
exit /b 0
