from app.chat.grounding import find_ungrounded_ids
from app.chat.tools import TOOL_NAMES, TOOL_SPECS, execute_tool, summarize_result
from tests.fakes import FakeRepo


def test_every_spec_has_an_executor():
    repo = FakeRepo()
    for spec in TOOL_SPECS:
        name = spec["function"]["name"]
        args = {"exception_id": "EXC_PAY_000016", "payment_id": "PAY_000016", "group_by": "processor"}
        assert "error" not in execute_tool(name, args, repo), name
    assert len(TOOL_NAMES) == len(TOOL_SPECS)


def test_list_exceptions_filters_and_normalizes_case():
    repo = FakeRepo()
    out = execute_tool("list_exceptions", {"severity": "critical", "sort_by": "DIFFERENCE"}, repo)
    assert out["count"] == 1 and out["exceptions"][0]["severity"] == "CRITICAL"
    assert repo.calls[-1] == ("list", None, "CRITICAL", None, "difference", 10)


def test_bad_enum_is_returned_as_error_not_raised():
    out = execute_tool("list_exceptions", {"status": "DROP TABLE"}, FakeRepo())
    assert "error" in out and "status" in out["error"]


def test_limit_is_clamped_and_garbage_rejected():
    repo = FakeRepo()
    execute_tool("list_exceptions", {"limit": 9999}, repo)
    assert repo.calls[-1][-1] == 20
    execute_tool("list_exceptions", {"limit": -5}, repo)
    assert repo.calls[-1][-1] == 1
    assert "error" in execute_tool("list_exceptions", {"limit": "many"}, repo)


def test_unknown_tool_and_non_dict_args():
    assert "error" in execute_tool("delete_everything", {}, FakeRepo())
    assert "error" not in execute_tool("get_dashboard_summary", "not a dict", FakeRepo())


def test_missing_records_are_clear_errors():
    assert execute_tool("get_exception_details", {"exception_id": "EXC_NOPE_000001"}, FakeRepo())["error"]
    assert execute_tool("get_payment", {"payment_id": "x"}, FakeRepo())["error"]


def test_repo_failure_does_not_crash_the_chat():
    class Broken(FakeRepo):
        def summary(self):
            raise RuntimeError("db down")
    out = execute_tool("get_dashboard_summary", {}, Broken())
    assert out == {"error": "tool failed: RuntimeError"}


def test_breakdown_warns_about_mixed_currencies():
    assert "note" in execute_tool("payments_breakdown", {"group_by": "processor"}, FakeRepo())
    assert "note" not in execute_tool("payments_breakdown", {"group_by": "currency"}, FakeRepo())
    assert "error" in execute_tool("payments_breakdown", {}, FakeRepo())


def test_policy_tool_reads_live_settings():
    out = execute_tool("explain_policy", {}, FakeRepo())
    assert out["min_confidence"] == 0.85 and "ESCALATE" in out["otherwise"]


def test_summaries():
    assert summarize_result("list_exceptions", {"count": 3}) == "3 exceptions"
    assert summarize_result("x", {"error": "bad"}) == "error: bad"


def test_grounding_flags_invented_ids_only():
    evidence = ['{"exception_id":"EXC_PAY_000016","payment_id":"PAY_000016"}']
    assert find_ungrounded_ids("EXC_PAY_000016 has PAY_000016", evidence) == []
    assert find_ungrounded_ids("See EXC_PAY_000099 and PAY_000016", evidence) == ["EXC_PAY_000099"]
    assert find_ungrounded_ids("about PAY_000042", evidence, user_text="tell me about PAY_000042") == []
    assert find_ungrounded_ids("no ids here, only 42 items", evidence) == []
