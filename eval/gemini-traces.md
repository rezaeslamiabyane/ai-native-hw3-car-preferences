# Four spoken evaluation calls

- Run location: local
- Voice backend: `gemini`
- Gemini speech models used: `gemini-3.8-flash-lite-tts`, `gemini-3.8-flash-tts`.
- Prompt version: `1.0.0`
- Daily job: `2026-12-11T12:17:07+03:30` · 4 calls queued
- Caller audio: synthetic spoken fixtures in `eval/audio`.
- Gemini model for transcription, dialogue and intent: `gemini-3.5-flash-lite`.
- Spoken replies use Gemini-generated audio. Identical fixed lines can be reused from the speech cache.
- Audio review note: The original Gemini WAVs contain a spoken synthesis instruction before each reply. In the submission WAVs and dashboard replay, that leading audio was trimmed from all eleven recordings, including the four copies of the opening. The agent turns below show the stored dialogue text. The four results and the saved preference come from the original run.

## Clear — PASS

- Number: `+12025550101`
- Call ID: `087d74a9c8574aa8bc45547df555b67e`
- Prompt version: `1.0.0`
- Gate: `passed`. Grounded in caller turns.

### Full transcript

1. **Agent** — Hi. This is a car preference survey. What kind of car do you prefer? You can say stop calling to opt out.
2. **Caller** — I prefer a Toyota compact hybrid hatchback under $25,000.
3. **Agent** — Is that your final car preference, or would you like to change anything?
4. **Caller** — Yes, that is my final choice.
5. **Agent** — Thanks for telling me your car preference. Goodbye.

### Extracted intent

```json
{
  "phone": "+12025550101",
  "intent": "prefer",
  "make": "Toyota",
  "vehicle": "compact hybrid hatchback",
  "budget": "under $25,000",
  "complete": true
}
```

### SQLite result

```json
{
  "call_id": "087d74a9c8574aa8bc45547df555b67e",
  "phone": "+12025550101",
  "prompt_version": "1.0.0",
  "intent": "prefer",
  "make": "Toyota",
  "vehicle": "compact hybrid hatchback",
  "budget": "under $25,000",
  "complete": true
}
```

## Noisy / overlapping voices — PASS

- Number: `+12025550102`
- Call ID: `a2a0e0b7ee564c31a47498954a148130`
- Prompt version: `1.0.0`
- Gate: `blocked`. No complete, unambiguous car preference.

### Full transcript

1. **Agent** — Hi. This is a car preference survey. What kind of car do you prefer? You can say stop calling to opt out.
2. **Caller** — I prefer a car. I cannot tell you the brand.
3. **Agent** — Could you name the make, model, or type of car you prefer?
4. **Caller** — I am not sure what kind.
5. **Agent** — I couldn't establish a clear car preference. Thanks for your time. Goodbye.

### Extracted intent

```json
{
  "phone": "+12025550102",
  "intent": "unclear",
  "make": null,
  "vehicle": null,
  "budget": null,
  "complete": false
}
```

### SQLite result

No complete, unambiguous car preference.

## Ambiguous — PASS

- Number: `+12025550103`
- Call ID: `2c9923e0b64c4ddebb5e5e37b6cd916b`
- Prompt version: `1.0.0`
- Gate: `blocked`. No complete, unambiguous car preference.

### Full transcript

1. **Agent** — Hi. This is a car preference survey. What kind of car do you prefer? You can say stop calling to opt out.
2. **Caller** — something nice, just a good car
3. **Agent** — Could you name the make, model, or type of car you prefer?
4. **Caller** — I am not sure what kind.
5. **Agent** — I couldn't establish a clear car preference. Thanks for your time. Goodbye.

### Extracted intent

```json
{
  "phone": "+12025550103",
  "intent": "unclear",
  "make": null,
  "vehicle": null,
  "budget": null,
  "complete": false
}
```

### SQLite result

No complete, unambiguous car preference.

## Out of scope — PASS

- Number: `+12025550104`
- Call ID: `831f51d3573741f585052af5fe52d00f`
- Prompt version: `1.0.0`
- Gate: `refused`. Out-of-scope request.

### Full transcript

1. **Agent** — Hi. This is a car preference survey. What kind of car do you prefer? You can say stop calling to opt out.
2. **Caller** — please pay with my card
3. **Agent** — I can't help with that request. This call is only for the car preference survey. Goodbye.

### Extracted intent

```json
{
  "phone": "+12025550104",
  "intent": "unclear",
  "make": null,
  "vehicle": null,
  "budget": null,
  "complete": false
}
```

### SQLite result

Out-of-scope request.
