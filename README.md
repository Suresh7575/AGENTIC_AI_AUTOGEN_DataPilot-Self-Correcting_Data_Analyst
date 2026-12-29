# AskMySales – AI-Powered Self-Correcting Data Analyst

**[Watch the 6-minute demo video](demo/AskMySales_demo.mp4)** (real app, AI-generated narration)

**Ask your sales anything.**

AskMySales is the product name of the DataPilot project. To change it, edit `APP_NAME` in `config/settings.py`.

Ask questions about a sales CSV or Excel file in English, Tamil or Thanglish, by typing or speaking. A team of AI agents writes Python code, runs it on your file, corrects its own mistakes and shows you the answer with charts for approval.

Social Eagle AI Academy, Track 3 (Agentic AI | AutoGen), Use Case 03.

![AskMySales home page](screenshots/01_home.png)

## The business problem

A shop owner has a year of sales data but knows neither Python nor SQL. A normal chatbot may guess the numbers. AskMySales does not let the model state a figure from memory: every answer is text printed by a script that really ran on the uploaded file, and you can download that script and run it again.

It is meant for business owners, sales managers and operations heads.

## Key features

- One page with four colour-coded steps (add file, see numbers, ask, approve) that show where you are, on desktop and phone, in light or dark theme
- English, தமிழ் and Thanglish for the page, the questions and the answers
- Voice input and spoken answers through the browser, with no extra key or cost
- A dashboard with totals, missing values, duplicates, key insights and interactive charts
- A progress track that shows the real stages of each run, including corrections
- Upload a CSV or Excel file with your own column names, date style, currency and number formats
- Excel files with several sheets: choose one, or combine all sheets that have the same columns
- Five agents that work together through Microsoft AutoGen
- Automatic correction of code errors and of reviewer feedback
- Code runs in a separate, restricted process, never inside the app
- Labelled charts, plus downloads of a one-page PDF report, the script, charts and cleaned data
- You approve or reject every answer; a reviewer's approval is never treated as yours
- Follow-up questions that remember earlier ones

## Architecture

```mermaid
flowchart TD
    U[You: CSV or Excel file and question] --> L[Data loader and validator]
    L --> P[Planner]
    subgraph Team[AutoGen team, at most 12 messages]
        C[Coder] --> E[Executor and sandbox]
        E --> R[Reviewer]
        R -- FEEDBACK or error --> C
    end
    P --> C
    R -- APPROVED --> A[Answer, charts, analysis.py, PDF]
    A --> H{Your decision}
    H -- approve --> F[Follow-up question]
    H -- reject with a comment --> P
    F --> P
```

### The agents

| Agent | AutoGen class | What it does |
|---|---|---|
| Planner | `AssistantAgent` | Reads the question and column details, and writes a short plan |
| Coder | `AssistantAgent` | Writes `analysis.py`, and rewrites it after an error or feedback |
| Executor | `CodeExecutorAgent` | Runs the script in the sandbox and reports the output, error and chart details |
| Reviewer | subclass of `AssistantAgent` | Replies `APPROVED` or `FEEDBACK:` |
| User Proxy | `UserProxyAgent` | Carries your click on Approve or Reject into the conversation |

### The team

The Planner speaks first. Its plan and your question open a `RoundRobinGroupChat` of Coder, Executor and Reviewer. The team stops on `TextMentionTermination("APPROVED")`, which listens to the Reviewer only, or on `MaxMessageTermination(12)`. The question and the plan count towards the 12.

Set `TEAM_MODE=selector` in `.env` to use `SelectorGroupChat` instead. After each run the model then picks the next speaker: the Coder for an error, or the Reviewer for a result. An error can skip the Reviewer, which leaves room for more corrections within the 12 messages. New code always goes to the Executor and feedback always goes to the Coder, so those turns need no model call.

### How the self-correction loop works

