# VERA Simulator

VERA simulates how a verifier's mistakes affect a multi-step agent workflow. Run it locally in your browser with FastAPI, Python 3.12 and uv. The agent, verifier and e-commerce data are simulated. The dashboard needs no API key, model downloads, GPU, database or Node.js.

## Run locally

Open a terminal in the project folder and run

```powershell
uv run main.py
```

Open the URL printed in the terminal. The dashboard defaults to [port 8000](http://127.0.0.1:8000) and switches to [port 8001](http://127.0.0.1:8001) if 8000 is busy. Append `/docs` for the FastAPI documentation. The server reloads when Python files change. Press Ctrl+C to stop it.

On Windows, you can install uv using `winget install --id=astral-sh.uv -e` and open a new PowerShell window. If you need Python 3.12 and uv cannot provision it automatically, run `uv python install 3.12`.

### Install with `uv pip` instead

For manual setup, use the pinned requirements file. FastAPI, Pydantic and Uvicorn are the three direct dependencies.

```powershell
uv venv --python 3.12
uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

On macOS and Linux, use `.venv/bin/python` for the interpreter path in the manual setup commands.

## Airline classroom demo

Select **Airline · τ²-Bench #12**. The case runs offline.

1. Run **No injected faults**. Two passengers need the same cabin. The upgrade costs $600 each, so keep the original cabin and add two free bags.
2. Choose **Manual fault**, **False acceptance**, **step 4** and **Standard verifier loop**. The agent quotes one fare. The verifier accepts $600. Step 5 correctly compares that wrong input with the $650 limit and recommends upgrading both. Step 6 still adds the bags correctly. Step 7 repeats the wrong decision. Click step 5 to inspect local validity and use **Export steps CSV** to open the comparison in Excel.
3. Repeat with **Risk-aware controller** and default settings. Inspect both attempts at step 4. The independent check catches the error. Its default error rate is zero. Try increasing it in Experiments before drawing conclusions.
4. Switch back to standard and compare steps 2 and 3. Omitting the first leg gives $744 for two, still over budget. The final decision survives even though VERA marks the run failed because it requires every step to match. Omitting the second leg gives $456 and flips the decision. Both runs have one wrong verifier verdict.

### Where the answers come from

The [τ²-Bench airline task file](https://github.com/sierra-research/tau2-bench/blob/main/data/tau2/domains/airline/tasks.json#L678-L755) supplies a scenario, reference tool calls and assertions. The following subset is transcribed into `airline_steps()` in `vera/workflows.py`. No external files are loaded at runtime.

| VERA step | Source in task 12 | Local interpretation |
| --- | --- | --- |
| 1 | 12_0 and 12_3 | Reservation YAX4DR, party size and original fares |
| 2–3 | 12_1, 12_2 and 12_3 | Two route searches represented by fare differences from the reference calculation |
| 4 | 12_3 | Multiply the combined difference by two |
| 5 | User instructions and cabin assertion | Check the whole party against $650 |
| 6 | 12_4 and baggage assertion | Two bags, neither chargeable |
| 7 | VERA | Summarize the two decisions |

VERA supplies the dependencies, risk weights, mistakes, recovery and intermediate labels. It omits dialogue, confirmation, payment and database operations. This is a controlled adaptation of one benchmark scenario. It does not execute the official evaluator or measure an LLM. Repeated trials vary simulated errors on this same case.

## Demo walkthrough

1. **Reproduce the screenshot.** Use Linear cascade, 12 steps, Manual fault, False acceptance at step 4 and Standard verifier loop. Nine committed outputs differ from ground truth, from step 4 to step 12. The primary verifier is 91.67% accurate even though the task fails.
2. **Recover from the same mistake.** Keep the inputs and select Risk-aware controller. With the default settings the controller double-checks the bad approval and recovers on retry. Click step 4 to see the proposals and verdicts.
3. **Show false rejection.** Use E-commerce order, template #1042, Manual fault, False rejection at step 6, and Standard verifier loop. The correct total of 118,000 paise (₹1,180) is rejected. The scripted revision submits 120,000 paise (₹1,200), and the verifier approves it. Switch to Risk-aware controller to see the independent check retain the original total. The delivery address branch can continue unaffected by the pricing fault.
4. **Compare policies.** In Experiments, run 200 seeded random trials. Compare success, Verifier-Induced Damage (VID), corrupted steps and the cost in retries and independent checks. Run an error-position sweep with the same workflow and move the separate theoretical failure-rate slider to see reliability for different workflow lengths.

## Simulation model

- The linear workflow supports 2–30 steps. The e-commerce workflow uses a 12-step dependency graph and six order templates. Each workflow computes ground truth in a clean pass. Actual outputs are computed from the committed upstream values. A locally valid action can therefore produce a globally wrong output.
- Manual false acceptance supplies an incorrect initial agent proposal and forces approval. A manual false rejection starts from a correct proposal. If a retry proceeds on that rejection, the demonstration scripts an incorrect revision and its approval. Agent-error mode injects an incorrect proposal and lets the primary verifier detect it. Choose Random faults for configurable probabilities instead of these scripted events.
- The risk-aware policy uses action criticality, the share of downstream steps, reversibility, reported confidence, the primary verdict and attempt count. It can check approvals and rejections. The simulated confidence distributions overlap and are biased toward higher confidence on correct verdicts. Independent checks observe the same committed inputs and have a configurable error rate and per-run budget. Their verdict supersedes the primary verdict when a check is performed.
- The controller can discard an uncommitted proposal, retry, or halt the current step. A halted step blocks dependent steps, while independent branches continue. The simulator holds in-memory state and does not perform external side effects or roll back previously committed steps.
- A task succeeds when every required output matches ground truth. Task completion is a binary 0% or 100% result. Corruption counts incorrect committed outputs, while affected steps also include all halted or blocked steps. Primary verifier accuracy measures per-attempt agreement with local validity, including retries. The no-verifier policy has no verifier-accuracy value.
- Each policy receives the same deterministic random streams per trial, step and attempt. The perfect-primary baseline still receives simulated agent errors and obeys retry limits. **VID** is the policy's observed failure rate minus the perfect-primary baseline's failure rate, expressed in percentage points. The simulator defaults to perfect independent checks for the live demo. For experiments, use a positive independent-check error rate and compare the resulting cost and reliability. These are synthetic results, with a separate theoretical graph for independent fatal step errors.

## Source map

| Path | Purpose |
| --- | --- |
| `vera/main.py` | FastAPI entry point, static UI and API routes |
| `vera/models.py` | Scenario validation and defaults |
| `vera/workflows.py` | Linear, e-commerce and airline workflows and clean ground truth |
| `vera/engine.py` | Agent execution, injected faults, recovery and trace |
| `vera/experiments.py` | Paired policy comparisons, VID and fault-position sweep |
| `vera/static/` | HTML, CSS and JavaScript for the dashboard |
| `tests/test_simulator.py` | Regression checks for the simulation mechanics |

Run the bundled checks with `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` on Windows or `.venv/bin/python -m unittest discover -s tests -v` on macOS and Linux.
