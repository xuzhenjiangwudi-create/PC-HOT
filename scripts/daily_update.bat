@echo off
cd /d "%~dp0.."
echo ========================================
echo PC HOT Weekly Update
echo Start: %date% %time%
echo ========================================

set PYTHONPATH=%cd%\scripts;%PYTHONPATH%

echo [1] Running generate_news.py (includes email) ...
python scripts\generate_news.py
if errorlevel 1 (
    echo ERROR: generate_news.py failed
    goto END
)

echo.
echo [2] Git commit and push ...
git add index.html 2>nul
git add data\news_history.jsonl 2>nul
git add scripts\*.py 2>nul
git diff --staged --quiet
if errorlevel 1 (
    git commit -m "weekly update"
    git push --force origin main
    if errorlevel 1 (
        echo WARNING: git push failed
    ) else (
        echo Push OK
    )
) else (
    echo No changes to commit
)

:END
echo ========================================
echo End: %date% %time%
echo ========================================
