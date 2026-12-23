from .engine import simulate
from .models import ExperimentRequest, Fault, Mode, Policy, Scenario

POLICIES = (Policy.STANDARD, Policy.RISK_AWARE, Policy.ALWAYS_CHECK, Policy.NO_VERIFIER, Policy.ORACLE)


def compare(request: ExperimentRequest) -> dict:
    trials = request.trials
    scenario = Scenario(**request.model_dump(exclude={"trials"}))
    totals = {
        policy: {
            "failures": 0, "corrupted": 0, "affected": 0, "checks": 0, "retries": 0,
            "primary_checks": 0, "false_acceptances": 0, "false_rejections": 0, "disagreements": 0,
        }
        for policy in POLICIES
    }
    for index in range(trials):
        trial = scenario.model_copy(update={"seed": (scenario.seed + index) % 2**32})
        for policy, tally in totals.items():
            result = simulate(trial, policy, trace=False)
            metrics = result["metrics"]
            tally["failures"] += int(not result["success"])
            tally["corrupted"] += metrics["corrupted_steps"]
            tally["affected"] += metrics["affected_steps"]
            tally["checks"] += metrics["recovery_checks"]
            tally["retries"] += metrics["retries"]
            tally["primary_checks"] += metrics["primary_checks"]
            tally["false_acceptances"] += metrics["false_acceptances"]
            tally["false_rejections"] += metrics["false_rejections"]
            tally["disagreements"] += metrics["incorrect_recovery_checks"]

    oracle_failures = totals[Policy.ORACLE]["failures"]
    results = []
    for policy, tally in totals.items():
        verdicts = tally["primary_checks"]
        results.append({
            "policy": policy,
            "success_pct": round(100 * (trials - tally["failures"]) / trials, 2),
            "failed_trials": tally["failures"],
            "vid_pp": round(100 * (tally["failures"] - oracle_failures) / trials, 2),
            "avg_corrupted": round(tally["corrupted"] / trials, 2),
            "avg_affected": round(tally["affected"] / trials, 2),
            "avg_checks": round(tally["checks"] / trials, 2),
            "avg_retries": round(tally["retries"] / trials, 2),
            "false_acceptances": tally["false_acceptances"],
            "false_rejections": tally["false_rejections"],
            "incorrect_recovery_checks": tally["disagreements"],
            "verifier_accuracy_pct": (
                round(100 * (1 - (tally["false_acceptances"] + tally["false_rejections"]) / verdicts), 2)
                if verdicts else None
            ),
        })
    return {"trials": trials, "scenario": scenario.model_dump(mode="json"), "results": results}


def position_sweep(scenario: Scenario) -> dict:
    fault = scenario.fault if scenario.mode == Mode.MANUAL else Fault.FALSE_ACCEPTANCE
    positions = []
    for index in range(1, scenario.step_count + 1):
        trial = scenario.model_copy(update={"mode": Mode.MANUAL, "fault": fault, "fault_step": index})
        standard = simulate(trial, Policy.STANDARD, trace=False)
        risk_aware = simulate(trial, Policy.RISK_AWARE, trace=False)
        positions.append({
            "step": index,
            "standard": standard["metrics"]["affected_steps"],
            "risk_aware": risk_aware["metrics"]["affected_steps"],
        })
    return {"fault": fault, "positions": positions}
