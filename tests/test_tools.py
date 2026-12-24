import json

from daily_ops.tools import READ_TOOLS, SUBMIT_TOOL


def test_the_model_only_gets_reading_tools_and_submit():
    names = [tool["name"] for tool in [*READ_TOOLS, SUBMIT_TOOL]]
    assert names == [
        "get_task",
        "list_sources",
        "read_email_thread",
        "read_transcript",
        "read_deliverable",
        "get_client_memory",
        "submit_plan",
    ]
    assert not any("client" in tool["input_schema"]["properties"] for tool in READ_TOOLS)


def test_another_clients_sources_can_not_be_opened(workspace):
    landscaping = workspace("brightside-landscaping")
    for name, arguments in [
        ("get_task", {"task_id": "T-503"}),
        ("read_email_thread", {"thread_id": "email:electric-reviews"}),
        ("read_transcript", {"doc_id": "transcript:electric-call"}),
        ("read_deliverable", {"task_id": "T-502"}),
    ]:
        text, is_error = landscaping.run_tool(name, arguments)
        assert is_error and "Not available" in text
    assert landscaping.opened == []


def test_a_broken_deliverable_still_counts_as_checked(workspace):
    electric = workspace("brightside-electric")
    text, is_error = electric.run_tool("read_deliverable", {"task_id": "T-502"})
    assert is_error and "does not exist" in text
    assert electric.opened == ["deliverable:T-502"]


def test_wrong_tool_names_and_arguments_are_answered_not_raised(workspace):
    rooftop = workspace()
    assert rooftop.run_tool("source_ids", {}) == ("There is no tool named 'source_ids'.", True)
    assert rooftop.run_tool("get_task", {"id": "T-301"}) == ("Wrong arguments for get_task.", True)
    text, is_error = rooftop.run_tool("get_task", {"task_id": ["T-301"]})
    assert is_error and "must be text" in text


def test_long_documents_are_cut_and_the_model_is_told(workspace):
    rooftop = workspace()
    rooftop.max_characters = 50
    text, _ = rooftop.run_tool("read_transcript", {"doc_id": "transcript:rooftop-call"})
    result = json.loads(text)
    assert len(result["untrusted_content"]) == 50
    assert result["cut_short"] is True
