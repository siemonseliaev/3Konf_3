@echo off
chcp 65001 >nul
python src\assembler.py src\J_tasts.json out.bin --test
pause