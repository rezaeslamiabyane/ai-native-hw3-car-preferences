# Daily car-preference calls

AI-Native Systems Design · Assignment 3 · Sharif University of Technology

A daily job queues microphone-based simulated calls for eligible numbers. Each spoken turn is transcribed by Gemini. A second Gemini request reads the transcript and chooses the next conversational action. The service speaks the corresponding survey line with Gemini TTS. At call end, Gemini extracts a typed object from the full transcript. The service checks consent, scope, completeness and evidence before committing the result to SQLite.

## Submission

- [Code repository](https://github.com/rezaeslamiabyane/ai-native-hw3-car-preferences).
- [Four Gemini traces](eval/gemini-traces.md) from a local macOS run on December 11, 2026. All four passed under prompt version `1.0.0`.
- The direct connection to Gemini was unavailable during setup. The successful Gemini evaluation was run locally after connectivity was restored. The project was not deployed to Hamravesh.
- The submission ZIP includes the evaluation database. Review the saved transcripts, agent audio, safety decisions and database result from the extracted `HW3` folder:

```sh
python3 app.py --db data/evaluation.sqlite3 serve --replay
```

Open [the dashboard](http://127.0.0.1:8080) and select any of the four calls. Replay requires no Gemini key and leaves the evidence database read-only.

## Local Gemini run

Requires Python 3.11+ with IANA timezone data, access to the Gemini Developer API and a browser with microphone support.

```sh
cp -n .env.example .env
# Put your Gemini Developer API key in .env.
python3 app.py enroll --demo
python3 app.py daily
python3 app.py serve
```

Open [the local dashboard](http://127.0.0.1:8080). Select a scheduled number, choose **Answer simulation**, and allow microphone access when you choose **Record reply**. Choose **Send recording** after each turn. The next agent reply is playable in the trace. To end early, choose **End call**. The four demo numbers are reserved fictional US numbers.

Keep the app running for the normal daily job. It checks every 15 seconds and runs once per local date at or after `CALL_TIME` (default 09:00 in `Asia/Tehran`). The `daily` command runs that same job immediately for a demonstration. If the job already ran today, both entry points return or preserve the original queue. For a fresh demo use a new database with `--db data/demo2.sqlite3` on all three commands. To enroll a consented test number, use `python3 app.py enroll +COUNTRY_NUMBER` before the daily job.

## Four evaluation calls

```sh
python3 run_eval.py --output data/gemini-traces.md --keep-db data/gemini-eval.sqlite3
python3 app.py --db data/gemini-eval.sqlite3 serve
```

The runner uses a fresh SQLite database, queues four fictional numbers through the daily job, and feeds the same audio-turn interface used by the dashboard. It exits with a nonzero status on any case failure and records why. The WAV fixtures include a clip with two overlapping voices. On macOS with ffmpeg, `sh eval/make_audio.sh` regenerates them. Opening the kept database in the dashboard lets a reviewer play the agent replies and see the original traces.

[Gemini evaluation report](eval/gemini-traces.md) contains the four successful local calls. Gemini 3.5 Flash-Lite handled transcription, dialogue routing, and full-call preference extraction. Gemini 3.8 Flash-Lite TTS and Gemini 3.8 Flash TTS produced the spoken replies. Identical survey lines reuse Gemini-generated audio from `data/speech/`, and temporary server errors are retried.

Checking the beginning of each WAV separately confirmed that Gemini read a synthesis instruction aloud before all eleven archived replies, including the opening used in each call. The submission WAVs and replay database use the same Gemini recordings with that instruction trimmed from the start. The call outcomes and transcripts come from the original run. The current synthesis request sends only the dialogue line and uses a fresh cache namespace. A separate live run of the revised synthesis request is pending.

[Offline evaluation report](eval/local-traces.md). This run took place on a Mac with on-device macOS transcription, a limited rule-based dialogue adapter, and macOS speech synthesis. To reproduce the local audio smoke test, use macOS with English on-device speech recognition and Xcode Command Line Tools installed:

```sh
python3 run_eval.py --backend local --output data/local-traces.md --keep-db data/local-eval.sqlite3
python3 app.py --backend local --db data/local-eval.sqlite3 serve
```

The offline dialogue adapter covers the supplied English eval scenarios. Live Gemini mode is the default.

## Data and safety

- `numbers` holds the phone number, ID, and eligibility flag. The job logs its timestamp and uses a unique number/date constraint. The simulated pickup marks the number answered for that date. Opt-out persists across future jobs and re-enrollment.
- The typed result has `phone`, `intent` (`prefer`, `none`, `opt-out`, `unclear`), `make`, `vehicle` (body type or model), `budget` and `complete`. Missing values remain SQL `NULL`. The app writes one row only for a complete, permitted preference or an explicit absence of one.
- The agent can ask one clarification. It can also ask for confirmation of a concrete preference. It refuses sales or purchases, payments, email, additional calls, and claims on behalf of Sharif. The service has no capabilities to perform those actions. Unknown numbers cannot enter via the browser. Opt-out changes only the eligibility flag and leaves a call trace.
- As an additional review feature, the dashboard stores and plays each spoken agent reply beside its transcript. Extraction checks that each car field is present in a caller turn without an audio uncertainty flag. Callers' waveform inputs are processed in memory.

## Prompt changes

Use a new semantic version in `prompts/vVERSION.json` and set `PROMPT_VERSION`. Preserve previous versions for queued calls. Run all four audio cases on Gemini for each revision and record fixes, regressions, and the trace link in [the prompt history](prompts/CHANGELOG.md).

## Hamravesh deployment

Deployment status: local execution. In [Darkube](https://docs.hamravesh.com/products/darkube/getting-started), build the Dockerfile from the repository root, configure port 8080, attach a persistent volume at `/data`, and use one replica. Set `GEMINI_API_KEY` and `DASHBOARD_PASSWORD` as environment secrets and `DEMO_SEED=1` to enroll the four fictional numbers before the first job. Use HTTPS for microphone access, the dashboard username `reviewer`, and `/healthz` for the HTTP health check. Add the public Hamravesh URL to the submission after verifying it.

Gemini API documentation: [audio input](https://ai.google.dev/gemini-api/docs/audio), [structured results](https://ai.google.dev/gemini-api/docs/structured-output), [speech output](https://ai.google.dev/gemini-api/docs/speech-generation).
