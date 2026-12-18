# Backlog

## Done in v2 (December 2026)
- Daily games across NBA, NFL, Premier League and La Liga instead of one World Cup market
- Game matching across sources (normalized names, Jaro-Winkler, override seed, match quality report)
- Results from settled Polymarket markets, Brier score per source and league
- Scheduled refresh on GitHub Actions running the Dagster job; warehouse as a release asset
- Ask the data: human approved read-only NL to SQL, tests and an eval answer key
- README

## Next
- More snapshots close to kickoff (an extra run per evening slate) so both sources are compared nearer the start
- Calibration chart: when a source says 70 percent, does it happen 70 percent of the time?
- Divergence alerts: a game whose sources differ by more than N points, sent to Slack or Telegram
- AI written daily briefing from the gold tables, with every number checked against the data
- Polymarket price history (CLOB) to backfill pre-kickoff prices for older games
- More bookmaker regions and leagues if the Odds API quota allows

## Later
- Lead-lag: which source moves first after team news
- Streaming ingestion from Polymarket's WebSocket
- Dockerfile for local runs
