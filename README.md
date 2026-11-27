cd C:\sample-room-system
server\venv\Scripts\Activate.ps1
python -m uvicorn server.app.main:app --reload --port 8000

cd C:\sample-room-system\server
venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --port 8000
