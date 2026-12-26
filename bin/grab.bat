@echo off
setlocal
where python >nul 2>nul && python "%~dp0grab_files.py" %* || py "%~dp0grab_files.py" %*