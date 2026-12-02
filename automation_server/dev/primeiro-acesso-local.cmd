@echo off
setlocal
powershell.exe -NoProfile -Command "$ticket = docker exec prompta-product-live-api-1 python -m prompta first-access --email rui.lima@fsbholding.com.br; if ($LASTEXITCODE -ne 0 -or $ticket -notmatch '^[A-Za-z0-9_-]{40,128}$') { exit 1 }; Start-Process ('http://localhost:18092/primeiro-acesso#' + $ticket)"
if errorlevel 1 pause
