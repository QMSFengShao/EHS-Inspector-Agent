FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements-demo.txt ./
RUN pip install --no-cache-dir -r requirements-demo.txt && useradd --system --uid 10001 --create-home ehs
COPY --chown=ehs:ehs demo_server ./demo_server
COPY --chown=ehs:ehs ehs_harness ./ehs_harness
COPY --chown=ehs:ehs run_demo.py ./run_demo.py
COPY --chown=ehs:ehs docs/equipment_watchlist_v051.json ./docs/equipment_watchlist_v051.json
USER ehs
RUN python -c "from demo_server.equipment_screen import screen_equipment; assert screen_equipment({'equipment_name':'test motor'})['catalog_entries_count'] > 0; from demo_server.app import app"
EXPOSE 8765
CMD ["python", "run_demo.py", "--host", "0.0.0.0", "--port", "8765"]
