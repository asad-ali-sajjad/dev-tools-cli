@echo off
setlocal
where python >nul 2>nul && python "%~dp0split_html.py" %* || py "%~dp0split_html.py" %*