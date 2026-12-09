#!/bin/sh
cd ~/team-nutrition-analyst
. .venv/bin/activate
exec streamlit run app.py --server.headless true --server.port 8501 --browser.gatherUsageStats false
