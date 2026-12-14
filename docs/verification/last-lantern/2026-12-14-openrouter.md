# Last Lantern mixed-model verification

December 14, 2026 · [Play guide](../../LAST_LANTERN.md)

## Live outing

A fresh Docker installation with an empty provider list loaded the host's configured
DM, base and local models. From a 390-pixel Chromium window, the test checked all
seven defaults, selected a peer, applied the mixed preset and confirmed the peer
remained independent. A custom model selection survived a refresh of the data.
The test reset the selectors to their defaults, applied **Use six different models**,
prepared six players and started a guided outing. All model replies in this run
were live. No external player accounts were used.

The final director state recorded 91 feed entries, 73 moves and
0 attacks. All six players reached East Causeway, then returned to Last
Lantern Hearth after closing command 278. The session finished automatically.
The last two columns show command sequence numbers from the feed. The six final
coordinates and session sheet arrival records matched.

| Role | Selected OpenRouter model | Hosted choices | Local choices | Causeway | Inn |
| --- | --- | ---: | ---: | ---: | ---: |
| DM | `meta/muse-spark-1.3` | 3 | 0 | — | — |
| Nera | `deepseek/deepseek-v4-flash` | 3 | 3 | 171 | 360 |
| Torren | `z-ai/glm-5.3-flash` | 5 | 0 | 173 | 372 |
| Lark | `qwen/qwen3-30b-a3b-instruct-2507` | 5 | 0 | 200 | 394 |
| Serev | `nvidia/nemotron-3-nano-30b-a3b` | 5 | 0 | 210 | 391 |
| Cinder | `openai/gpt-oss-20b` | 4 | 0 | 158 | 366 |
| Vesper | `meta/muse-ember-1.1:free` | 5 | 0 | 149 | 357 |

Choice counts cover valid model responses. They exclude invalid responses and
automatic path steps. They cannot establish provider billing. Local choices used
Ollama with `gemma3:4b`. This guided outing tests route execution and session
closure. It does not establish how an unrestricted party would behave.

## Other checks

- Injected an HTTP 402 response on the hosted transport. The next decision used
  the real local model and returned usable dialogue. No OpenRouter key was attached
  to the local client. A unit test advanced the cooldown clock to check recovery.
- In a separate preliminary live run, two models failed to supply usable choices.
  The party finished with local recovery. The preset above uses revised variants.
- The no-model Chromium journey passed in 295.55 seconds with a pause, reload,
  resume, 91 feed entries, six visits and six verified arrivals after command 218.
- The fast gate passed 946 Python tests and 98 frontend tests, lint and build.
  Mypy checked 212 sources. All 12 identity, creation and player integration tests
  passed on isolated PostgreSQL and Redis. See [verification commands](../../TESTING.md#portable-last-lantern).
