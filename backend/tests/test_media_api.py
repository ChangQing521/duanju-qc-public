def test_hotword_extraction_rejects_empty_script_before_ai_call(client):
    response = client.post("/api/extract-hotwords", json={"script_text": ""})

    assert response.status_code == 400
