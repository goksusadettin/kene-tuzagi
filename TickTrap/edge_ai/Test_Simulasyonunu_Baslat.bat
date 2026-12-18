@echo off
chcp 65001 >nul
cd /d "%~dp0\..\.."
echo ==========================================================
echo  TickTrap Edge AI - Yerel Test ve Kapi Tepki Simulatoru
echo  Tarayicida aciliyor: http://127.0.0.1:8090
echo ==========================================================
start "" "http://127.0.0.1:8090"
python -u TickTrap\edge_ai\local_test_server.py
pause
