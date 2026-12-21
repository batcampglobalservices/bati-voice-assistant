# Train a custom "hey bati" wake word

Bati ships with a pretrained stand-in phrase, **"hey jarvis"**. Everything about
standby, waking and the sensitivity setting already works with it. A custom
"hey bati" model drops in without any code change: you only point Bati at the
file. Training happens in Google Colab (free GPU); nothing about it needs to run
on this laptop.

> Colab notebooks change over time. If a step below does not match what you see,
> follow the notebook's own instructions and the openWakeWord README; the
> end result you need is one `.onnx` file.

## 1. Train the model in Colab

1. Open the openWakeWord automatic training notebook:
   <https://colab.research.google.com/github/dscripka/openWakeWord/blob/main/notebooks/automatic_model_training.ipynb>
   (source: `notebooks/automatic_model_training.ipynb` in
   <https://github.com/dscripka/openWakeWord>).
2. **Runtime → Change runtime type → GPU** (a free T4 is enough).
3. In the first configuration section set the target word to `hey bati`
   (the field is called `target_word`).
   - The notebook makes thousands of synthetic voice samples from this text, so
     spelling matters. If "Bati" is said like "BAH-tee", try spellings such as
     `hey bah tee` until the notebook's **preview cell** sounds like you say it.
     The file name is taken from the word, so keep `hey_bati` in the model name.
   - Pick a phrase of at least 3-4 syllables; shorter phrases false-trigger more.
4. Leave the defaults for the number of samples and training steps the first time
   (training takes roughly one to two hours on the free GPU), then
   **Runtime → Run all** and wait for the last cell.
5. In the Colab file browser (left sidebar) download the finished model:
   `hey_bati.onnx` (a `.tflite` is produced too; Bati uses the **ONNX** one).

## 2. Put it on this machine

```bash
mkdir -p ~/bati-local/models
cp ~/Downloads/hey_bati.onnx ~/bati-local/models/hey_bati.onnx
```

## 3. Point Bati at it

Bati reads `~/.config/bati/bati.env` at start-up, so this also works when it is
launched from the app menu or at login (where no shell exports variables):

```bash
mkdir -p ~/.config/bati
echo 'BATI_WAKE_MODEL=/path/to/hey_bati.onnx' >> ~/.config/bati/bati.env
```

(For a one-off test in a terminal you can also run
`BATI_WAKE_MODEL=... .venv/bin/python -m gui`.) Restart Bati. The window now says
`SAY “HEY BATI”`, taken from the file name.

If the model fails to load, Bati keeps working and says so in the transcript
("Wake word unavailable: ..."). Models trained by a much newer notebook than the
installed openWakeWord (0.4.0 here) can in rare cases be incompatible; then
`pip install -U openwakeword` in the `.venv` and retry.

## 4. Tune the sensitivity

Live meter (reads the microphone, records nothing):

```bash
BATI_WAKE_MODEL=models/hey_bati.onnx .venv/bin/python -m tools.wake_scores
```

Say "hey bati" several times, then talk normally and play some music. Choose a
threshold above the scores of everything that is *not* the phrase and below the
scores of the phrase. Set it with the slider in **SETTINGS** (or
`BATI_WAKE_THRESHOLD=0.6` in `bati.env`). Start at 0.5; raise it if Bati wakes by
itself, lower it if it misses you.

## Other settings (`~/.config/bati/bati.env`)

| Setting | Default | Meaning |
|---|---|---|
| `BATI_WAKE_WORD` | `hey_jarvis` | bundled stand-in: `hey_jarvis`, `alexa`, `hey_mycroft`, `hey_marvin` |
| `BATI_WAKE_MODEL` | none | path to your own `.onnx` (overrides the above) |
| `BATI_WAKE_THRESHOLD` | `0.5` | starting sensitivity (the slider overrides it) |
| `BATI_WAKE_REPLY` | `chime` | `chime`, `yes` (Bati says "Yes?") or `none` |
| `BATI_SILENCE_TIMEOUT` | `18` | seconds of silence before it returns to standby |
