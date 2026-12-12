# Folio — Book Discovery

A React + FastAPI book discovery and reader community application. It combines public catalog metadata with user-created reviews and discussions; it does not claim that catalog popularity equals a bestseller list.

## What works

- Search Google Books, with Open Library catalog fallback in the API.
- Display book metadata, covers, and external ratings when the source provides them.
- Save books in the browser.
- Create ratings/reviews, react, and aggregate optional age-band counts.
- Ask for a spoiler-free reading guide. The API uses a LangGraph flow and LangChain chat model when configured; without a model key it clearly returns a non-LLM fallback.
- Trainable PyTorch ranking experiment: train on first-party ratings plus catalog features using `api/ranker.py` after collecting at least 10 labeled reader ratings.
- Official bestseller lists are available only when an authorized NYT Books API key is configured. The app does not fabricate bestseller ranks.

## Data sources and limits

- Google Books API: catalog information, covers, and ratings when supplied by Google.
- Open Library Search API: fallback bibliographic metadata and cover IDs.
- New York Times Books API: optional current bestseller list. Requires an API key and follows NYT terms.
- Reviews, reactions, and demographics: first-party submissions to this application only. Age range is optional; there is no external demographic dataset, and the annual snapshot is empty until data has actually accumulated.
- Demographic age bands are optional and adult-only; no precise birth dates are collected.
- No Facebook, Instagram, Goodreads, or Google Reviews scraping is performed. Those sources do not provide unrestricted bulk access to their user-generated content.

The static GitHub Pages build searches Google Books and falls back to Open Library, and stores saves/reviews in that browser's local storage. Shared multi-user reviews/reactions require the FastAPI service and persistent storage. The current backend uses SQLite and is suitable for local/single-instance use; migrate to PostgreSQL before running multiple API instances.

### Optional PyTorch model

Install the extra ML requirements, export consented app ratings to the columns shown in `api/interactions.example.csv`, and train:

```powershell
cd api
pip install -r requirements-ml.txt
python export_training_data.py --out my_first_party_ratings.csv
python train_ranker.py my_first_party_ratings.csv --out book-ranker.pt
```

The trained ranker is a prototype, not a pre-trained model or public dataset. Evaluate on held-out user ratings before using it for recommendations.

## Run locally

Terminal 1 — API:

```powershell
cd api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app:app --reload
```

Terminal 2 — React:

```powershell
npm install
Copy-Item .env.example .env
npm run dev
```

Open the Vite URL (usually `http://localhost:5173`). The Vite app reads `VITE_API_URL` from `.env` to connect to FastAPI. Configure `OPENAI_API_KEY` in `api/.env` only if you want LLM-generated guides. Never commit API keys.

## Tests

```powershell
cd api
pip install pytest
pytest -q
```

## Deployment

The repository includes GitHub Pages workflow for the static UI and `render.yaml` for the API blueprint. Configure `VITE_API_URL` to the deployed API URL during the frontend build, set `CORS_ORIGINS` to the Pages origin, use PostgreSQL for durable multi-user data, and provide API keys via the hosting provider's secret manager.
