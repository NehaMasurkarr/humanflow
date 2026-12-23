import os

import pytest

FILTERS = dict(mode="global", dataset_id="un_stock_2024", year=2024, measure="stock_persons")


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("Top 3 corridors", "corridors"),
        ("Which destinations received the most?", "destinations"),
        ("How has migration changed over time?", "trends"),
        ("Top origins", "origins"),
    ],
)
def test_assistant(globe_client, question, intent):
    response = globe_client.post("/v1/assistant", json=dict(question=question, filters=FILTERS))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == intent
    if intent == "trends":
        if os.getenv("HUMANFLOW_CHAT_MODEL"):
            assert body["engine"] == "Qwen"
        evidence = globe_client.get("/v1/analytics/trends", params=FILTERS).json()["items"]
        assert body["rows"] == evidence
    assert body["rows"][0]["label"] in body["answer"]
    assert body["sources"][0]["source_sha256"]
    if intent == "corridors":
        assert len(body["rows"]) == 3


def test_reject_invalid_requests(globe_client):
    for question in (
        "Top corridors; drop table x",
        "Top 999 corridors",
        "Top origins in 2030",
        "Why is migration increasing?",
        "SELECT 1",
        "Net interstate migration",
    ):
        result = globe_client.post("/v1/assistant", json=dict(question=question, filters=FILTERS))
        assert result.status_code == 422, question
    for field in ({"origin_id": "state:06"}, {"dataset_id": "unknown"}, {"sql": "SELECT 1"}):
        result = globe_client.post(
            "/v1/assistant", json=dict(question="Top corridors", filters=FILTERS | field)
        )
        assert result.status_code == 422


def test_geography_resolution(globe_client):
    def ask(text):
        return globe_client.post("/v1/assistant", json=dict(question=text, filters=FILTERS))

    first = ask("Top corridors").json()["rows"][0]
    origin, destination = first["label"].split(" → ")
    result = ask(f"Top corridors from {origin} to {destination}").json()
    assert result["rows"] == [first]
    assert ask("Top corridors from unknown").status_code == 422
