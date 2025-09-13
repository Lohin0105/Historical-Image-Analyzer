@echo off
echo Setting up Historical Image Analyzer...

REM Create .env file
echo # Google Gemini API key > .env
echo GEMINI_API_KEY=AIzaSyBZv_QK2e-lP5hac8akgu2DJYX4g_24Yv0 >> .env
echo GEMINI_MODEL=gemini-1.5-flash >> .env
echo MAX_UPLOAD_MB=16 >> .env

REM Install dependencies
echo Installing Python packages...
pip install flask python-dotenv google-generativeai ipython Pillow geopy opencv-python numpy wikipedia

REM Check if installation was successful
if %errorlevel% neq 0 (
    echo Error installing packages. Trying with python -m pip...
    python -m pip install flask python-dotenv google-generativeai ipython Pillow geopy opencv-python numpy wikipedia
)

REM Add Python Scripts to PATH for this session
set PATH=%PATH%;C:\Users\lohin\AppData\Roaming\Python\Python313\Scripts

REM Run the Flask application
echo Starting Flask application...
python app.py

pause
