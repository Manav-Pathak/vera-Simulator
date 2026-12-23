from random import Random

from .models import Fault, Mode, Policy, Scenario
from .workflows import Output, corrupt, load_benchmark


def confidence_for(local_correct: bool, accepts: bool, draw: float) -> float:
    # The simulated confidence distributions overlap. Correctness is never
    # passed to the controller, which only sees the reported confidence.
    center = 0.79 if local_correct == accepts else 0.52
    return round(center + 0.36 * (draw - 0.5), 3)


def simulate(scenario: Scenario, policy: Policy, *, trace: bool = True) -> dict:
    benchmark = load_benchmark(scenario)
    state: dict[str, Output] = {}
    trajectory = []
    log = [{"level": "init", "message": "Ground truth loaded."}] if trace else []
    totals = {
        "correct_steps": 0, "corrupted_steps": 0, "blocked_steps": 0,
        "halted_steps": 0, "recovered_steps": 0, "false_acceptances": 0,
        "false_rejections": 0, "agent_attempts": 0, "primary_checks": 0,
        "recovery_checks": 0, "incorrect_recovery_checks": 0, "retries": 0,
        "regressive_revisions": 0,
    }

    def emit(level, message):
        if trace:
            log.append({"level": level, "message": message})

    for index, step in enumerate(benchmark.steps, 1):
        missing = [parent for parent in step.parents if parent not in state]
        attempts = []
        committed = None
        recovered = False
        verdict_fault_seen = False
        truth = benchmark.truth[step.key]

        if missing:
            status = "blocked"
            totals["blocked_steps"] += 1
            emit("blocked", f"Step {index} blocked by {', '.join(missing)}.")
        else:
            expected = step.calculate(state)
            manual = scenario.mode == Mode.MANUAL and scenario.fault_step == index
            random_faults = scenario.mode == Mode.RANDOM
            previous_correct = False

            for attempt in range(scenario.max_retries + 1):
                # Each logical trial/step/attempt gets its own random stream.
                # Extra checks or retries never shift the draws for later steps.
                rng = Random((scenario.seed << 16) | (index << 4) | attempt)
                action_draw, verdict_draw, confidence_draw, check_draw = (rng.random() for _ in range(4))
                scripted_revision = manual and scenario.fault == Fault.FALSE_REJECTION and attempt == 1 and previous_correct
                if attempt == 0 or not previous_correct:
                    random_action_error = random_faults and action_draw < scenario.agent_error_rate
                else:
                    random_action_error = random_faults and action_draw < scenario.revision_regression_rate
                scripted_agent_error = manual and attempt == 0 and scenario.fault in {
                    Fault.FALSE_ACCEPTANCE, Fault.AGENT_ERROR,
                }
                candidate = (
                    corrupt(step, expected, attempt)
                    if scripted_agent_error or scripted_revision or random_action_error
                    else expected
                )
                local_correct = candidate == expected
                totals["agent_attempts"] += 1
                if attempt:
                    totals["retries"] += 1
                    if previous_correct and not local_correct:
                        totals["regressive_revisions"] += 1
                        emit("fault", f"Step {index}: The revision changed a correct proposal into an incorrect one.")
                previous_correct = local_correct

                primary = None
                secondary = None
                confidence = None
                risk = None
                if policy == Policy.NO_VERIFIER:
                    accept = True
                else:
                    accept = local_correct
                    if policy != Policy.ORACLE:
                        if manual and attempt == 0 and scenario.fault != Fault.AGENT_ERROR:
                            accept = scenario.fault == Fault.FALSE_ACCEPTANCE
                        elif scripted_revision:
                            accept = True
                        elif random_faults:
                            error_rate = (
                                scenario.false_rejection_rate if local_correct
                                else scenario.false_acceptance_rate
                            )
                            if verdict_draw < error_rate:
                                accept = not accept
                    primary = "accept" if accept else "reject"
                    totals["primary_checks"] += 1
                    if accept != local_correct:
                        verdict_fault_seen = True
                        category = "false_acceptances" if accept else "false_rejections"
                        totals[category] += 1
                        problem = "Incorrect action accepted" if accept else "Correct action rejected"
                        emit("fault", f"Step {index}, attempt {attempt + 1}: {problem}.")
                    elif scripted_agent_error:
                        emit("fault", f"Step {index}: An incorrect agent action was detected.")

                    confidence = confidence_for(local_correct, accept, confidence_draw)
                    dependencies = benchmark.descendants[step.key] / (scenario.step_count - 1)
                    risk = min(1.0, (
                        0.45 * step.criticality + 0.40 * dependencies
                        + 0.15 * (1 - confidence) + 0.14 * (not step.reversible)
                        + 0.10 * (not accept) + 0.05 * attempt
                    ))
                    should_check = policy == Policy.ALWAYS_CHECK or (
                        policy == Policy.RISK_AWARE and risk >= scenario.risk_threshold
                    )
                    if should_check and totals["recovery_checks"] < scenario.check_budget:
                        accept = local_correct != (check_draw < scenario.check_error_rate)
                        secondary = "accept" if accept else "reject"
                        totals["recovery_checks"] += 1
                        totals["incorrect_recovery_checks"] += int(accept != local_correct)
                        emit("check", f"Step {index}, attempt {attempt + 1}: Independent check says {secondary}.")
                    elif should_check:
                        emit("check", f"Step {index}, attempt {attempt + 1}: Independent check budget exhausted.")

                if trace:
                    attempts.append({
                        "attempt": attempt + 1, "proposal": candidate,
                        "correct_given_inputs": local_correct, "primary_verdict": primary,
                        "confidence": confidence, "risk": round(risk, 3) if risk is not None else None,
                        "independent_verdict": secondary,
                        "decision": "commit" if accept else ("retry" if attempt < scenario.max_retries else "halt"),
                    })
                if accept:
                    committed = candidate
                    state[step.key] = committed
                    recovered = local_correct and (attempt > 0 or verdict_fault_seen)
                    break

            if committed is None:
                status = "halted"
                totals["halted_steps"] += 1
                emit("halted", f"Step {index} halted after {attempt + 1} attempt(s).")
            elif committed != truth:
                status = "propagated" if committed == expected else "corrupted"
                totals["corrupted_steps"] += 1
                emit("cascade" if status == "propagated" else "fault",
                     f"Step {index}: {'Inherited a bad input' if status == 'propagated' else 'Committed an incorrect output'}.")
            else:
                status = "recovered" if recovered else "correct"
                totals["correct_steps"] += 1
                totals["recovered_steps"] += int(recovered)
                if recovered:
                    emit("recovered", f"Step {index}: Correct output committed after recovery.")

        if trace:
            trajectory.append({
                "index": index, "key": step.key, "name": step.name,
                "parents": list(step.parents), "blocked_by": missing,
                "descendants": benchmark.descendants[step.key], "status": status,
                "output": committed, "ground_truth": truth, "attempts": attempts,
            })

    success = totals["correct_steps"] == scenario.step_count
    totals["affected_steps"] = totals["corrupted_steps"] + totals["blocked_steps"] + totals["halted_steps"]
    totals["task_completion_pct"] = 100 if success else 0
    totals["verifier_accuracy_pct"] = (
        round(100 * (1 - (totals["false_acceptances"] + totals["false_rejections"]) / totals["primary_checks"]), 2)
        if totals["primary_checks"] else None
    )
    if totals["corrupted_steps"]:
        emit("cascade", f"{totals['corrupted_steps']} committed output(s) differ from ground truth.")
    emit("end", f"Task {'succeeded' if success else 'failed'}.")
    return {"success": success, "metrics": totals, "trajectory": trajectory, "log": log}
