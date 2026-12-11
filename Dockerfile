FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY app.py survey.py voice.py ./
COPY prompts ./prompts
COPY static ./static
ENV HOST=0.0.0.0 PORT=8080 DATABASE_PATH=/data/survey.sqlite3 GEMINI_AUDIO_CACHE=/data/speech PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "app.py", "serve"]
