# NutriScore: Meal Nutrition Estimator

NutriScore is a FastAPI and SQLite application for meal nutrition estimates, food scores, and daily meal tracking. It includes diner, restaurant partner, and administrator views.

## Setup and run

### 1. Install Python

Use Python 3.10 or newer. Open Terminal (macOS/Linux) or PowerShell (Windows), then change to the folder containing this README.

### 2. Create a virtual environment and install app dependencies

**macOS/Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Install Ollama for meal photo scanning

The diner **Scan a meal** feature uses the local Ollama API and the Qwen2.5-VL 3B vision model. It does not need an OpenAI key or API credits.

- **macOS:** install Ollama from [ollama.com/download/mac](https://ollama.com/download/mac), or run the official installer:

  ```bash
  curl -fsSL https://ollama.com/install.sh | sh
  ```

- **Linux:** run the official installer command above.
- **Windows:** download and run the installer from [ollama.com/download/windows](https://ollama.com/download/windows).

The Qwen2.5-VL 3B model needs about 3.2 GB of disk space. After installing Ollama, confirm the command is available:

```bash
ollama --version
```

Download and start the model:

```bash
ollama run qwen2.5vl:3b
```

To close after completion
```bash
/bye
```

The first run downloads the model. When the `>>>` prompt appears, Ollama is ready. Type `/bye` to leave the prompt; the Ollama service should remain available in the background. Confirm the model is installed with:

```bash
ollama list
```

> `pip install ollama` installs a Python client library only. It does not install the Ollama application, local server, or `ollama` command.

### 4. Configure Ollama (optional)

By default, NutriScore connects to Ollama at `http://localhost:11434` and uses `qwen2.5vl:3b`. No `.env` file is needed for these defaults.

To change the model or connect to Ollama running on another machine, create a `.env` file in the project root (beside this README):

```dotenv
NUTRISCORE_VISION_MODEL=qwen2.5vl:3b
OLLAMA_BASE_URL=http://localhost:11434
```

Set `OLLAMA_BASE_URL` to the Ollama server address if it is on another machine. Keep `.env` private; it is excluded from version control and the project ZIP. Restart Uvicorn after changing `.env`.

### 5. Start NutriScore

With the virtual environment active and Ollama running, start the web app from the project root:

```bash
uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Interactive API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

The SQLite database is created as `nutriscore.db` in the project root when the app starts. To use another location, set `NUTRISCORE_DB` in the server environment.

### 6. Try the meal scanner

1. Sign in with the diner demo account below, or create a diner account.
2. Open **Scan a meal**.
3. Take a photo or choose a JPG, PNG, or WebP image up to 2 MB.
4. Review the suggested foods and portion weights. Choose the matching ingredient from the catalog, adjust the weights, and add or remove items as needed.
5. Select **Calculate nutrients and score**. You can then add the reviewed meal to your daily plan.

The image model makes suggestions; it cannot reliably determine hidden ingredients or exact portions from a photo. Nutrition is calculated from the selected ingredient records and weights you confirm. NutriScore does not save the scan photo. When Ollama is running on another computer, the photo is sent to that configured Ollama service.

## Demo accounts

| Role | Email | Password |
|---|---|---|
| Diner | `sample.diner01@nutriscore.local` | `diner123` |
| Restaurant partner | `seed.starbucks@nutriscore.local` | `partner123` |
| Administrator | `admin@nutriscore.local` | `admin123` |

These credentials are for local demonstration only. Change or remove them before deploying the app anywhere shared.
