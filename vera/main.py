from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .engine import simulate
from .experiments import compare, position_sweep
from .models import ExperimentRequest, RunRequest, Scenario, Workflow
from .workflows import describe, order_options

STATIC = Path(__file__).with_name("static")
app = FastAPI(title="VERA Simulator", version="1.0.0")
app.mount("/assets", StaticFiles(directory=STATIC), name="assets")


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC / "index.html")


@app.get("/api/workflows")
def workflows():
    return {
        "order_templates": order_options(),
        "order_steps": describe(Scenario(workflow=Workflow.ORDER)),
        "airline_steps": describe(Scenario(workflow=Workflow.AIRLINE)),
        "defaults": RunRequest().model_dump(mode="json"),
    }


@app.post("/api/simulate")
def run(request: RunRequest):
    return simulate(request, request.policy)


@app.post("/api/experiments")
def experiment(request: ExperimentRequest):
    return compare(request)


@app.post("/api/position-sweep")
def sweep(request: Scenario):
    return position_sweep(request)
