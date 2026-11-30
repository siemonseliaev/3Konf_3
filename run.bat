@echo off
chcp 65001 >nul
python src\assembler.py src\spec_tests.json out.bin --test
pause