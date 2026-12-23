import { useState } from 'react'
import { formatNumber, useResource } from '../lib/api'
import type { Geography } from '../lib/types'

interface Change {
  origin_id: string
  destination_id: string
  origin_name: string
  destination_name: string
  previous_year: number
  absolute_change: number | null
  robust_score: number | null
  flagged: boolean
  explanation: string
}
interface Metric {
  mae: number
  rmse: number
}
interface Annual {
  forecast: number
  target_year: number
  history: {
    year: number
    actual: number
    prediction: number
    flagged: boolean
  }[]
  summary: {
    cutoff: number
    test_years: number[]
    metrics: Record<string, Metric>
    selected: { threshold: number }
  }
  source: string
}

function AnnualForecast({
  entities,
  initial,
}: {
  entities: Geography[]
  initial: string | null
}) {
  const { data: codes, error: catalogError } = useResource<string[]>('/api/v1/ml/economies')
  const names = new Map(entities.map((g) => [g.iso3, g.name]))
  const [code, setCode] = useState(
    () => entities.find((g) => g.id === initial)?.iso3 ?? '',
  )
  const { data, error, loading } = useResource<Annual>(
    code ? '/api/v1/ml/annual?iso3=' + code : null,
  )
  return (
    <>
      <h3>Annual net migration · World Bank</h3>
      <p>
        National estimates across all origins and destinations. Independent of
        corridor filters and the globe year.
      </p>
      <label className="analytics-field">
        Forecast economy
        <select value={code} onChange={(e) => setCode(e.target.value)}>
          <option value="">Choose an economy</option>
          {codes?.map((iso) => (
            <option key={iso} value={iso}>
              {names.get(iso) ?? iso}
            </option>
          ))}
        </select>
      </label>
      {catalogError && <p role="alert">{catalogError}</p>}
      {loading && <p role="status">Loading forecast…</p>}
      {error && <p role="alert">Annual estimate unavailable. {error}</p>}
      {data && (
        <>
          <p>
            <strong>
              {data.target_year} projection · {formatNumber(data.forecast)}{' '}
              people
            </strong>
          </p>
          <p>
            Historical XGBoost projection using data through {data.summary.cutoff}. Positive
            values indicate net immigration. No calibrated interval.
          </p>
          <details>
            <summary>Backtest and potential anomalies</summary>
            {data.history.map((row) => (
              <p key={row.year}>
                {row.year} · {formatNumber(row.actual)} observed vs{' '}
                {formatNumber(row.prediction)} predicted{' '}
                {row.flagged && <strong>Review</strong>}
              </p>
            ))}
            <p>
              Review if absolute error exceeds{' '}
              {formatNumber(Math.round(data.summary.selected.threshold))}{' '}
              people. This global threshold favors large economies.
            </p>
            <p>{data.summary.test_years[0]}–{data.summary.test_years.at(-1)} across economies · MAE / RMSE in people</p>
            {Object.entries(data.summary.metrics).map(([name, m]) => (
              <p key={name}>
                {name.replace('_', ' ')} · {formatNumber(Math.round(m.mae))} /{' '}
                {formatNumber(Math.round(m.rmse))}
              </p>
            ))}
            <a href={data.source}>World Bank WDI · Net migration</a>
          </details>
        </>
      )}
    </>
  )
}

export function Insights({
  params,
  entities,
  onRoute,
}: {
  params: URLSearchParams
  entities: Geography[]
  onRoute?: (from: string, to: string) => void
}) {
  return (
    <>
      {params.get('mode') === 'global' && (
        <AnnualForecast
          entities={entities}
          initial={params.get('destination_id') ?? params.get('origin_id')}
        />
      )}
      <CorridorChanges key={params.toString()} params={params} onRoute={onRoute} />
    </>
  )
}

