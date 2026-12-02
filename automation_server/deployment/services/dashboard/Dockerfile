FROM python:3.13-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN python -m playwright install --with-deps chromium
RUN python -m nltk.downloader punkt stopwords rslp
RUN python -m spacy download pt_core_news_sm
COPY . .
CMD ["uvicorn", "src.dashboard.main:app", "--host", "0.0.0.0", "--port", "8010"]
