# gpt-researcher-cloro

[cloro](https://cloro.dev/?utm_source=gpt-researcher-cloro&utm_medium=byok) retrievers for
[GPT Researcher](https://github.com/assafelovic/gpt-researcher). The package adds five retrievers:

| `RETRIEVER` | cloro endpoint | Returns | Credits per search |
|---|---|---|--:|
| `cloro` | `POST /v1/monitor/google` | Google organic results (about 10 links per search) | 5 |
| `cloro_bing` | `POST /v1/monitor/bing` | Bing organic results (one page per search) | 5 |
| `cloro_aimode` | `POST /v1/monitor/aimode` | The Google AI Mode answer, then the sources it cites | 6 |
| `cloro_bing_aimode` | `POST /v1/monitor/bing/aimode` | The Bing AI Mode answer, then the sources it cites | 6 |
| `cloro_meta_ai` | `POST /v1/monitor/meta-ai` | The Meta AI answer, then the sources it cites | 6 |

GPT Researcher (0.16.1 or later) finds the retrievers through the `gpt_researcher.retrievers`
entry point. You do not change GPT Researcher.

## Setup

1. Get an API key at [dashboard.cloro.dev](https://dashboard.cloro.dev/api-keys?utm_source=gpt-researcher-cloro&utm_medium=byok).
   The free plan includes up to 3,000 credits a month.
2. Install the package in the same Python environment as GPT Researcher:

```bash
pip install gpt-researcher-cloro
export CLORO_API_KEY="your-cloro-key"
export RETRIEVER=cloro            # or cloro_bing, cloro_aimode, cloro_bing_aimode, cloro_meta_ai, or cloro,cloro_aimode
```

You can combine the retrievers with built-in retrievers, for example `RETRIEVER=cloro_aimode,arxiv`.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `CLORO_API_KEY` | unset | Required. Sent as `Authorization: Bearer <key>`. |
| `CLORO_COUNTRY` | `US` | ISO 3166-1 alpha-2 country code for the engine location. Bing and Bing AI Mode accept all countries except CN, KR and RU. Meta AI accepts all countries except CN and RU. |
| `CLORO_INCLUDE_ADS` | `false` | Set it to `true` to add the ads on the page to the results of `cloro` and `cloro_bing`. The ads cost no more credits. |

## Behaviour

`cloro`:

- Each result is `{"title", "href", "body"}`. `body` is the Google snippet, cut to 500 characters.
  The retriever sets `requires_scraping = True`, so GPT Researcher scrapes each page.
- The retriever returns the organic results, and not the AI Overview. To add the ads, set `CLORO_INCLUDE_ADS=true`.
- One search returns one page of Google results. `MAX_SEARCH_RESULTS_PER_QUERY` above 10 gives no more results.
- With `query_domains`, the query gets `site:` filters joined with `OR`.
- Results with an empty link or a Google redirect (`google.com/goto`) link are skipped.

`cloro_bing`:

- The same result shape as `cloro`, with Bing organic results. `body` is the Bing snippet.
  The retriever sets `requires_scraping = True`, so GPT Researcher scrapes each page.
- The retriever returns the organic results, and not the AI Overview. To add the ads, set `CLORO_INCLUDE_ADS=true`.
- One search returns one page of Bing results. `CLORO_COUNTRY` sets the Bing market.
- With `query_domains`, the query gets `site:` filters joined with `OR`.
- Bing puts the query in the page URL, so the limit is 3,500 characters after URL encoding. Non-Latin
  scripts get fewer characters. cloro rejects a longer query with a `400` error, and the retriever
  gives `[]`.

`cloro` and `cloro_bing` with `CLORO_INCLUDE_ADS=true`:

- When the page has ads, one more result comes after the organic results. Its `raw_content` lists all ads, and
  each ad starts with `Google ad` or `Bing ad`. `source` is `google_ad` or `bing_ad`, and `href` is the URL of
  the results page. `max_results` does not count this result.
- GPT Researcher uses this text without a scrape. It does not open the ad URLs, because that is a click on the ad.
- The retriever sets `requires_scraping = False` so that GPT Researcher keeps the text. GPT Researcher still
  scrapes each organic result.

`cloro_aimode`:

- The first result is the AI Mode answer (Markdown) under `raw_content`. GPT Researcher uses this text
  without a scrape. Its `href` is the Google AI Mode URL for the query
  (`https://www.google.com/search?udm=50&q=...`), so the report cites it as Google AI Mode.
- The next results are the sources that the answer cites. They have no `raw_content`, so GPT Researcher
  scrapes them. The retriever sets `requires_scraping = False` for this reason.
- `max_results` counts the answer and the sources together.
- `query_domains` is accepted but not applied.
- An AI Mode answer can take 15 seconds or more. The request timeout is 180 seconds.

`cloro_bing_aimode`:

- The same result shape as `cloro_aimode`. The first result is the Bing AI Mode answer (Markdown) under
  `raw_content`. Its `href` is the Bing AI Mode URL for the query
  (`https://www.bing.com/copilotsearch?q=...`). The next results are the sources that the answer cites.
- Bing puts the prompt in the page URL, so the limit is 3,500 characters after URL encoding. Non-Latin
  scripts get fewer characters. cloro rejects a longer prompt with a `400` error, and the retriever
  gives `[]`. GPT Researcher sub-queries are short, so this limit applies only to a very long query.
- The request timeout is 180 seconds.

`cloro_meta_ai`:

- The same result shape as `cloro_aimode`. The first result is the Meta AI answer (Markdown) under
  `raw_content`. Its `href` is the Meta AI URL for the query (`https://www.meta.ai/?q=...`). The next
  results are the sources that Meta AI found for the answer.
- The prompt can have a maximum of 10,000 characters.
- Meta AI gives no answer to some "best X" product prompts. cloro returns an error for those prompts,
  and the retriever gives `[]`. A retry does not help.
- The request timeout is 180 seconds.

All retrievers:

- Each search is one cloro request. With the default `MAX_ITERATIONS=3`, a `research_report` makes
  5 searches per retriever (1 initial search, 3 sub-queries and the original query). That is 25 credits
  with `cloro` or `cloro_bing`, and 30 credits with `cloro_aimode`, `cloro_bing_aimode` or `cloro_meta_ai`. Other report types can make more searches.
- A missing key, a network error, an HTTP error (for example `INSUFFICIENT_CREDITS`) or a response that
  cannot be read is logged and gives `[]`. One failed provider does not stop a research run.

## Development

```bash
uv sync
uv run pytest
uv run ruff check .
uv build
```

The tests replace `requests.post` with a stub and do not call the cloro API.

## License

MIT