function CorridorChanges({
  params,
  onRoute,
}: {
  params: URLSearchParams
  onRoute?: (from: string, to: string) => void
}) {
  const [flagged, setFlagged] = useState(false)
  const global = params.get('mode') === 'global'
  const [offset, setOffset] = useState(0)
  const { data, error, loading } = useResource<{
    score_threshold: number
    limit: number
    items: Change[]
    total: number
  }>(`/api/v1/ml/anomalies?${params}&only_flagged=${flagged}&offset=${offset}`)
  return (
    <>
      <h3>Corridor changes · {params.get('year')}</h3>
      {global ? (
        <>
          <p>
            Stock differences between snapshots.
            {data && ` Absolute modified z-scores above ${data.score_threshold} indicate changes for review.`}
          </p>
          <label>
            <input
              type="checkbox"
              checked={flagged}
              onChange={(e) => {
                setOffset(0)
                setFlagged(e.target.checked)
              }}
            />{' '}
            Flagged only
          </label>
        </>
      ) : (
        <p>US history is too short for forecasting or anomaly scores.</p>
      )}
      {loading && <p role="status">Loading changes…</p>}
      {error && (
        <p role="alert">{error} Check the offline diagnostics build.</p>
      )}
      {data && (
        <p>
          {data.total
            ? `Showing ${data.items.length} of ${formatNumber(data.total)} comparisons`
            : 'No matching comparisons.'}
        </p>
      )}
      {data && data.total > data.limit && (
        <div className="analytics-pagination">
          <button aria-label="Previous comparisons" disabled={!offset}
            onClick={() => setOffset(offset - data.limit)}>←</button>
          <span aria-live="polite">{offset + 1}–{offset + data.items.length} of {formatNumber(data.total)}</span>
          <button aria-label="Next comparisons" disabled={offset + data.limit >= data.total}
            onClick={() => setOffset(offset + data.limit)}>→</button>
        </div>
      )}
      {data?.items.map((row) => (
        <details key={row.origin_id + row.destination_id}>
          <summary>
            {row.origin_name} → {row.destination_name} ·{' '}
            {row.absolute_change === null
              ? 'Unavailable'
              : formatNumber(row.absolute_change)}{' '}
            {row.flagged && <strong>Review</strong>}
          </summary>
          <p>
            Since {row.previous_year} · {row.explanation}{' '}
            {row.robust_score !== null &&
              `Score ${row.robust_score.toFixed(2)}`}
          </p>
          <button onClick={() => onRoute?.(row.origin_id, row.destination_id)}>
            View corridor on globe
          </button>
        </details>
      ))}
    </>
  )
}

interface Answer {
  answer: string
  note: string
  rows: { label: string; value: number | null }[]
  sources: { name: string; source_url: string }[]
  engine: string
}

export function Assistant({ params }: { params: URLSearchParams }) {
  const [question, setQuestion] = useState('')
  const [history, setHistory] = useState<
    { question: string; result: Answer }[]
  >([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function ask() {
    setBusy(true)
    setError('')
    try {
      const response = await fetch('/api/v1/assistant', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, filters: Object.fromEntries(params) }),
        signal: AbortSignal.timeout(30000),
      })
      const result = await response.json()
      if (!response.ok)
        throw new Error(
          typeof result.detail === 'string'
            ? result.detail
            : 'Check your question and filters.',
        )
      setHistory([{ question, result }, ...history].slice(0, 10))
      setQuestion('')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Assistant unavailable.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <h3>Ask about this selection</h3>
      <p>
        Set places and dates on the globe. Ask about top corridors, origins,
        destinations, trends or ACS net migration.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void ask()
        }}
      >
        <label className="analytics-field">
          Migration question
          <input
            required
            minLength={3}
            maxLength={300}
            value={question}
            disabled={busy}
            placeholder="Which destinations received the most?"
            onChange={(e) => setQuestion(e.target.value)}
          />
        </label>
        <button disabled={busy}>{busy ? 'Analyzing…' : 'Ask question'}</button>
      </form>
      {error && <p role="alert">{error}</p>}
      <div aria-live="polite">
        {history.map(({ question, result }, index) => (
          <article key={index}>
            <h3>{question}</h3>
            <p>{result.answer}</p>
            <details>
              <summary>Evidence · {result.engine}</summary>
              {result.rows.map((row) => (
                <p key={row.label}>
                  {row.label} ·{' '}
                  {row.value === null ? 'Unavailable' : formatNumber(row.value)}
                </p>
              ))}
              <p>{result.note}</p>
              {result.sources.map((s) => (
                <p key={s.name}>
                  <a href={s.source_url}>{s.name}</a>
                </p>
              ))}
            </details>
          </article>
        ))}
      </div>
    </>
  )
}
