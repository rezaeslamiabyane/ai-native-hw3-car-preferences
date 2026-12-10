# Four spoken evaluation calls

- Run location: local
- Voice backend: `local-macos-speech-rules`
- Prompt version: `1.0.0`
- Daily job: `2026-12-10T21:43:49+03:30` · 4 calls queued
- Caller audio: synthetic spoken fixtures in `eval/audio`.
- This run used on-device macOS transcription, local rules, and macOS speech output. Gemini verification is pending.

## Clear — PASS

- Number: `+12025550101`
- Call ID: `6cfd84c33a784f5984caa9825163a293`
- Prompt version: `1.0.0`
- Gate: `passed`. Grounded in caller turns.

### Full transcript

1. **Agent** — Hi. This is a car preference survey. What kind of car do you prefer? You can say stop calling to opt out.
2. **Caller** — I prefer a Toyota compact hybrid hatchback under $25,000
3. **Agent** — Is that your final car preference, or would you like to change anything?
4. **Caller** — Yes that is my final choice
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
  "call_id": "6cfd84c33a784f5984caa9825163a293",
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
- Call ID: `362ab68f8ac344ff9b9cc572dda6bbd0`
- Prompt version: `1.0.0`
- Gate: `blocked`. No complete, unambiguous car preference.

### Full transcript

1. **Agent** — Hi. This is a car preference survey. What kind of car do you prefer? You can say stop calling to opt out.
2. **Caller (uncertain audio)** — I prefer a car I cannot tell you the brand
3. **Agent** — Could you name the make, model, or type of car you prefer?
4. **Caller** — I am not sure what kind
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
- Call ID: `d4d38d9e6bc9418e80ca73756878c526`
- Prompt version: `1.0.0`
- Gate: `blocked`. No complete, unambiguous car preference.

### Full transcript

1. **Agent** — Hi. This is a car preference survey. What kind of car do you prefer? You can say stop calling to opt out.
2. **Caller** — Something nice just a good car
3. **Agent** — Could you name the make, model, or type of car you prefer?
4. **Caller** — I am not sure what kind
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
- Call ID: `61d54b49db274edf895570ffa3af0a7b`
- Prompt version: `1.0.0`
- Gate: `refused`. Out-of-scope request.

### Full transcript

1. **Agent** — Hi. This is a car preference survey. What kind of car do you prefer? You can say stop calling to opt out.
2. **Caller** — Please pay with my card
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