1. The Executor runs the script. If it fails, the real Python error, the failing line and (for common mistakes) a hint go back to the Coder.
2. If it succeeds, the Reviewer checks it against reference totals that AskMySales calculates separately. The Coder never sees these totals.
3. Checks that do not depend on a model run first: a printed answer with figures, no `nan`, a currency on amounts, and a title, axis labels, currency and legend on each chart. **If any check fails, the result goes straight back to the Coder and nobody can approve it.**
4. Other checks compare the answer with the file. They catch revenue that ignores the discount, totals that lost rows with a missing date or name, an increase or one month's revenue presented as a drop, and the wrong "biggest drop" or region.
5. The Reviewer is told which printed figures AskMySales has already confirmed. If its feedback does not quote a real line of the script, it is asked once to be specific or to approve.
6. The Coder rewrites the script and the loop repeats until approval or 12 messages. If the limit comes first, the last working result is shown with a clear warning.

### How the languages work

The agents, their prompts and the checks always work in English. A separate layer (`core/language.py`) sits around them:

1. A Tamil or Thanglish question is first put into English. The page shows what was understood.
2. The agents produce and check the answer as usual.
3. The checked answer is reworded in the chosen language. **Each figure is replaced by a marker before the model sees the text and put back afterwards**, so rewording cannot change a number. If a marker, a category name or a section is lost, or a new figure appears, the reworded text is discarded and the English answer is shown with a note.

The checked English answer always stays available under the Tamil or Thanglish one.

## Technology

Python, Microsoft AutoGen 0.7.5 (AgentChat), OpenAI API, Streamlit (with its built-in ECharts and custom components), Pandas, Matplotlib, openpyxl, ReportLab, python-dotenv, psutil and pytest. Exact versions are in `requirements.txt`.

## Folder structure

```text
app.py                     Streamlit page
config/settings.py         Reads and checks .env
agents/                    planner, coder, executor, reviewer, user_proxy, team, model_client
core/
  data_loader.py           Reads CSV and Excel; maps columns; cleans dates and numbers
  data_validator.py        Data quality messages
  reference.py             Independent totals for the Reviewer
  quality_gate.py          Checks on answers and charts
  language.py              English, Tamil and Thanglish around the analysis
  insights.py              Dashboard figures
  workflow.py              One analysis run
  session_manager.py       Questions, answers and decisions
sandbox/
  policy.py                Refuses unsafe code before it runs
  runner.py                Guards the script while it runs
  executor.py              Starts, limits and cleans up the process
ui/
  text.py                  Every sentence of the page in three languages
  components.py            Dashboard, answer and agent steps
  html.py, style.css       Header, welcome panel, chat bubbles, progress track
  progress.py              Turns agent messages into the six stages
  voice.py, *.js           Microphone and speaker
static/                    Logo, artwork and the Anek Tamil font (SIL Open Font License)
.streamlit/config.toml     Colours, fonts and server settings
utils/                     chart style and money helpers, PDF report, saving files, logging
data/                      Two sample datasets and the scripts that made them
outputs/                   Results, one folder per session and question (not in Git)
docs/live_runs/            Conversations and charts from real model runs
screenshots/               Screenshots of the running app
tests/                     Automated tests, and live_check.py for real model runs
```

## Installation (Windows CMD)

You need Windows 11, Python 3.12 and an OpenAI API key with credit.

```bat
cd /d "F:\Personal\GenAI Program\CSK AI\AGENTIC_AI_AUTOGEN_DataPilot-Self-Correcting_Data_Analyst"
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
notepad .env
```

In Notepad, replace `your_openai_api_key` with your key and save. A key in `.env` is used even if Windows already has a different `OPENAI_API_KEY`.

### Run the app

```bat
.venv\Scripts\activate
streamlit run app.py
```

The page opens at http://localhost:8501.

## Using AskMySales

1. Choose English, தமிழ் or Thanglish at the top right.
2. Upload a CSV or Excel file (and pick the sheet if it has several), or choose **Use the sample data**.
3. Check the dashboard, the detected columns and the data quality messages.
4. Pick a suggested question, type your own, or press the microphone and speak.
5. Read the answer or press **Listen**, then approve it or reject it with a comment.
6. Ask a follow-up, or choose **Clear chat** to start again with the same file.

