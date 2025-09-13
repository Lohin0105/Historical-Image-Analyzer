@echo off
echo Starting Streamlit Admin Dashboard...

REM Add Python Scripts to PATH for this session
set PATH=%PATH%;C:\Users\lohin\AppData\Roaming\Python\Python313\Scripts

REM Run Streamlit admin dashboard
streamlit run admin.py

pause
