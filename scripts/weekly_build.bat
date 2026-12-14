@echo off
cd /d "%~dp0.."
echo ========================================
echo PC HOT Weekly Build
echo Start: %date% %time%
echo ========================================

set PYTHONPATH=%cd%\scripts;%PYTHONPATH%

echo [0] Pull latest data from GitHub ...
git fetch origin main 2>nul
git stash push -q -m "weekly-build-autostash" -- data/news_history.jsonl 2>nul
git pull --rebase origin main 2>nul
if errorlevel 1 (
    echo WARNING: git pull failed, abort rebase and continue with local data
    git rebase --abort 2>nul
)
git stash pop -q 2>nul

echo.
echo [1] Running generate_news.py --weekly (page + briefing + email) ...
python scripts\generate_news.py --weekly
if errorlevel 1 (
    echo ERROR: generate_news.py failed
    goto END
)

echo.
echo [2] Git commit and push ...
git add index.html 2>nul
git add data\news_history.jsonl 2>nul
git diff --staged --quiet
if errorlevel 1 (
    git commit -m "weekly build"
    git push origin main
    if errorlevel 1 (
        echo Push rejected, rebase and retry ...
        git pull --rebase origin main
        git push origin main
        if errorlevel 1 (
            echo WARNING: git push failed
        ) else (
            echo Push OK
        )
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
