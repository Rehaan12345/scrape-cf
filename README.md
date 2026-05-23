# Council File PDF Scraper

Standalone FastAPI app that takes a Los Angeles council file number, scrapes the record page, downloads every PDF linked on that page, and returns them as a zip file.

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```

## Endpoints

- `GET /health`
- `GET /council-files/{council_file}/pdf-links`
- `GET /council-files/{council_file}/pdfs`

Example:

```bash
curl -L -o 17-0090-S1-pdfs.zip \
  http://127.0.0.1:8000/council-files/17-0090-S1/pdfs
```

## Vercel

This repo is set up for Vercel's current FastAPI support. The exported `app = FastAPI(...)` instance in [app.py](/Users/rehaananjaria/Development/visic/scrape-cf/app.py:22) is the deployment entrypoint, and [vercel.json](/Users/rehaananjaria/Development/visic/scrape-cf/vercel.json:1) provides the Vercel project config schema.

Deploy options:

```bash
vercel
```

or connect the GitHub repo in the Vercel dashboard.

Note: the batch downloader in `scripts/download_council_file_pdfs.py` is a local utility. It assumes:

- the API is running on `http://127.0.0.1:8000`
- it can write to `/Users/rehaananjaria/Visic/CouncilFiles`

Those assumptions do not apply inside Vercel serverless execution.