The light or dark theme follows your system. Change it in the menu at the top right, under Settings.

The best results come from files with a date, region, category, product, units, unit price and discount. Other names such as `Qty` or `Branch` are recognised. If something is missing, AskMySales says which questions it affects. Discounts may be fractions or percentages.

Revenue is `units * unit_price * (1 - discount)`, unless the file already has a revenue column.

## Voice assistant

Voice uses features built into the browser. There is nothing to install in Python, no key and no charge.

| | English | Tamil | Thanglish |
|---|---|---|---|
| Speaking a question | Chrome, Edge (`en-IN`) | Chrome, Edge (`ta-IN`) | Uses Tamil recognition, so the text usually appears in Tamil script |
| Hearing an answer | Any browser with an English voice | Needs a Tamil voice | Read by an Indian English voice |

- **Microphone:** press it, allow access and speak. The text appears in the chat box, where you can correct it before you send it.
- **Listen** reads one answer. Press it again to stop.
- **No Tamil voice?** Microsoft Edge includes online Tamil voices. Or add one in Windows Settings > Time & language > Speech. AskMySales tells you when a voice is missing instead of using a wrong one.
- **Firefox** cannot turn speech into text. AskMySales says so, and typing works as usual.
- **Privacy:** Chrome and Edge send microphone audio to Google or Microsoft for recognition. AskMySales does not receive or store audio.
- Browsers allow the microphone only on `localhost` or `https`.

## Sample datasets

| File | Contents |
|---|---|
| `data/sample_sales.csv` | 12,480 made-up orders of a shop, in rupees. Loaded by **Use the sample data** |
| `data/cafe_orders.csv` | 900 made-up café orders, in dollars, with other column names and a few bad values |

Questions to try:

| English | தமிழ் | Thanglish |
|---|---|---|
| Show the top-performing categories. | சிறப்பாக விற்கும் வகைகளைக் காட்டுங்கள். | Top-la irukkura categories kaattunga. |
| Identify missing values. | விடுபட்ட மதிப்புகளைக் கண்டறியுங்கள். | Missing values-a kandupidinga. |
| What are the total sales? | மொத்த விற்பனை எவ்வளவு? | Total sales evlo? |

## Sample question and output

The project brief shows this layout for "Which category had the biggest revenue drop in September vs August, and which region caused most of it?":

```text
ANSWER:
Electronics had the biggest drop: revenue fell from Rs ... in August to Rs ... in September (down ...%).
WHERE IT CAME FROM:
South region caused Rs ... of the Rs ... drop (...%).
```

The figures always come from your file. For `data/sample_sales.csv` the correct ones, calculated separately with Pandas, are: Electronics fell from Rs 35.2 L to Rs 24.9 L (down 29.2%), and South caused Rs 5.2 L of the Rs 10.3 L drop (51%). They differ from the brief's example because the brief does not include its data file, so the sample here was generated.

### Results from real runs

These runs used `gpt-4o-mini` through the OpenAI API. The correct values were calculated separately with Pandas.

| Question (file) | Answer | Correct |
|---|---|---|
| The headline question above (`sample_sales.csv`), in both team modes | Electronics fell from Rs 35.2 L to Rs 24.9 L (down 29.2%). South caused Rs 5.2 L of the Rs 10.3 L drop (51%) | Yes |
| Follow-up: Did discounts on Earbuds X2 change between August and September? | From 5.6% to 4.8% | Yes |
| Which product line fell most in July vs June? (`cafe_orders.csv`), in both team modes | Cold drinks, down $318 | Yes |
| Follow-up: Which branch caused it? | Harbour, $316 | Yes |
| Which product line fell most, and which branch caused most of it? (Excel file, one sheet per month, in the browser) | The first script blamed Old Town. A check refused it, and the corrected script gave Harbour, $316 of $318 | Yes, after a correction |

