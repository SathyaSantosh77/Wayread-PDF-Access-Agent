import base64
import json

import pytest

from fake_ollama import FakeOllama
from pdfaccess.chart_model import (MAX_POINTS, SCHEMA, BadModelAnswer, ModelTimeout, ModelUnavailable, ask_chart_data,
                                   picture_tokens, unload_model)

IMAGE = b"\x89PNG fake image bytes"
GOOD = {"type": "bar", "title": "T", "x_label": "X", "y_label": "Y", "categories": ["a", "b"], "values": [1, 2]}


def test_returns_the_models_answer_as_a_dict():
    with FakeOllama(answer=json.dumps(GOOD)) as fake:
        assert ask_chart_data(IMAGE, host=fake.url) == GOOD


def test_sends_the_image_base64_encoded_to_the_chosen_model():
    with FakeOllama(answer=json.dumps(GOOD)) as fake:
        ask_chart_data(IMAGE, model="qwen2.5vl:7b", host=fake.url)
        request = fake.last_request
    assert request["model"] == "qwen2.5vl:7b"
    assert request["messages"][0]["images"] == [base64.b64encode(IMAGE).decode()]


def test_asks_for_json_in_the_schema_shape_with_no_randomness_and_no_streaming():
    with FakeOllama(answer=json.dumps(GOOD)) as fake:
        ask_chart_data(IMAGE, host=fake.url)
        request = fake.last_request
    assert request["format"] == SCHEMA                   # was "json": now the schema itself (step 6a)
    assert request["stream"] is False
    assert request["options"]["temperature"] == 0


def test_caps_the_answer_length_so_a_runaway_answer_stops():
    with FakeOllama(answer=json.dumps(GOOD)) as fake:
        ask_chart_data(IMAGE, host=fake.url)
        request = fake.last_request
    assert request["options"]["num_predict"] == 2048


def test_the_prompt_asks_for_data_not_a_description():
    with FakeOllama(answer=json.dumps(GOOD)) as fake:
        ask_chart_data(IMAGE, host=fake.url)
        prompt = fake.last_request["messages"][0]["content"].lower()
    assert "json" in prompt
    assert "type" in prompt and "value" in prompt


def test_accepts_an_answer_wrapped_in_code_fences():
    fenced = "```json\n" + json.dumps(GOOD) + "\n```"
    with FakeOllama(answer=fenced) as fake:
        assert ask_chart_data(IMAGE, host=fake.url) == GOOD


def test_model_not_installed_raises_model_unavailable_naming_the_model():
    with FakeOllama(status=404, error="model 'nope' not found") as fake:
        with pytest.raises(ModelUnavailable) as caught:
            ask_chart_data(IMAGE, model="nope", host=fake.url)
    assert "nope" in str(caught.value)


def test_ollama_not_running_raises_model_unavailable():
    with pytest.raises(ModelUnavailable):
        ask_chart_data(IMAGE, host="http://127.0.0.1:9", timeout=2)      # nothing listens on port 9


def test_a_slow_model_raises_model_timeout_not_model_unavailable():
    with FakeOllama(answer=json.dumps(GOOD), delay=1.5) as fake:
        with pytest.raises(ModelTimeout):
            ask_chart_data(IMAGE, host=fake.url, timeout=0.3)


@pytest.mark.parametrize("answer", [
    "The chart shows quarterly sales going up.",     # sentences, not data
    "[1, 2, 3]",                                      # JSON, but not an object
    '{"title": "no type here"}',                      # object without a "type"
    "",
])
def test_an_unusable_answer_raises_bad_model_answer(answer):
    with FakeOllama(answer=answer) as fake:
        with pytest.raises(BadModelAnswer):
            ask_chart_data(IMAGE, host=fake.url)


def test_a_list_that_reaches_the_point_limit_counts_as_cut_off():
    points = [{"label": str(i), "value": 0} for i in range(MAX_POINTS)]
    runaway = {"type": "line", "title": "", "x_label": "", "y_label": "", "unit": "", "description": "",
               "series": [{"name": "", "points": points}]}
    with FakeOllama(answer=json.dumps(runaway)) as fake:
        with pytest.raises(BadModelAnswer, match="limit"):
            ask_chart_data(IMAGE, host=fake.url)
    assert SCHEMA["properties"]["series"]["items"]["properties"]["points"]["maxItems"] == MAX_POINTS
    assert list(SCHEMA["properties"])[0] == "description"      # words first, before the data


def big_png(width, height):
    """Only the start of a PNG: enough for its size to be read."""
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + width.to_bytes(4, "big") + height.to_bytes(4, "big")


def test_a_picture_that_fits_uses_ollamas_own_room():
    with FakeOllama(answer=json.dumps(GOOD)) as fake:
        ask_chart_data(big_png(800, 1200), host=fake.url)
    assert fake.rooms == [None]


def test_a_big_picture_asks_for_more_room_before_it_is_sent():
    assert picture_tokens(big_png(1686, 2500)) == 53 * 79
    with FakeOllama(answer=json.dumps(GOOD)) as fake:
        ask_chart_data(big_png(1686, 2500), host=fake.url)
    assert fake.rooms == [8192]


def test_a_refused_picture_is_tried_again_with_more_room():
    with FakeOllama(answer=json.dumps(GOOD), needs_room=6000) as fake:
        assert ask_chart_data(IMAGE, host=fake.url) == GOOD
    assert fake.rooms == [None, 8192]


def test_a_picture_too_big_for_any_room_fails_alone_not_as_model_unavailable():
    with FakeOllama(answer=json.dumps(GOOD), needs_room=99999) as fake:
        with pytest.raises(BadModelAnswer):
            ask_chart_data(IMAGE, host=fake.url)
    assert fake.rooms == [None, 8192, 16384]


def test_another_bad_request_still_means_the_model_cannot_be_used():
    with FakeOllama(status=400, error="invalid image") as fake:
        with pytest.raises(ModelUnavailable):
            ask_chart_data(IMAGE, host=fake.url)


def test_unload_asks_ollama_to_let_go_of_the_model_now():
    with FakeOllama() as fake:
        unload_model(model="qwen3-vl:4b-instruct", host=fake.url)
    assert fake.last_request == {"model": "qwen3-vl:4b-instruct", "keep_alive": 0}


def test_unload_never_raises_when_ollama_is_not_there():
    unload_model(host="http://127.0.0.1:9")


def test_an_ollama_error_code_is_kept_on_the_error():
    with FakeOllama(status=500, error="model runner crashed") as fake:
        with pytest.raises(ModelUnavailable) as error:
            ask_chart_data(IMAGE, host=fake.url)
    assert error.value.code == 500


def test_a_missing_model_keeps_code_404():
    with FakeOllama(status=404, error="model 'nope' not found") as fake:
        with pytest.raises(ModelUnavailable) as error:
            ask_chart_data(IMAGE, host=fake.url, model="nope")
    assert error.value.code == 404
