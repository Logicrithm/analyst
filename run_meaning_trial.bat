@echo off
cd /d "%~dp0"
echo Asking the local model what each column means (about a minute per file)...
python tools\meaning_trial.py titanic telco_churn himalaya coffee_survey penguins
start "" output\meaning_trial.html
pause
