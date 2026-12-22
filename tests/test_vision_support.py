from magent.core.vision import model_supports_vision


def test_qwen35_text_not_vision_even_when_lmstudio_multimodal():
    assert not model_supports_vision(
        "qwen/qwen3.5-9b",
        kind="multimodal",
        capabilities=["vision"],
    )


def test_qwen_vl_still_vision():
    assert model_supports_vision("qwen/qwen2.5-vl-7b-instruct", kind="llm", capabilities=())