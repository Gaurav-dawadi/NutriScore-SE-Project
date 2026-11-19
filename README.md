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
| Diner | `diner@nutriscore.local` | `diner123` |
| Restaurant partner | `partner@nutriscore.local` | `partner123` |
| Administrator | `admin@nutriscore.local` | `admin123` |

These credentials are for local demonstration only. Change or remove them before deploying the app anywhere shared.

## Scoring approach

`app/scoring.py` trains a small scikit-learn `DecisionTreeRegressor` from `data/scoring_training_examples.csv`. It predicts a score from 1 to 10 using calories, protein, carbohydrates, fat, sugar, and sodium, then applies transparent adjustments for selected diner goals.

The included training rows and ingredient/menu entries are illustrative starter data. They are not reviewed nutrition labels or clinical guidance, and they do not validate the model. Replace the example labels with a sufficiently large, reviewed dataset and review the scoring policy before relying on its scores. Ingredient nutrition is stored per 100 g; restaurant menu nutrition is stored per serving.

## Main features

- Anonymous landing page with a food carousel, approved restaurant meals, sample homemade meal ideas, and a demo-only newsletter form.
- Public search for approved restaurant menu items and nutrition estimates.
- Restaurant meal details include ingredients, nutrition score, serving information, restaurant profile, and map.
- Public homemade recipes are shared only when a diner opts in. Detail pages show ingredients, nutrition estimates, and the creator's About me, without a map.
- Restaurant partners see their own submitted items and use the partner portal to submit menu items for administrator review.
- Role-based access for diners, partners, and admins.
- Diner-only meal builder, local photo scanner, daily plan, history, and profile.
- Personal goals: lower sodium, higher protein, vegetarian, lower sugar, and lower fat.
- Save recipes and add restaurant or home-cooked meals to a date-specific plan.
- Mark planned meals as eaten or not eaten. Only eaten servings count toward daily nutrition totals.
- View past days grouped in history through yesterday; daily and weekly summaries count eaten meals separately from skipped and undecided plans.
- After partner sign-up, partners complete a required restaurant description and address in a separate profile tab.
- Administrator tools for meal submission review, ingredient entry and CSV import, user status management, issue reports, and audit history.

## Ingredient CSV format

The administrator import accepts a CSV with these required columns:

```text
name,calories,protein_g,carbohydrates_g,fat_g,sugar_g,sodium_mg
```

Optional columns are `category`, `vegetarian` (`true` or `false`), and `source`. Nutrients are expressed per 100 g. Include a meaningful source for every imported row.

## API overview

| Purpose | Endpoint |
|---|---|
| Register, sign in/out, current account | `/api/auth/register`, `/api/auth/login`, `/api/auth/logout`, `/api/me` |
| View/update profile goals | `/api/profile` |
| Search ingredients or calculate a meal | `/api/ingredients`, `/api/calculate` |
| Analyze a meal photo (diner account required) | `/api/scan-meal` |
| Search approved restaurant items | `/api/menu-items` |
| View a meal and its restaurant profile | `/api/menu-items/{id}` |
| Read/update the signed-in partner profile | `/api/partner/profile` |
| Save recipes | `/api/recipes` |
| List public homemade recipes and read recipe details | `/api/recipes/public`, `/api/recipes/{id}` |
| Add meals to a dated plan and list meals by date | `/api/logged-meals` |
| Mark a planned meal eaten, skipped, or undecided | `/api/logged-meals/{id}/status` |
| Stop a meal from repeating on future dates | `/api/recurring-meals/{id}/stop` |
| Get today's eaten nutrition and weekly status counts | `/api/summary` |
| Compare 2–3 logged meals | `/api/compare` |
| Report a menu data issue | `/api/reports` |
| Submit menu items as a restaurant partner | `/api/partner/menu-items` |
| Review menu items, import ingredients, and manage users | `/api/admin/...` |
| Inspect scoring method and service status | `/api/model-info`, `/api/health` |

## Project layout

```text
app/
  main.py          FastAPI routes and request validation
  db.py            SQLite schema, starter data, and database helpers
  nutrition.py     Nutrition totals and per-serving calculations
  scoring.py       Decision-tree training and score/grade mapping
  meal_vision.py   Local Ollama vision-model integration
  security.py      Password hashing and session token helpers
  static/
    components/    HTML fragments for page sections
    js/            Browser modules grouped by feature
    style.css      Shared page and component styles
data/
  demo_ingredients.csv
  scoring_training_examples.csv
requirements.txt
```

The browser entry point is `app/static/js/app.js`. It loads the HTML fragments and initializes the feature modules. Shared state, API requests, and rendering helpers live in `app/static/js/core.js`.

## Notes

- SQLite keeps local setup simple. A production deployment should use a managed database and HTTPS.
- Email verification, password reset email, and live food database/restaurant integrations are not configured; they need service credentials and approved data sources.
- Nutrition values and scores are estimates. They are not medical advice and can vary with brands, preparation, portion sizes, and data sources.
