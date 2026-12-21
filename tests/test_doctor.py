import tools.doctor as doctor


def test_model_detection_and_ollama_messages():
    assert doctor.model_listed({"models": [{"name": "qwen2.5:3b"}]})
    assert not doctor.model_listed({"models": [{"name": "llama3:8b"}]}) and not doctor.model_listed({})
    assert doctor.check_ollama(lambda: {"models": [{"name": "qwen2.5:3b"}]})[0] is True
    ok, _, why = doctor.check_ollama(lambda: {"models": []})
    assert not ok and "ollama pull qwen2.5:3b" in why

    def down():
        raise OSError("refused")
    ok, _, why = doctor.check_ollama(down)
    assert not ok and "systemctl start ollama" in why


def test_missing_tools_are_named_with_the_package_that_provides_them():
    results = doctor.check_tools(which=lambda t: None if t == "notify-send" else "/usr/bin/" + t)
    bad = [r for r in results if not r[0]]
    assert len(bad) == 1 and "libnotify-bin" in bad[0][1]


def test_voice_check_and_optional_notes(tmp_path):
    assert doctor.check_voice(tmp_path)[0] is False
    (tmp_path / "voices").mkdir()
    for n in ("en_US-lessac-medium.onnx", "en_US-lessac-medium.onnx.json"):
        (tmp_path / "voices" / n).write_text("x")
    assert doctor.check_voice(tmp_path)[0] is True
    assert any("Spotify song search is off" in n for n in doctor.optional_notes({}, tmp_path))
    assert not any("Spotify" in n for n in doctor.optional_notes({"BATI_SPOTIFY_CLIENT_ID": "x"}, tmp_path)
                   if "off" in n)
