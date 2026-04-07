# Battery Agent

This project analyzes battery storage performance by comparing:

- `historical` operation
- `perfect` foresight operation

The system is designed as a tool-using agent workflow rather than a single prompt over raw CSV rows. The analysis is performed by Python functions, and the final report is built from those computed outputs.

## Project Structure

```text
battery-agent/
|-- agent.py
|-- analysis.py
|-- report.py
|-- app.py
|-- data.csv
`-- README.md
```

## What Each File Does

### `analysis.py`

This file contains the data loading and analysis layer.

Main responsibilities:

- load the CSV into a pandas DataFrame
- validate the input schema
- normalize `REVENUE` or `REVENUE_ENERGY` into one internal revenue column
- parse timestamps and numeric columns
- compute dataset metadata
- expose reusable analysis tools

It defines:

- `DatasetContext`
  - Stores the cleaned DataFrame and metadata.
- `load_dataset(...)`
  - Loads and normalizes the CSV.
- `AnalysisTools`
  - Holds all tool functions used by the agent and offline report flow.

The tools in `AnalysisTools` are:

- `compute_revenue_summary`
  - Computes historical revenue, perfect revenue, and the revenue gap.
- `identify_high_price_intervals`
  - Finds the highest-price intervals and shows scenario behavior in those periods.
- `compare_dispatch`
  - Compares charge, discharge, revenue, and SOC between historical and perfect scenarios.
- `analyze_state_of_charge`
  - Summarizes SOC behavior and counts low/high SOC intervals.
- `find_price_capture_gaps`
  - Finds expensive intervals where the perfect case captured more value.
- `summarize_schedule_adherence`
  - Compares `expected` versus `cleared` dispatch to measure execution slippage.

Important detail:

- if `cleared` rows exist, they are used for realized performance calculations
- this keeps the revenue comparison aligned with actual operation instead of planned dispatch

### `agent.py`

This file contains the LLM agent logic.

Main responsibilities:

- define the system prompt
- define tool schemas for the model
- map tool names to real Python functions
- run the OpenAI Responses API tool-calling loop

The agent does not inspect raw interval rows directly. Instead, it:

1. receives dataset metadata
2. selects tools to call
3. receives structured outputs
4. uses those outputs to produce the final report

This is what makes the solution agentic rather than a single prompt over the full CSV.

### `report.py`

This file contains the deterministic offline reporting path.

Main responsibilities:

- call the same analysis tools directly
- assemble a final markdown report
- keep the report aligned with the take-home requirements

This path is useful for:

- local testing
- running without an API key
- verifying output format quickly

### `app.py`

This is the command-line entry point.

Main responsibilities:

- parse command-line arguments
- load the dataset
- choose between offline analysis and OpenAI agent mode
- print the final report

Supported arguments:

- `--offline`
  - Runs the deterministic local report path.
- `--csv`
  - Uses a different CSV file instead of `data.csv`.
- `--question`
  - Overrides the default prompt.
- `--model`
  - Chooses a different OpenAI model in agent mode.

### `data.csv`

This is the provided take-home dataset copied into the project folder so the app runs immediately with the expected file layout.

## End-to-End Workflow

The project runs in this order:

1. `app.py` starts the program.
2. `analysis.py` loads and validates the CSV.
3. A `DatasetContext` is created with cleaned data and metadata.
4. One of two paths runs:
   - offline path through `report.py`
   - OpenAI tool-calling path through `agent.py`
5. A trader-focused final report is printed to the terminal.

## Why This Approach Fits The Take-Home

The take-home asks for an LLM-based agent that uses tools instead of relying on one prompt over raw data.

This project follows that design:

- computation happens in Python tool functions
- the model receives structured summaries instead of the raw full dataset
- the final answer is grounded in tool outputs

Benefits of this structure:

- easier to debug
- easier to generalize to new files with the same schema
- clearer separation between analysis and language generation
- better support for evidence-backed conclusions

## Output Produced

The final report is structured as:

- Executive Summary
- Performance Gap
- Primary Driver
- Secondary Factor
- Recommendations

The report includes:

- total historical revenue
- total perfect revenue
- total revenue gap
- one primary driver with evidence
- one secondary factor with evidence
- two practical recommendations with tradeoffs

## Data Assumptions

The code expects the dataset to include:

- `SCENARIO_NAME`
- `SCHEDULE_TYPE`
- `START_DATETIME`
- `SOC`
- `CHARGE_ENERGY`
- `DISCHARGE_ENERGY`
- `PRICE_ENERGY`
- either `REVENUE` or `REVENUE_ENERGY`

The code also assumes:

- scenario names include `historical` and `perfect`
- the file may contain both `expected` and `cleared` rows
- if `cleared` exists, it should be used as the basis for realized performance

## Setup

Create and activate a local virtual environment:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install pandas openai
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

## How To Run

Run the local deterministic version:

```powershell
python app.py --offline
```

This mode:

- does not call the OpenAI API
- does not require an API key
- still uses the same analysis logic as the agent-backed version

Run the OpenAI tool-calling version:

```powershell
$env:OPENAI_API_KEY="your_key_here"
python app.py
```

Optional custom CSV:

```powershell
python app.py --csv other_file.csv --offline
```

Optional custom model:

```powershell
python app.py --model gpt-4.1-mini
```

Optional custom prompt:

```powershell
python app.py --question "Analyze this battery dataset and explain the main revenue gap." --offline
```
