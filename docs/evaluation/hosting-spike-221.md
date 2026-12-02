# Spike #221: where to run the model in production

**Question (#221, from the Nov 13 stakeholder review #75):** which hosting option gives
acceptable draft quality at the lowest monthly cost, and could a smaller model handle the task?

**Short answer:** a managed model (Gemini 3.5 Flash-Lite on Google's paid tier) matched our
best local model on the regression cases (7 of 9), answers in 2 to 4 seconds and costs about
**$0.003 per draft, under $3 a month at 1,000 drafts**. It is the cheapest option by far, but
client documents would leave our system and go to Google, so **FA Systems has to approve that**
before it can be used. If they don't, the fallback is our current open model (`qwen2.5:14b`) on
a rented GPU that only runs while drafting. Decision needed from the sponsor by **Dec 31, 2026**.

## Quality, speed and cost per model

All runs use the same 9 synthetic regression cases (`tests/fixtures/onboarding_flags/`), the
production prompt, schema-constrained output and the one repair attempt, through
`scripts/evaluate_profile_flags.py`. Costs use the measured tokens and each provider's paid price.

| Model | Where it runs | Right / answered (of 9) | Time per draft | Tokens per draft (in / out) | Cost per draft |
| --- | --- | --- | --- | --- | --- |
| `gemini-3.5-flash-lite` | Google (managed) | **7 / 8** | **2–4 s** | ~990 / ~1,040 | **$0.0029** |
| `gemini-3.8-flash` | Google (managed) | 3 / 4 | 7–93 s | ~990 / ~1,870 | $0.0077 ($0.0155 from Jan 1, 2027) |
| `gemini-4-hydrogen` | Google (managed) | 1 / 1 | 37 s | ~2,510 / ~3,350 | $0.0289 |
| `qwen2.5:14b` (M2, #155) | Our hardware or rented GPU | 7 / 9 | 17–63 s with a GPU; 3.5–15 min on a CPU-only laptop | ~1,000 prompt | hardware time (below) |
| `qwen2.5:7b` (M2) | Our hardware or rented GPU | 5 / 9 | faster, but misses real conflicts | – | – |
| `llama3.1:8b` (M2, Nov 12) | Our hardware or rented GPU | 0 / 9 (no valid draft) | – | – | – |
| `llama3.2:3b` (#155 comment, Nov 4) | Our hardware or rented GPU | 0 / 9 | – | – | – |

- **"Answered"**: on the free tier, Google sometimes refused or timed out ("model is experiencing
  high demand"). Those cases say nothing about quality, so they are counted separately. The paid
  tier has higher limits; availability there is not measured here.
- **The same mistake for both Flash models:** `equivalent_phone_formatting` (the same phone number
  written two ways) is flagged as a conflict. A false conflict is the safe kind of error: the
  reviewer sees it and dismisses it.
- `phone_conflict_without_business_number` is the known failure for every local model
  (`us-3.3-status.md`); Hydrogen passed it, Flash-Lite's run dropped the connection on it.
- Thinking models (3.8 Flash, Hydrogen) are slower and use 2–3× the output tokens. Too few of
  their cases were answered (4 and 1 of 9) to say whether their answers are better or worse.

**Could a smaller model handle the task?** It looks like it, for drafting: Flash-Lite, the
smallest Gemini model, got 7 of the 8 cases it answered right, the same count as our best local
model (7 of 9). It produced the most correct drafts of the Gemini models in this run, but that is
mostly because it answered the most cases: 3.8 Flash answered 4 and Hydrogen 1, so this run can't
rank the quality of their answers. A paid-tier run with every case answered would settle it.

## Monthly cost for each hosting option

Volume is not known yet, so three levels are shown. USD unless marked CAD.

| Option | 50 drafts/month | 200 drafts/month | 1,000 drafts/month | Upfront | Notes |
| --- | --- | --- | --- | --- | --- |
| **Managed: Gemini 3.5 Flash-Lite** (paid tier) | $0.15 | $0.58 | $2.88 | none | Up to 2× if every draft needs the repair call. No servers to run. |
| Managed: Gemini 3.8 Flash (paid tier) | $0.39 | $1.54 | $7.74 | none | Price doubles on Jan 1, 2027. |
| **Rented GPU, on demand** (RunPod serverless, 24 GB, ~$1.34/h, per-second billing) | ~$1.50–2.50 | ~$6–9 | ~$30–45 | none | 17–63 s per draft plus an assumed ~60 s cold start to load the model. Someone has to set up and maintain the endpoint. |
| Rented GPU, always on (RunPod RTX 4090 pod, $0.34–0.89/h) | $250–650 | $250–650 | $250–650 | none | Same price at any volume; only worth it at high, steady volume. |
| Own hardware (RTX 4090 workstation) | ~C$200–220 | ~C$200–220 | ~C$200–220 | ~C$7–8k | Upfront spread over 3 years, plus a few dollars of power. Someone has to run, update and secure it. |

Sources (checked Nov 30 – Dec 1, 2026): [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing),
[Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits),
[RunPod RTX 4090](https://www.runpod.io/gpu-models/rtx-4090),
[RunPod pricing overview](https://hackceleration.com/labs/runpod-pricing),
[RTX 4090 prices in Canada](https://gpuprix.com/ca/gpus/geforce-rtx-4090). GPU and hardware
prices move a lot; the workstation figure assumes about C$5–6k for the card and C$2k for the rest.

## What the sponsor needs to decide

1. **Can client documents go to Google?** Operon already replaces emails and phone numbers before
   any model call (#170), but names, addresses and business details are still sent.
   - The **free tier is not an option** for real data: Google may use free-tier requests to improve
     its products. The paid tier does not.
   - A data-processing agreement and Google's paid-tier terms would need FA Systems' review.
2. **If yes:** use Gemini 3.5 Flash-Lite on the paid tier, with the cost limits from #222.
3. **If no:** keep `qwen2.5:14b` and run it on an on-demand rented GPU; buy hardware only if volume
   becomes high and steady.

## Limits of this spike

- 9 synthetic cases is a small sample; it shows big differences, not small ones.
- Free-tier availability (refusals, timeouts) is not what the paid tier would give.
- GPU times come from the Nov 2 US 3.3 run, not re-measured on a rented GPU.
- Cold start and the exact serverless price would need one real test before committing.
- Volumes are guesses until FA Systems gives an expected number of onboardings per month.

## How to reproduce

```bash
# Managed model (needs a Gemini API key from Google AI Studio)
AI_PROVIDER=gemini GEMINI_API_KEY=... GEMINI_MODEL=gemini-3.5-flash-lite \
  EVAL_DELAY_SECONDS=15 EVAL_RETRY_SECONDS=60 GEMINI_TIMEOUT_SECONDS=300 \
  PYTHONPATH=backend python scripts/evaluate_profile_flags.py > result.json
```

Raw results: `spike-221-gemini-3.5-flash-lite.json`, `spike-221-gemini-3.8-flash.json`,
`spike-221-gemini-4-hydrogen.json` (this folder), the M2 files `m2-qwen2.5-*.json` and
`m2-llama3.1-8b.json`. The `llama3.2:3b` result is in a #155 comment (Nov 4).
