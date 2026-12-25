import { useEffect, useState } from "react";
import { ArrowLeft, CalendarDays, MapPin, Search, Trophy } from "lucide-react";
import { api } from "../services/api";

type HistoricalMatch = {
  match_id: string;
  date: string;
  season: string | number;
  teams: string[];
  venue: string;
  city: string;
  winner: string | null;
};

type MatchDetails = {
  match_id: string;
  info: {
    season: string | number;
    teams?: string[];
    venue: string;
    city: string;
    outcome?: { winner?: string };
    player_of_match?: string[];
    toss?: { winner?: string; decision?: string };
  };
};

type Delivery = {
  actual_delivery: string;
  batter: string;
  bowler: string;
  runs: { batter: number; extras: number; total: number };
  wickets?: { kind: string; player_out: string }[];
};

type Scorecard = {
  match_id: string;
  scorecards: {
    team: string;
    total_deliveries: number;
    deliveries: Delivery[];
  }[];
};

type MatchResponse = {
  total: number;
  matches: HistoricalMatch[];
};

export default function HistoricalMatches() {
  const [matches, setMatches] = useState<HistoricalMatch[]>([]);
  const [team, setTeam] = useState("");
  const [season, setSeason] = useState("");
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [details, setDetails] = useState<MatchDetails | null>(null);
  const [scorecard, setScorecard] = useState<Scorecard | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");

    const params = new URLSearchParams({ limit: "50", offset: "0" });
    if (team.trim()) params.set("team", team.trim());
    if (season.trim()) params.set("season", season.trim());

    api<MatchResponse>(`/api/historical/matches?${params.toString()}`)
      .then((result) => {
        if (cancelled) return;
        setMatches(result.matches ?? []);
        setTotal(result.total ?? 0);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load historical matches.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => { cancelled = true; };
  }, [team, season, reloadKey]);

  const openMatch = async (id: string) => {
    setSelected(id);
    setDetails(null);
    setScorecard(null);
    setDetailError("");
    setDetailLoading(true);

    try {
      const [matchInfo, card] = await Promise.all([
        api<MatchDetails>(`/api/historical/matches/${id}`),
        api<Scorecard>(`/api/historical/matches/${id}/scorecard`)
      ]);
      setDetails(matchInfo);
      setScorecard(card);
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "Could not load scorecard.");
    } finally {
      setDetailLoading(false);
    }
  };

  if (selected) {
    return (
      <section className="historical-page">
        <button className="historical-back" onClick={() => setSelected(null)}>
          <ArrowLeft size={16} /> Back to matches
        </button>

        {detailLoading && <div className="card historical-state">Loading match details and scorecard...</div>}
        {detailError && (
          <div className="card historical-state historical-error" role="alert">
            <p>{detailError}</p>
            <button className="historical-back" onClick={() => void openMatch(selected)}>
              Retry scorecard
            </button>
          </div>
        )}

        {details && scorecard && (
          <>
            <div className="page-heading historical-heading">
              <div>
                <p className="eyebrow">HISTORICAL IPL · {details.info.season}</p>
                <h1>{details.info.teams?.join(" vs ") || matches.find(m => m.match_id === selected)?.teams.join(" vs ")}</h1>
              </div>
            </div>

            <div className="card historical-detail-card">
              <div className="historical-meta">
                <span><CalendarDays size={15} /> {matches.find(m => m.match_id === selected)?.date}</span>
                <span><MapPin size={15} /> {details.info.venue}</span>
              </div>
              <h2><Trophy size={18} /> {details.info.outcome?.winner || "Result unavailable"} won</h2>
              {details.info.player_of_match?.length ? (
                <p>Player of the Match: <strong>{details.info.player_of_match.join(", ")}</strong></p>
              ) : null}
              {details.info.toss && (
                <p>Toss: {details.info.toss.winner} won and chose to {details.info.toss.decision}</p>
              )}
            </div>

            {scorecard.scorecards.map((innings, index) => (
              <section className="card historical-innings" key={`${innings.team}-${index}`}>
                <div className="section-title">
                  <div>
                    <h2>{index + 1}{index === 0 ? "st" : "nd"} Innings · {innings.team}</h2>
                    <p>{innings.total_deliveries} recorded deliveries</p>
                  </div>
                </div>

                <div className="historical-table-wrap">
                  <table className="historical-table">
                    <thead>
                      <tr>
                        <th>Over</th>
                        <th>Batter</th>
                        <th>Bowler</th>
                        <th>Runs</th>
                        <th>Extras</th>
                        <th>Total</th>
                        <th>Wicket</th>
                      </tr>
                    </thead>
                    <tbody>
                      {innings.deliveries.map((ball, ballIndex) => (
                        <tr key={`${ball.actual_delivery}-${ballIndex}`}>
                          <td>{ball.actual_delivery}</td>
                          <td>{ball.batter}</td>
                          <td>{ball.bowler}</td>
                          <td>{ball.runs?.batter ?? 0}</td>
                          <td>{ball.runs?.extras ?? 0}</td>
                          <td><strong>{ball.runs?.total ?? 0}</strong></td>
                          <td>{ball.wickets?.map(w => `${w.player_out} (${w.kind})`).join(", ") || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            ))}
          </>
        )}
      </section>
    );
  }

  return (
    <section className="historical-page">
      <div className="page-heading">
        <div>
          <p className="eyebrow">CRICKET ARCHIVE</p>
          <h1>Historical Matches</h1>
          <p className="historical-subtitle">Explore real IPL match history, results and ball-by-ball scorecards.</p>
        </div>
      </div>

      <div className="card historical-filters">
        <label>
          <span>Search team</span>
          <div className="historical-input">
            <Search size={16} />
            <input value={team} onChange={e => setTeam(e.target.value)} placeholder="e.g. Mumbai" />
          </div>
        </label>
        <label>
          <span>Season</span>
          <input value={season} onChange={e => setSeason(e.target.value)} placeholder="e.g. 2025" />
        </label>
        <button className="historical-clear" onClick={() => { setTeam(""); setSeason(""); }}>
          Clear filters
        </button>
      </div>

      <div className="historical-results-heading">
        <div>
          <h2>IPL match archive</h2>
          <p>{total.toLocaleString()} matching matches · Showing up to 50</p>
        </div>
      </div>

      {loading && <div className="card historical-state">Loading historical matches...</div>}
      {error && (
        <div className="card historical-state historical-error" role="alert">
          <p>{error}</p>
          <button className="historical-back" onClick={() => setReloadKey((key) => key + 1)}>
            Retry matches
          </button>
        </div>
      )}
      {!loading && !error && matches.length === 0 && (
        <div className="card historical-state">No matches found. Try another team or season.</div>
      )}

      <div className="historical-list">
        {matches.map(match => (
          <article className="card historical-match" key={match.match_id}>
            <div className="historical-match-top">
              <span className="historical-season">IPL {match.season}</span>
              <span>{match.date}</span>
            </div>
            <h3>{match.teams.join(" vs ")}</h3>
            <p className="historical-venue"><MapPin size={14} /> {match.venue || match.city}</p>
            <div className="historical-match-bottom">
              <span className="historical-winner">
                <Trophy size={14} /> {match.winner ? `${match.winner} won` : "Result unavailable"}
              </span>
              <button onClick={() => openMatch(match.match_id)}>View scorecard <span>→</span></button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}

