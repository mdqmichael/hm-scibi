@echo off
chcp 65001 >nul
echo ============================================================
echo   PPG-BI CAPES — Iniciando Painel Executivo Local
echo   BIONORTE (Prof. Horllys) & PPGAD (Profa. Solange) - UFT
echo ============================================================
echo.
echo Abrindo http://127.0.0.1:8899 no navegador...
start "" http://127.0.0.1:8899
echo Pressione CTRL+C nesta janela para encerrar o servidor local.
python -m http.server 8899 --bind 127.0.0.1 --directory "%~dp0docs"
pause
