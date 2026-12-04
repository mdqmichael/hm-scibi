@echo off
chcp 65001 >nul
echo ============================================================
echo   PPG-BI CAPES — Atualizando Base CAPES + OpenAlex (2025-26)
echo ============================================================
echo.
python "%~dp0etl\build_dataset.py"
python "%~dp0etl\generate_pdf_report.py"
echo.
echo Atualizacao concluida! Relatorios salvos em exports\
pause
