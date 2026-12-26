@echo off
setlocal
where python >nul 2>nul && python "%~dp0bundle_html.py" %* || py "%~dp0bundle_html.py" %*