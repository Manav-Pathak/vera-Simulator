import unittest

from pydantic import ValidationError

from vera.engine import simulate
from vera.experiments import compare, position_sweep
from vera.models import ExperimentRequest, Fault, Mode, Policy, Scenario, Workflow


class SimulatorTests(unittest.TestCase):
    def test_airline_reference(self):
        result = simulate(Scenario(workflow="airline", mode="clean"), Policy.STANDARD)
        self.assertTrue(result["success"])
        steps = result["trajectory"]
        self.assertEqual(len(steps), 7)
        self.assertEqual(steps[3]["output"], {"quote_usd": 1200})
        self.assertEqual(steps[-1]["output"], {
            "reservation": "YAX4DR", "upgrade_all": False, "free_bags": 2,
        })

    def test_airline_underquote_and_recovery(self):
        case = Scenario(workflow="airline", fault_step=4)
        steps = simulate(case, Policy.STANDARD)["trajectory"]
        self.assertEqual(steps[3]["output"]["quote_usd"], 600)
        self.assertEqual([s["status"] for s in steps[3:]],
                         ["corrupted", "propagated", "correct", "propagated"])
        self.assertTrue(steps[-1]["output"]["upgrade_all"])
        recovered = simulate(case, Policy.RISK_AWARE)
        self.assertTrue(recovered["success"])
        self.assertEqual(recovered["trajectory"][3]["status"], "recovered")

    def test_airline_sweep(self):
        with self.assertRaises(ValidationError):
            Scenario(workflow="airline", fault_step=8)
        sweep = position_sweep(Scenario(workflow="airline"))
        self.assertEqual([p["standard"] for p in sweep["positions"]], [4, 2, 4, 3, 2, 2, 1])
        for position, quote, upgrade in [(2, 744, False), (3, 456, True)]:
            steps = simulate(Scenario(workflow="airline", fault_step=position),
                             Policy.STANDARD)["trajectory"]
            self.assertEqual(steps[3]["output"]["quote_usd"], quote)
            self.assertEqual(steps[-1]["output"]["upgrade_all"], upgrade)

    def test_reference_cascade(self):
        result = simulate(Scenario(), Policy.STANDARD)
        self.assertFalse(result["success"])
        self.assertEqual(result["metrics"]["corrupted_steps"], 9)
        self.assertEqual(result["metrics"]["verifier_accuracy_pct"], 91.67)
        self.assertEqual([row["status"] for row in result["trajectory"]],
                         ["correct"] * 3 + ["corrupted"] + ["propagated"] * 8)

    def test_false_rejection_creates_regression(self):
        scenario = Scenario(workflow=Workflow.ORDER, fault=Fault.FALSE_REJECTION, fault_step=6)
        result = simulate(scenario, Policy.STANDARD)
        tax = result["trajectory"][5]
        self.assertEqual(tax["ground_truth"]["total_paise"], 118_000)
        self.assertEqual(tax["output"]["total_paise"], 120_000)
        self.assertEqual([attempt["primary_verdict"] for attempt in tax["attempts"]], ["reject", "accept"])
        self.assertEqual(result["metrics"]["regressive_revisions"], 1)
        repaired = simulate(scenario, Policy.RISK_AWARE)
        self.assertTrue(repaired["success"])
        self.assertEqual(repaired["trajectory"][5]["output"]["total_paise"], 118_000)

    def test_independent_check_can_preserve_correct_proposal(self):
        scenario = Scenario(fault=Fault.FALSE_REJECTION)
        result = simulate(scenario, Policy.RISK_AWARE)
        self.assertTrue(result["success"])
        fault = result["trajectory"][3]
        self.assertEqual(fault["status"], "recovered")
        self.assertEqual(len(fault["attempts"]), 1)
        self.assertEqual(fault["attempts"][0]["independent_verdict"], "accept")

    def test_recovery_of_false_acceptance_and_budget_limit(self):
        repaired = simulate(Scenario(), Policy.RISK_AWARE)
        self.assertTrue(repaired["success"])
        self.assertGreater(repaired["metrics"]["recovery_checks"], 0)
        self.assertEqual(repaired["trajectory"][3]["status"], "recovered")
        depleted = simulate(Scenario(check_budget=0), Policy.RISK_AWARE)
        self.assertFalse(depleted["success"])
        self.assertEqual(depleted["metrics"]["recovery_checks"], 0)

    def test_independent_branch_survives_halt(self):
        scenario = Scenario(workflow=Workflow.ORDER, fault_step=4, max_retries=0, fault=Fault.AGENT_ERROR)
        result = simulate(scenario, Policy.STANDARD)
        steps = {row["key"]: row["status"] for row in result["trajectory"]}
        self.assertEqual(steps["price"], "halted")
        self.assertEqual(steps["discount"], "blocked")
        self.assertEqual(steps["address"], "correct")
        self.assertEqual(steps["delivery"], "correct")
        self.assertEqual(steps["confirm"], "blocked")

    def test_imperfect_check_can_hurt(self):
        scenario = Scenario(mode=Mode.CLEAN, check_error_rate=1, check_budget=1, max_retries=0)
        self.assertTrue(simulate(scenario, Policy.STANDARD)["success"])
        result = simulate(scenario, Policy.ALWAYS_CHECK)
        self.assertFalse(result["success"])
        self.assertEqual(result["metrics"]["incorrect_recovery_checks"], 1)

    def test_seeded_random_run_and_action_inputs(self):
        scenario = Scenario(mode=Mode.RANDOM, seed=402, length=30)
        standard = simulate(scenario, Policy.STANDARD)
        self.assertEqual(standard, simulate(scenario, Policy.STANDARD))
        oracle = simulate(scenario, Policy.ORACLE)
        for reference, trial in zip(standard["trajectory"], oracle["trajectory"], strict=True):
            if not reference["attempts"] or not trial["attempts"]:
                break
            if reference["status"] in {"corrupted", "propagated"}:
                break
            self.assertEqual(reference["attempts"][0]["proposal"], trial["attempts"][0]["proposal"])
        self.assertEqual(oracle["metrics"]["false_acceptances"] + oracle["metrics"]["false_rejections"], 0)

    def test_vid_against_perfect_verifier_and_position_sweep(self):
        completed = compare(ExperimentRequest(trials=5))
        policy = {row["policy"]: row for row in completed["results"]}
        self.assertEqual(policy[Policy.STANDARD]["vid_pp"], 100.0)
        self.assertEqual(policy[Policy.ORACLE]["vid_pp"], 0.0)
        positions = position_sweep(Scenario())["positions"]
        self.assertEqual(positions[2]["standard"], 10)
        self.assertEqual(positions[10]["standard"], 2)

    def test_manually_selected_fault_must_fit_workflow(self):
        with self.assertRaises(ValidationError):
            Scenario(length=3, fault_step=4)
        with self.assertRaises(ValidationError):
            Scenario(workflow=Workflow.ORDER, length=20, fault_step=13)


if __name__ == "__main__":
    unittest.main()