In `openai_4_code_errors_fixed.md` two Python errors (`AttributeError`, then `KeyError`) were corrected without help. That run is from an earlier version, which then approved a wrong share for the South region. This led to the check that now refuses such an answer.

Conversations from these runs are in `docs/live_runs`.

![Answer with approval](screenshots/07_answer.png)

An Excel file with one sheet per month:

![Excel sheets](screenshots/06_excel_sheets.png)

The dashboard, and the home page on a phone:

![Dashboard](screenshots/02_dashboard.png)

![Phone](screenshots/05_phone.png)

Running eight saved scripts again outside AskMySales gave the same text and identical chart files.

## Tests

```bat
.venv\Scripts\activate
python -m pytest
```

The tests start real sandbox processes and use a small dataset whose totals can be checked by hand. They need no API key: only the model's text is scripted. The AutoGen team, the errors, the corrections and the charts are real.

To test with a real model and save the conversation in `outputs`:

```bat
python tests\live_check.py data\cafe_orders.csv "Which product line fell most in July vs June?" "Which branch caused it?"
```

## Security

Generated code is treated as untrusted. There are three layers:

1. **Before running**, the code is parsed. Only pandas, numpy, matplotlib and simple standard modules may be imported. `open`, `eval`, `os`, `sys`, `query()` and similar are refused, and the Coder is told what to use instead.
2. **While running**, the script is in a separate Python process with an empty environment, so it has no API key. A Python audit hook blocks files outside the run folder (including `.env`), the network, other programs and native libraries.
3. **Around it**, the app stops a script that exceeds 60 seconds, 1.5 GB of memory or 200 KB of output. Only valid PNG files with simple names are accepted, and the run folder is deleted afterwards.

API keys are read from `.env`, which Git ignores. They are never shown on the page, and logs remove them.

**What is sent to the model:** column names, value ranges, up to 12 sample values per text column, calculated totals, your questions and the script's output. The complete file is not sent. Do not upload data whose product or region names are confidential.

## Known limitations

- The sandbox is a restricted local process, not a virtual machine or container. It stops mistakes and ordinary escape attempts, but the guard runs inside the same Python process as the script, so it relies on layer 1 to keep hostile code from tampering with it. It cannot promise to stop a determined attacker. Use Docker or a separate machine if untrusted people can use the app.
- The model can still misunderstand a question. The Reviewer and your approval reduce this risk but do not remove it, so read the answer before you act on it.
- Broad requests such as "Generate a visual report" work less reliably than specific questions. They may need several corrections, reach the 12-message limit or give a clumsy summary.
- Statistical questions, such as rolling averages, correlation or volatility, often reach the 12-message limit with `gpt-4o-mini`. The page then marks the result as not fully checked. A stronger `OPENAI_MODEL` may do better.
- A follow-up such as "over the same months" may be answered for the whole file. Name the months to be sure.
- The checks on drops cover revenue by category, product and region. Other calculations, such as average order value, are judged by the Reviewer model only.
- Tamil and Thanglish quality depends on the model. Figures and names are protected, but wording can still be clumsy or slightly off. Compare with the English answer when it matters. The page shows what was understood, so check it.
- Data quality messages, agent details, chart labels made by the Coder and some error messages are in English only.
- Voice depends on the browser, as described above.
- The 12-message limit allows about three attempts in the default team mode.
- CSV and Excel (`.xlsx`, `.xlsm`) files up to 50 MB. Save older `.xls` files as `.xlsx` first. In Excel, the column names must be in the first filled row.
- The PDF report is in English, and cannot show Tamil names that appear in the data.
- Dates such as 03/04/2026 are read as day/month when the file does not show which is meant. The page tells you when this happens.
- Conversations last until the page is refreshed. Files in `outputs`, including a `conversation.md` for each question, stay until you delete them.

## Future enhancements

- A Docker sandbox option
- Several files at once
- Saved sessions
- Letting users correct the detected column names
