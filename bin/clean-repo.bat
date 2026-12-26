@echo off
setlocal
set "REPO_ROOT=%~dp0.."
set "PYTHONPATH=%REPO_ROOT%\src;%PYTHONPATH%"
where python >nul 2>nul && python -m dev_tools.commands.clean_repo %* || py -m dev_tools.commands.clean_repo %*
