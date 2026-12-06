"""The decomposer judges whether a question is within OpenTrace's catalogue."""
from __future__ import annotations

from ml.rag.chatbot.answer_scope import catalogue_categories, normalize_scope
from ml.rag.chatbot.decompose_context import format_decompose_system_prompt
from ml.rag.chatbot.query_decomposer import _merge_llm_decompose


def test_the_decomposer_is_given_the_whole_catalogue() -> None:
    categories = catalogue_categories()
    assert len(categories) == 24
    assert sum(len(cat["indicators"]) for cat in categories) == 214
    prompt = format_decompose_system_prompt()
    assert "topic_scope must be EXACTLY one of: agriculture, economy, out_of_scope" in prompt
    # "What are Kenya's methane emissions?" was refused: the dashboard lists only emissions per hectare.
    assert "greenhouse gas emissions (methane, nitrous oxide, CO2 equivalent) are agriculture" in prompt
    for cat in categories:
        assert cat["name"] in prompt
        assert all(indicator in prompt for indicator in cat["indicators"])


def test_only_known_scope_labels_are_kept() -> None:
    out: dict = {"geography": [], "domains": []}
    _merge_llm_decompose(out, {"topic_scope": "Out_Of_Scope"}, "Explain quantum computing")
    assert out["topic_scope"] == "out_of_scope"
    unlabelled: dict = {"geography": [], "domains": []}
    _merge_llm_decompose(unlabelled, {"topic_scope": "sports"}, "Who won the match?")
    # An unreadable label leaves the question to the regular gates rather than refusing it.
    assert "topic_scope" not in unlabelled
    assert normalize_scope(None) == ""


def test_english_with_no_pidgin_word_is_answered_in_english() -> None:
    from ml.rag.chatbot.answer_language import detect_answer_language

    # The language model labels some plain English questions as Nigerian Pidgin.
    assert detect_answer_language("How do I grow mushrooms?") == "en"
    assert detect_answer_language("How market dey for Kano?") == "pcm"
