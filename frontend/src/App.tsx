
import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, ArrowDown, ArrowRight, ArrowUpRight, Bell, Bot, CalendarDays, Check,
  ChevronDown, CircleHelp, Clock3, Crown, Eye, EyeOff, Flame, Home, LockKeyhole, LogIn,
  MessageCircle, Radio, Send, ShieldCheck, Sparkles, Trophy,
  UserRound, Users, X,
} from "lucide-react";

import { api, getToken, messageOf, unwrapList } from "./services/api";
import { LiveEvent, useWebSocket } from "./hooks/useWebSocket";
import HistoricalMatches from "./pages/HistoricalMatches";

type Data = Record<string, unknown>;
type View = "live" | "predictions" | "leaderboard" | "chat" | "historical" | "ai";
type MatchData = Data & {
  id?: string;
  match_id?: string;
  matchId?: string;
};

const text = (value: unknown, fallback = ""): string => {
  if (value === null || value === undefined || value === "") {
    return fallback;
  }
  return String(value);
};

const number = (value: unknown, fallback = 0): number => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
};

const field = (
  item: Data | undefined,
  ...keys: string[]
): unknown => {
  if (!item) return undefined;

  for (const key of keys) {
    if (item[key] !== undefined && item[key] !== null) {
      return item[key];
    }
  }

  return undefined;
};

const matchIdOf = (match: MatchData): string => {
  return text(field(match, "id", "match_id", "matchId"), "demo");
};

const errorText = (error: unknown) => messageOf(error);

const formatOvers = (value: unknown): string => {
  if (typeof value === "string" && value.includes(".")) {
    return value;
  }

  if (typeof value === "number") {
    return String(value);
  }

  return "0.0";
};

// Fetch all ball pages instead of only the first 500.
async function fetchAllBalls(matchId: string): Promise<Data[]> {
  const allBalls: Data[] = [];
  let since = 0;

  for (let page = 0; page < 100; page++) {
    const response = await api<Data>(
      `/api/matches/${encodeURIComponent(matchId)}/balls?since=${since}&limit=500`
    );

    const batch = unwrapList<Data>(response, "balls");

    if (batch.length === 0) {
      break;
    }

    allBalls.push(...batch);

    const lastBall = batch[batch.length - 1];
    const nextSequence = number(
      field(response, "nextSeq"),
      number(field(lastBall, "seq", "sequence"), since)
    );

    if (nextSequence <= since || batch.length < 500) {
      break;
    }

    since = nextSequence;
  }

  return allBalls.sort(
    (a, b) =>
      number(field(a, "seq", "sequence")) -
      number(field(b, "seq", "sequence"))
  );
}

function App() {
  const [view, setView] = useState<View>("live");

  const [match, setMatch] = useState<MatchData | null>(null);
  const [matchOptions, setMatchOptions] = useState<MatchData[]>([]);
  const [selectedMatchId, setSelectedMatchId] = useState("");
  const [balls, setBalls] = useState<Data[]>([]);
  const [leaders, setLeaders] = useState<Data[]>([]);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [leadersError, setLeadersError] = useState("");

  const [reloadKey, setReloadKey] = useState(0);

  const [token, setToken] = useState(getToken());
  const [profile, setProfile] = useState<Data | null>(null);

  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "signup">("login");

  const [notice, setNotice] = useState("");

  const [chatText, setChatText] = useState("");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [askError, setAskError] = useState("");

  const [asking, setAsking] = useState(false);
  const [sendingChat, setSendingChat] = useState(false);

  const [prediction, setPrediction] = useState("");
  const [predictionState, setPredictionState] = useState("");
  const [submittingPrediction, setSubmittingPrediction] = useState(false);

  const [chatMessages, setChatMessages] = useState<Data[]>([]);
  const notifiedWickets = useRef(new Set<number>());
  const [celebration, setCelebration] = useState<"FOUR" | "SIX" | "WICKET" | null>(null);
  const [winnerCelebration, setWinnerCelebration] = useState("");
  const [countdown, setCountdown] = useState("");

  const matchId = match ? matchIdOf(match) : null;

  const initialSequence = useMemo(() => {
    return balls.reduce(
      (max, ball) =>
        Math.max(max, number(field(ball, "seq", "sequence"))),
      0
    );
  }, [balls]);

  // WebSocket live event handler.
  const onLiveEvent = useCallback(
    (event: LiveEvent) => {
      if (event.type === "ball") {
        const payload = (
          event.ball && typeof event.ball === "object"
            ? {
                ...event,
                ...(event.ball as Data),
                seq: event.seq,
              }
            : event
        ) as Data;
        const seq = number(field(payload, "seq", "sequence"));
        const batterRuns = number(field(payload, "batter_runs", "runs"));
        const isWicket = Boolean(field(payload, "wicket"));
        if (batterRuns === 4 || batterRuns === 6 || isWicket) {
          const moment = isWicket ? "WICKET" : batterRuns === 6 ? "SIX" : "FOUR";
          setCelebration(moment);
          window.setTimeout(() => setCelebration(null), moment === "SIX" ? 2600 : 2100);
        }
        if (
          isWicket &&
          "Notification" in window &&
          Notification.permission === "granted" &&
          !notifiedWickets.current.has(seq)
        ) {
          notifiedWickets.current.add(seq);
          new Notification("Wicket!", {
            body: "A wicket has fallen in the live match.",
          });
        }

        setBalls((current) => {
          if (
            current.some(
              (ball) => number(field(ball, "seq", "sequence")) === seq
            )
          ) {
            return current;
          }

          return [...current, payload].sort(
            (a, b) =>
              number(field(a, "seq", "sequence")) -
              number(field(b, "seq", "sequence"))
          );
        });

        // Refresh scoreboard after every new delivery.
        if (matchId) {
          void api<unknown>("/api/matches")
            .then((response) => {
              const matches = unwrapList<MatchData>(response, "matches");

              const updated = matches.find(
                (item) => matchIdOf(item) === matchId
              );

              if (updated) {
                setMatch(updated);
              }
            })
            .catch(() => {
              // Keep the previous scoreboard if refresh fails.
            });
        }
      } else if (event.type === "commentary") {
        const seq = number(field(event, "seq"));
        setBalls((current) =>
          current.map((ball) =>
            number(field(ball, "seq", "sequence")) === seq
              ? { ...ball, commentary: event.commentary }
              : ball
          )
        );
      } else if (event.type === "chat") {
        const payload = (
          event.message && typeof event.message === "object"
            ? event.message
            : event
        ) as Data;

        setChatMessages((current) => {
          const chatId = field(payload, "chatId", "id");
          if (chatId !== undefined && current.some(
            (message) => field(message, "chatId", "id") === chatId
          )) {
            return current;
          }
          return [...current.slice(-49), payload];
        });
      } else if (event.type === "match" || event.type === "score") {
        const updated = (
          event.match && typeof event.match === "object"
            ? event.match
            : event
        ) as MatchData;

        setMatch((current) =>
          current ? { ...current, ...updated } : updated
        );
      } else if (event.type === "match_completed") {
        const winner = text(field(event, "winner"));
        setWinnerCelebration(winner);
        setMatch((current) =>
          current ? {
            ...current,
            status: "completed",
            winner,
            starts_at: field(event, "starts_at"),
          } : current
        );
        window.setTimeout(() => setWinnerCelebration(""), 5000);
      }
    },
    [matchId]
  );

  const connection = useWebSocket(
    loading ? null : matchId,
    initialSequence,
    onLiveEvent
  );

  useEffect(() => {
    if (!token) {
      setProfile(null);
      return;
    }

    let cancelled = false;
    api<Data>("/api/auth/me")
      .then((response) => {
        if (!cancelled) {
          setProfile(
            response.user && typeof response.user === "object"
              ? response.user as Data
              : null
          );
        }
      })
      .catch(() => {
        if (!cancelled) setProfile(null);
      });

    return () => {
      cancelled = true;
    };
  }, [token]);

  // Initial match, balls and leaderboard loading.
  useEffect(() => {
    let cancelled = false;

    setLoading(true);
    setLoadError("");
    setLeadersError("");

    api<unknown>("/api/matches")
      .then(async (response) => {
        const matches = unwrapList<MatchData>(response, "matches");

        const selected =
          matches.find((item) => matchIdOf(item) === selectedMatchId) ??
          matches.find((item) => text(field(item, "status")).toLowerCase() === "live") ??
          matches.find((item) => matchIdOf(item) === "demo") ??
          matches[0];

        if (!selected) {
          throw new Error("No match is available right now.");
        }

        if (!cancelled) {
          setMatchOptions(matches);
          setSelectedMatchId(matchIdOf(selected));
          setMatch(selected);
          setBalls([]);
          setLeaders([]);
          setChatMessages([]);
        }

        const results = await Promise.allSettled([
          fetchAllBalls(matchIdOf(selected)),
          api<unknown>(
            `/api/matches/${encodeURIComponent(
              matchIdOf(selected)
            )}/leaderboard`
          ),
          api<unknown>(
            `/api/matches/${encodeURIComponent(
              matchIdOf(selected)
            )}/chat?limit=50`
          ),
        ]);

        if (cancelled) return;

        const [ballResult, leaderResult, chatResult] = results;

        if (ballResult.status === "fulfilled") {
          setBalls(ballResult.value);
        } else {
          setLoadError(errorText(ballResult.reason));
        }

        if (leaderResult.status === "fulfilled") {
          setLeaders(
            unwrapList<Data>(leaderResult.value, "leaderboard")
          );
          setLeadersError("");
        } else {
          setLeadersError(errorText(leaderResult.reason));
        }

        if (chatResult.status === "fulfilled") {
          setChatMessages(unwrapList<Data>(chatResult.value, "messages"));
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setLoadError(errorText(error));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  // Actual backend response fields.
  const homeTeam = text(
    field(match ?? undefined, "team_a"),
    "Home"
  );

  const awayTeam = text(
    field(match ?? undefined, "team_b"),
    "Away"
  );

  const homeScore = field(match ?? undefined, "score");

  const liveStatus = text(
    field(match ?? undefined, "status"),
    "LIVE"
  ).toUpperCase();

  const latest = balls.length > 0
    ? balls[balls.length - 1]
    : undefined;

  const innings = number(
    field(match ?? undefined, "innings"),
    1
  );

  const latestInningsBall = [...balls]
    .reverse()
    .find((ball) => number(field(ball, "innings"), 1) === innings);
  const targetOver = latestInningsBall
    ? number(field(latestInningsBall, "over_index"), 0) + 2
    : 1;

  const predictionOpen =
    liveStatus === "LIVE" || liveStatus === "IN_PROGRESS";

  useEffect(() => {
    const startsAt = text(field(match ?? undefined, "starts_at"));
    if (!startsAt) {
      setCountdown("");
      return;
    }

    const updateCountdown = () => {
      const remaining = new Date(startsAt).getTime() - Date.now();
      if (remaining <= 0) {
        setCountdown("Starting now");
        return;
      }
      const hours = Math.floor(remaining / 3600000);
      const minutes = Math.floor((remaining % 3600000) / 60000);
      const seconds = Math.floor((remaining % 60000) / 1000);
      setCountdown(
        `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`
      );
    };

    updateCountdown();
    const timer = window.setInterval(updateCountdown, 1000);
    return () => window.clearInterval(timer);
  }, [match]);

  // Keep match status in sync with the server scheduler. When the four-hour
  // window ends, automatically move from the completed match to the newly-live one.
  useEffect(() => {
    if (loading || !match) return;
    let active = true;
    const refreshMatches = async () => {
      try {
        const response = await api<unknown>("/api/matches");
        if (!active) return;
        const matches = unwrapList<MatchData>(response, "matches");
        setMatchOptions(matches);
        const currentId = matchIdOf(match);
        const current = matches.find((item) => matchIdOf(item) === currentId);
        if (current) setMatch(current);
        const currentStatus = text(field(current ?? match, "status")).toLowerCase();
        if (currentStatus === "completed" || currentStatus === "upcoming") {
          const nextLive = matches.find((item) =>
            text(field(item, "status")).toLowerCase() === "live" &&
            matchIdOf(item) !== currentId
          );
          if (nextLive) {
            setSelectedMatchId(matchIdOf(nextLive));
            setReloadKey((key) => key + 1);
          }
        }
      } catch {
        // Preserve the last good score and retry on the next poll.
      }
    };
    const timer = window.setInterval(() => void refreshMatches(), 4000);
    void refreshMatches();
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [loading, match?.id]);

  // Submit prediction.
  const submitPrediction = async () => {
    if (!prediction) return;

    setSubmittingPrediction(true);
    setPredictionState("");

    try {
      await api(
        `/api/matches/${encodeURIComponent(
          matchId ?? "demo"
        )}/predictions`,
        {
          method: "POST",
          body: JSON.stringify({
            innings,
            over: targetOver,
            bucket: prediction,
          }),
        }
      );

      setPredictionState(
        `Locked in for over ${targetOver}. Good luck!`
      );

      setPrediction("");

      const result = await api<unknown>(
        `/api/matches/${encodeURIComponent(
          matchId ?? "demo"
        )}/leaderboard`
      );

      setLeaders(
        unwrapList<Data>(result, "leaderboard")
      );
    } catch (error) {
      setPredictionState(errorText(error));
    } finally {
      setSubmittingPrediction(false);
    }
  };

  // Send fan chat message.
  const sendChat = async (event: FormEvent) => {
    event.preventDefault();

    const trimmed = chatText.trim();

    if (!trimmed) return;

    if (!getToken()) {
      openAuth();
      return;
    }

    setSendingChat(true);

    try {
      const sent = await api<Data>(
        `/api/matches/${encodeURIComponent(
          matchId ?? "demo"
        )}/chat`,
        {
          method: "POST",
          body: JSON.stringify({ text: trimmed }),
        }
      );

      const message = (
        sent.message && typeof sent.message === "object"
          ? sent.message
          : sent
      ) as Data;
      setChatMessages((current) => {
        const chatId = field(message, "chatId", "id");
        if (chatId !== undefined && current.some(
          (existing) => field(existing, "chatId", "id") === chatId
        )) {
          return current;
        }
        return [...current.slice(-49), message];
      });

      setChatText("");
    } catch (error) {
      setNotice(errorText(error));
      window.setTimeout(() => setNotice(""), 4500);
    } finally {
      setSendingChat(false);
    }
  };

  // Ask match.
  const askMatch = async (event: FormEvent) => {
    event.preventDefault();

    if (!question.trim()) return;

    setAsking(true);
    setAskError("");
    setAnswer("");

    try {
      const result = await api<Data>(
        `/api/matches/${encodeURIComponent(
          matchId ?? "demo"
        )}/ask`,
        {
          method: "POST",
          body: JSON.stringify({
            question: question.trim(),
          }),
        }
      );

      setAnswer(
        text(
          field(result, "answer", "response", "message"),
          "No answer was returned."
        )
      );
    } catch (error) {
      setAskError(errorText(error));
    } finally {
      setAsking(false);
    }
  };

  function openAuth(mode: "login" | "signup" = "login") {
    setAuthMode(mode);
    setAuthOpen(true);
  }

  const signOut = () => {
    localStorage.removeItem("krikbuzz_token");
    setToken(null);
    setProfile(null);

    setNotice("You've been signed out.");

    window.setTimeout(() => setNotice(""), 3000);
  };

  const enableNotifications = async () => {
    if (!("Notification" in window)) {
      setNotice("This browser does not support notifications.");
    } else if (Notification.permission === "denied") {
      setNotice("Notifications are blocked in your browser settings.");
    } else {
      try {
        const permission = await Notification.requestPermission();
        setNotice(
          permission === "granted"
            ? "Wicket notifications are enabled."
            : "Notification permission was not granted."
        );
      } catch {
        setNotice("Could not request notification permission.");
      }
    }
    window.setTimeout(() => setNotice(""), 3500);
  };

  const shareMatch = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setNotice("Match link copied to clipboard.");
    } catch {
      setNotice("Could not copy the match link. Check browser clipboard permissions.");
    }
    window.setTimeout(() => setNotice(""), 3500);
  };

  if (!token) {
    return (
      <AuthDialog
        mode={authMode}
        onMode={setAuthMode}
        onClose={() => undefined}
        onAuthenticated={(authToken) => {
          setToken(authToken);
          setAuthOpen(false);
        }}
        canClose={false}
      />
    );
  }

  return (
    <div className="app-shell">
      {celebration && (
        <div
          className={`boundary-celebration ${celebration.toLowerCase()}`}
          role="status"
          aria-live="assertive"
          aria-label={`${celebration} celebration`}
        >
          <span className="celebration-burst" aria-hidden="true" />
          <strong>{celebration}</strong>
        </div>
      )}
      {winnerCelebration && (
        <div className="winner-celebration" role="status" aria-live="assertive">
          <span className="winner-burst" aria-hidden="true" />
          <p>MATCH COMPLETED</p>
          <strong>{winnerCelebration} won</strong>
        </div>
      )}
      <a className="skip-link" href="#main-content">
        Skip to match centre
      </a>

      <aside className="sidebar">
        <a
          className="brand"
          href="#"
          onClick={(event) => {
            event.preventDefault();
            setView("live");
          }}
        >
          <span className="brand-mark">
            <Activity size={21} strokeWidth={2.8} />
          </span>

          <span>
            krik<span className="brand-accent">buzz</span>
            <small>LIVE MATCH CENTRE</small>
          </span>
        </a>

        <div className="nav-caption">MATCH CENTRE</div>

        <nav className="side-nav" aria-label="Main navigation">
          <NavButton
            active={view === "live"}
            icon={<Radio size={18} />}
            label="Live"
            onClick={() => setView("live")}
          />

          <NavButton
            active={view === "predictions"}
            icon={<Sparkles size={18} />}
            label="Predict"
            onClick={() => setView("predictions")}
          />

          <NavButton
            active={view === "leaderboard"}
            icon={<Trophy size={18} />}
            label="Ranks"
            onClick={() => setView("leaderboard")}
          />

          <NavButton
            active={view === "chat"}
            icon={<MessageCircle size={18} />}
            label="Fan Zone"
            onClick={() => setView("chat")}
          />

          <NavButton
            active={view === "historical"}
            icon={<CalendarDays size={18} />}
            label="Matches"
            onClick={() => setView("historical")}
          />

          <NavButton
            active={view === "ai"}
            icon={<Bot size={18} />}
            label="Ask Match AI"
            onClick={() => setView("ai")}
          />
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-live-card">
            <div className="live-card-kicker">
              <span className="pulse-dot" />
              {Boolean(field(match ?? undefined, "is_simulated"))
                ? "SIMULATED FEED"
                : liveStatus === "COMPLETED"
                  ? "RECENT MATCH"
                  : liveStatus}
            </div>

            <strong>
              {homeTeam} <span>vs</span> {awayTeam}
            </strong>

            <p>
              {text(
                field(match ?? undefined, "venue"),
                "Live match"
              )}
            </p>

            <button
              type="button"
              onClick={() => setView("live")}
            >
              Go to match <ArrowRight size={14} />
            </button>
          </div>

          <div className="sidebar-user">
            <span className="avatar avatar-small">
              {token
                ? text(profile?.name, "F").slice(0, 1).toUpperCase()
                : <UserRound size={15} />}
            </span>

            <span className="user-copy">
              <strong>
                {token ? text(profile?.name, "Fan account") : "Guest fan"}
              </strong>

              <small>
                {token ? text(profile?.role, "Signed in") : "Join the conversation"}
              </small>
            </span>

            <button
              className="icon-button"
              aria-label={token ? "Sign out" : "Open account menu"}
              onClick={
                token
                  ? signOut
                  : () => openAuth()
              }
            >
              {token ? (
                <LogIn size={17} />
              ) : (
                <ChevronDown size={17} />
              )}
            </button>
          </div>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>Krikbuzz</span>
            <span className="crumb-slash">/</span>
            <strong>
              {{
                live: "Live",
                predictions: "Predict",
                leaderboard: "Ranks",
                chat: "Fan Zone",
                historical: "Matches",
                ai: "Ask Match AI",
              }[view]}
            </strong>
          </div>

          <div className="topbar-actions">
            {matchOptions.length > 1 && view !== "historical" && (
              <label className="match-select-label">
                <span className="sr-only">Select match</span>
                <select
                  className="match-select"
                  aria-label="Select match"
                  value={selectedMatchId}
                  onChange={(event) => {
                    setSelectedMatchId(event.target.value);
                    setReloadKey((key) => key + 1);
                  }}
                >
                  {matchOptions.map((option) => (
                    <option key={matchIdOf(option)} value={matchIdOf(option)}>
                      {text(field(option, "team_a"), "Team A")} vs{" "}
                      {text(field(option, "team_b"), "Team B")}
                    </option>
                  ))}
                </select>
                <ChevronDown size={14} aria-hidden="true" />
              </label>
            )}

            <div
              className={`connection-pill ${
                connection === "live" ? "connected" : ""
              }`}
              role="status"
              aria-live="polite"
            >
              <span className="pulse-dot" />

              {connection === "live"
                ? "Live updates"
                : connection === "reconnecting"
                  ? "Reconnecting"
                  : connection === "offline"
                    ? "Offline"
                    : "Connecting"}
            </div>

            <button
              className="notification-button"
              aria-label="Enable wicket notifications"
              onClick={() => void enableNotifications()}
            >
              <Bell size={18} />
            </button>

            {token ? (
              <button
                className="profile-button"
                onClick={signOut}
                aria-label="Sign out"
              >
                <span className="avatar avatar-small">
                  {text(profile?.name, "F").slice(0, 1).toUpperCase()}
                </span>
              </button>
            ) : (
              <button
                className="sign-in-button"
                onClick={() => openAuth()}
              >
                <LogIn size={16} />
                <span>Sign in</span>
              </button>
            )}
          </div>
        </header>

        <main className="content" id="main-content">
          {view === "historical" ? (
            <HistoricalMatches />
          ) : loading ? (
            <LoadingMatch />
          ) : loadError ? (
            <ErrorPanel
              message={loadError}
              onRetry={() =>
                setReloadKey((key) => key + 1)
              }
            />
          ) : match ? (
            <>
              <div className="page-heading">
                <div>
                  <p className="eyebrow">
                    {Boolean(field(match, "is_simulated"))
                      ? liveStatus === "COMPLETED"
                        ? "SIMULATED · COMPLETED"
                        : "SIMULATED FEED"
                      : liveStatus === "COMPLETED"
                        ? "RECENT MATCH"
                        : "LIVE MATCH"}
                  </p>

                  <h1>
                    {homeTeam} <span>vs</span> {awayTeam}
                  </h1>
                </div>

                <button
                  className="share-button"
                  onClick={() => void shareMatch()}
                  aria-label="Copy match link"
                >
                  <ArrowUpRight size={17} />
                  <span>Share match</span>
                </button>
              </div>

              <MatchHero
                match={match}
                homeTeam={homeTeam}
                awayTeam={awayTeam}
                homeScore={homeScore}
                liveStatus={liveStatus}
                latest={latest}
                balls={balls}
              />

              {liveStatus === "COMPLETED" && (
                <section className="completion-banner" aria-label="Match result">
                  <div>
                    <span>MATCH COMPLETED</span>
                    <strong>{text(field(match, "winner"), "Result unavailable")}</strong>
                  </div>
                  {countdown && (
                    <div className="next-match-countdown">
                      <span>Next match starts in</span>
                      <strong>{countdown}</strong>
                    </div>
                  )}
                </section>
              )}

              {liveStatus === "UPCOMING" && (
                <section className="completion-banner upcoming-banner" aria-label="Upcoming match">
                  <div>
                    <span>UPCOMING MATCH</span>
                    <strong>{homeTeam} vs {awayTeam}</strong>
                  </div>
                  {countdown && (
                    <div className="next-match-countdown">
                      <span>Live in</span>
                      <strong>{countdown}</strong>
                    </div>
                  )}
                </section>
              )}

              {liveStatus === "LIVE" && (
                <section className="stream-card" aria-label="Live video stream">
                  <div className="stream-heading">
                    <Radio size={17} />
                    <strong>Live video</strong>
                  </div>
                  {text(field(match, "stream_url")) ? (
                    <iframe
                      title="Live cricket video stream"
                      src={text(field(match, "stream_url"))}
                      allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                      allowFullScreen
                    />
                  ) : (
                    <div className="stream-unavailable">
                      <Radio size={22} />
                      <strong>Official video stream is not connected</strong>
                      <p>Live score and ball updates can run independently. Add an authorized broadcaster embed URL to this match to enable video here.</p>
                    </div>
                  )}
                </section>
              )}

              <div
                className="mobile-tabs"
                role="tablist"
                aria-label="Match sections"
              >
                <TabButton
                  active={view === "live"}
                  label="Live"
                  onClick={() => setView("live")}
                />

                <TabButton
                  active={view === "predictions"}
                  label="Predict"
                  onClick={() => setView("predictions")}
                />

                <TabButton
                  active={view === "leaderboard"}
                  label="Ranks"
                  onClick={() => setView("leaderboard")}
                />

                <TabButton
                  active={view === "chat"}
                  label="Fan Zone"
                  onClick={() => setView("chat")}
                />
                <TabButton
                  active={view === "ai"}
                  label="Ask AI"
                  onClick={() => setView("ai")}
                />
              </div>

              <div className={`match-grid ${view === "ai" ? "ai-match-grid" : ""}`}>
                <section className="primary-column">
                  {view === "ai" && (
                    <AskWorkspace
                      question={question}
                      answer={answer}
                      error={askError}
                      asking={asking}
                      onChange={setQuestion}
                      onSubmit={askMatch}
                      onSignIn={() => openAuth()}
                    />
                  )}

                  {(view === "live" ||
                    view === "predictions") && (
                    <PredictionCard
                      selected={prediction}
                      disabled={
                        !predictionOpen ||
                        submittingPrediction
                      }
                      state={predictionState}
                      over={targetOver}
                      onSelect={setPrediction}
                      onSubmit={submitPrediction}
                    />
                  )}

                  {view === "live" && (
                    <BallFeed
                      balls={balls}
                      isLive={
                        liveStatus === "LIVE" ||
                        liveStatus === "IN_PROGRESS"
                      }
                      isSimulated={Boolean(
                        field(match, "is_simulated")
                      )}
                    />
                  )}

                  {(view === "predictions" ||
                    view === "leaderboard") && (
                    <Leaderboard
                      leaders={leaders}
                      error={leadersError}
                      currentUserId={text(field(profile ?? undefined, "id"))}
                      onRetry={() =>
                        setReloadKey((key) => key + 1)
                      }
                      expanded
                    />
                  )}

                  {view === "chat" && (
                    <ChatPanel
                      messages={chatMessages}
                      value={chatText}
                      sending={sendingChat}
                      onChange={setChatText}
                      onSubmit={sendChat}
                      onSignIn={() => openAuth()}
                    />
                  )}
                </section>

                {view !== "ai" && <aside
                  className="right-column"
                  aria-label="Match extras"
                >
                  {view !== "chat" && (
                    <ChatPanel
                      compact
                      messages={chatMessages}
                      value={chatText}
                      sending={sendingChat}
                      onChange={setChatText}
                      onSubmit={sendChat}
                      onSignIn={() => openAuth()}
                    />
                  )}

                  {view !== "leaderboard" && (
                    <Leaderboard
                      leaders={leaders}
                      error={leadersError}
                      currentUserId={text(field(profile ?? undefined, "id"))}
                      onRetry={() =>
                        setReloadKey((key) => key + 1)
                      }
                    />
                  )}

                  {view !== "chat" && (
                    <AskCard
                      question={question}
                      answer={answer}
                      error={askError}
                      asking={asking}
                      onChange={setQuestion}
                      onSubmit={askMatch}
                      onSignIn={() => openAuth()}
                    />
                  )}

                  <div className="trust-note">
                    <ShieldCheck size={16} />

                    <span>
                      One game. One community.
                      <br />
                      <strong>Play fair, cheer loud.</strong>
                    </span>
                  </div>
                </aside>}
              </div>
            </>
          ) : (
            <EmptyPanel />
          )}
        </main>
      </div>

      <nav
        className="bottom-nav"
        aria-label="Mobile navigation"
      >
        <NavButton
          active={view === "live"}
          icon={<Home size={19} />}
          label="Live"
          onClick={() => setView("live")}
        />

        <NavButton
          active={view === "predictions"}
          icon={<Sparkles size={19} />}
          label="Predict"
          onClick={() => setView("predictions")}
        />

        <NavButton
          active={view === "leaderboard"}
          icon={<Trophy size={19} />}
          label="Ranks"
          onClick={() => setView("leaderboard")}
        />

        <NavButton
          active={view === "chat"}
          icon={<MessageCircle size={19} />}
          label="Fan Zone"
          onClick={() => setView("chat")}
        />

        <NavButton
          active={view === "historical"}
          icon={<CalendarDays size={19} />}
          label="Matches"
          onClick={() => setView("historical")}
        />
        <NavButton
          active={view === "ai"}
          icon={<Bot size={19} />}
          label="Ask AI"
          onClick={() => setView("ai")}
        />
      </nav>

      {notice && (
        <div role="status" className="toast">
          {notice}

          <button
            onClick={() => setNotice("")}
            aria-label="Dismiss"
          >
            <X size={15} />
          </button>
        </div>
      )}

      {authOpen && (
        <AuthDialog
          mode={authMode}
          onMode={setAuthMode}
          onClose={() => setAuthOpen(false)}
          onAuthenticated={(newToken) => {
            setToken(newToken);
            setAuthOpen(false);
            setNotice("You're all set. Welcome to the match!");

            window.setTimeout(
              () => setNotice(""),
              3500
            );
          }}
        />
      )}
    </div>
  );
}

function NavButton({
  active,
  icon,
  label,
  onClick,
}: {
  active: boolean;
  icon: React.ReactNode;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className={`nav-item ${active ? "active" : ""}`}
      onClick={onClick}
      aria-current={active ? "page" : undefined}
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}

function TabButton({
  active,
  label,
  onClick,
}: {
  active: boolean;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      className={active ? "tab active" : "tab"}
      onClick={onClick}
    >
      {label}
    </button>
  );
}

// Correct live scoreboard using the actual backend fields.
function MatchHero({
  match,
  homeTeam,
  awayTeam,
  homeScore,
  liveStatus,
  latest,
  balls,
}: {
  match: MatchData;
  homeTeam: string;
  awayTeam: string;
  homeScore: unknown;
  liveStatus: string;
  latest?: Data;
  balls: Data[];
}) {
  const venue = text(
    field(match, "venue"),
    "Match centre"
  );

  const overs = formatOvers(
    field(match, "overs")
  );

  const innings = number(
    field(match, "innings"),
    1
  );

  const wickets = number(
    field(match, "wickets"),
    0
  );

  const runs = number(homeScore, 0);

  const runRate = number(
    field(match, "run_rate"),
    0
  );
  const target = field(match, "target");
  const requiredRunRate = field(match, "required_run_rate");
  const matchFormat = text(
    field(match, "match_type", "format", "match_format"),
    "CRICKET"
  );

  const commentary = text(
    field(latest, "commentary"),
    ""
  );

  const lastBallRuns = field(
    latest,
    "total_runs"
  );

  const isWicket = Boolean(
    field(latest, "wicket", "is_wicket")
  );

  const lastBall =
    commentary ||
    (isWicket
      ? "WICKET"
      : lastBallRuns !== undefined
        ? `${text(lastBallRuns)} runs`
        : "Waiting for next ball");
  const statusLabel = Boolean(field(match, "is_simulated"))
    ? `SIMULATED · ${liveStatus}`
    : liveStatus === "LIVE" || liveStatus === "IN_PROGRESS"
      ? "LIVE NOW"
      : liveStatus;
  const recentBalls = balls.slice(-6);

  return (
    <section
      className="hero-card"
      aria-label="Live scoreboard"
    >
      <div className="hero-pattern" aria-hidden="true" />

      <div className="hero-topline">
        <div className="hero-live">
          <span className="pulse-dot" />

          {statusLabel}
        </div>

        <div className="hero-meta">
          <span>
            <Clock3 size={14} />
            {matchFormat.toUpperCase()}
          </span>

          <span className="meta-divider" />

          <span>{venue}</span>
        </div>
      </div>

      <div className="score-row">
        <div className="team-score batting">
          <div className="team-crest">
            INN {innings}
          </div>

          <div>
            <span className="team-name">
              CURRENT INNINGS
            </span>

            <strong>
              {runs}/{wickets}
            </strong>

            <small>
              Innings {innings} · Overs {overs}
            </small>
          </div>
        </div>

        <div className="versus">
          <span>VS</span>
          <i />
        </div>

        <div className="team-score away-score">
          <div className="team-crest crest-gold">
            RR
          </div>

          <div>
            <span className="team-name">
              RUN RATE
            </span>

            <strong>{runRate.toFixed(2)}</strong>

            <small>
              Runs per over
              {target !== null && target !== undefined
                ? ` · Target ${text(target)} · RRR ${requiredRunRate === null || requiredRunRate === undefined ? "—" : number(requiredRunRate).toFixed(2)}`
                : ""}
            </small>
          </div>
        </div>
      </div>

      <div className="recent-deliveries" aria-label="Recent deliveries">
        <span>RECENT BALLS</span>
        <div className="delivery-chips" aria-live="polite">
          {recentBalls.length ? recentBalls.map((ball, index) => {
            const outcome = text(field(ball, "outcome", "label", "result"));
            const runs = number(field(ball, "total_runs", "batter_runs", "runs"));
            const wicket = Boolean(field(ball, "wicket", "is_wicket"));
            const wide = Boolean(field(ball, "wide", "is_wide")) ||
              number(field(ball, "wide_runs", "wides")) > 0;
            const noBall = Boolean(field(ball, "no_ball", "is_no_ball")) ||
              number(field(ball, "noball_runs", "no_ball_runs", "noballs")) > 0;
            const label = outcome || (wicket ? "W" : wide ? "WD" : noBall ? "NB" : String(runs));
            const kind = wicket ? "wicket" : runs === 4 || runs === 6 ? "boundary" : "";

            return (
              <span
                className={`delivery-chip ${kind}`}
                key={text(field(ball, "seq", "sequence"), `recent-${index}`)}
                aria-label={`Delivery ${index + 1}: ${label}`}
              >
                {label}
              </span>
            );
          }) : <span className="recent-empty">Waiting for the first ball</span>}
        </div>
      </div>

      <div className="hero-bottom">
        <p>
          {homeTeam} vs {awayTeam}
        </p>

        <div className="last-ball">
          <span>LAST BALL</span>
          <b>{lastBall}</b>
        </div>
      </div>
    </section>
  );
}

function PredictionCard({
  selected,
  disabled,
  state,
  over,
  onSelect,
  onSubmit,
}: {
  selected: string;
  disabled: boolean;
  state: string;
  over: number;
  onSelect: (value: string) => void;
  onSubmit: () => void;
}) {
  return (
    <section className="card prediction-card">
      <div className="card-heading">
        <div className="heading-icon purple">
          <Sparkles size={17} />
        </div>

        <div>
          <h2>Call the over</h2>
          <p>
            How many runs will over {over} bring?
          </p>
        </div>

        <span className="points-chip">
          OVER PICK
        </span>
      </div>

      <div
        className="prediction-options"
        role="group"
        aria-label={`Choose a run prediction for over ${over}`}
      >
        {["0-5", "6-10", "11+"].map(
          (bucket, index) => (
            <button
              type="button"
              key={bucket}
              className={`prediction-option ${
                selected === bucket ? "selected" : ""
              }`}
              disabled={disabled}
              onClick={() => onSelect(bucket)}
            >
              <span
                className={`option-icon option-${index}`}
              >
                {index === 0 ? (
                  <ArrowDown size={18} />
                ) : index === 1 ? (
                  <Activity size={18} />
                ) : (
                  <Flame size={18} />
                )}
              </span>

              <strong>{bucket}</strong>
              <small>runs</small>

              {selected === bucket && (
                <span className="selected-check">
                  <Check size={13} />
                </span>
              )}
            </button>
          )
        )}
      </div>

      <div className="prediction-footer">
        <span>
          <LockKeyhole size={13} />
          Locks for this over
        </span>

        <button
          className="primary-button"
          disabled={!selected || disabled}
          onClick={onSubmit}
        >
          {disabled
            ? "Prediction closed"
            : "Lock prediction"}

          <ArrowRight size={15} />
        </button>
      </div>

      {state && (
        <p
          className={`inline-feedback ${
            state.includes("Locked")
              ? "success-text"
              : "error-text"
          }`}
          role="status"
        >
          {state}
        </p>
      )}
    </section>
  );
}

function BallFeed({
  balls,
  isLive,
  isSimulated,
}: {
  balls: Data[];
  isLive: boolean;
  isSimulated: boolean;
}) {
  const sorted = [...balls].reverse();
  const [visibleCount, setVisibleCount] = useState(10);

  return (
    <section className="card feed-card">
      <div className="section-title">
        <div>
          <h2>Ball-by-ball</h2>
          <p>Every delivery, in real time</p>
        </div>

        <span className="feed-live">
          {isLive && <span className="pulse-dot" />}
          {isLive
            ? isSimulated
              ? "SIMULATED FEED"
              : "LIVE"
            : isSimulated
              ? "SIMULATED · COMPLETED"
              : "COMPLETED"}
        </span>
      </div>

      {sorted.length === 0 ? (
        <div className="empty-inline">
          <Activity size={20} />
          <span>Waiting for the first delivery...</span>
        </div>
      ) : (
        <ol
          className="ball-list"
          aria-live="polite"
          aria-label="Latest ball-by-ball commentary"
        >
          {sorted.slice(0, visibleCount).map((ball, index) => (
            <BallRow
              ball={ball}
              key={text(
                field(ball, "seq", "sequence"),
                `ball-${index}`
              )}
            />
          ))}
        </ol>
      )}

      {visibleCount < sorted.length && (
        <button
          className="text-button feed-more"
          onClick={() => setVisibleCount((count) => count + 10)}
        >
          Load older deliveries
          <ArrowRight size={14} />
        </button>
      )}
    </section>
  );
}

function BallRow({ ball }: { ball: Data }) {
  const runs = field(
    ball,
    "total_runs",
    "batter_runs",
    "runs"
  );

  const wicket = Boolean(
    field(ball, "wicket", "is_wicket")
  );

  const commentary = text(
    field(ball, "commentary"),
    ""
  );

  const outcome = text(
    field(ball, "outcome", "label", "result"),
    ""
  );

  const label =
    wicket
      ? "WICKET"
      : outcome || `${text(runs, "0")} runs`;

  const over = text(
    field(ball, "over", "over_number"),
    ""
  );

  const ballNumber = text(
    field(ball, "ball", "ball_number"),
    ""
  );

  const seq = text(
    field(ball, "seq", "sequence"),
    ""
  );

  const special =
    wicket ||
    ["4", "6", "FOUR", "SIX", "WICKET"].includes(
      label.toUpperCase()
    ) ||
    number(runs) >= 4;

  return (
    <li className="ball-row">
      <span className="ball-over">
        {over && ballNumber
          ? `${over}.${ballNumber}`
          : seq
            ? `#${seq}`
            : "—"}
      </span>

      <span
        className={`ball-result ${
          special ? "highlight" : ""
        }`}
      >
        {label}
      </span>

      <span className="ball-detail">
        {commentary || "Delivery recorded"}
      </span>

      <span className="ball-runs">
        {text(runs, "—")}
      </span>
    </li>
  );
}

function Leaderboard({
  leaders,
  error,
  currentUserId = "",
  onRetry,
  expanded = false,
}: {
  leaders: Data[];
  error: string;
  currentUserId?: string;
  onRetry: () => void;
  expanded?: boolean;
}) {
  const ranked = [...leaders].sort(
    (a, b) =>
      number(
        field(b, "points", "score", "total_points")
      ) -
      number(
        field(a, "points", "score", "total_points")
      )
  );

  return (
    <section
      className={`card leaderboard-card ${
        expanded ? "expanded" : ""
      }`}
    >
      <div className="section-title">
        <div>
          <h2>Fan leaderboard</h2>
          <p>Top predictors this match</p>
        </div>

        <span className="trophy-icon">
          <Trophy size={18} />
        </span>
      </div>

      {error ? (
        <div className="state-inline">
          <p>{error}</p>

          <button
            className="text-button"
            onClick={onRetry}
          >
            Retry
          </button>
        </div>
      ) : ranked.length === 0 ? (
        <div className="empty-inline compact-empty">
          <Trophy size={19} />
          <span>
            Rankings will appear as fans predict.
          </span>
        </div>
      ) : (
        <ol className="leader-list">
          {ranked
            .slice(0, expanded ? 20 : 5)
            .map((person, index) => {
              const name = text(
                field(
                  person,
                  "name",
                  "username",
                  "display_name"
                ),
                "Fan"
              );

              const pts = number(
                field(
                  person,
                  "points",
                  "score",
                  "total_points"
                )
              );
              const correct = number(
                field(person, "correct_predictions")
              );

              return (
                <li
                  className={`leader-row ${
                    text(field(person, "user_id", "id")) === currentUserId
                      ? "current-user"
                      : ""
                  }`}
                  key={text(
                    field(person, "user_id", "id"),
                    `${name}-${index}`
                  )}
                >
                  <span
                    className={`rank rank-${index + 1}`}
                  >
                    {index < 3 ? (
                      <Crown size={13} />
                    ) : (
                      index + 1
                    )}
                  </span>

                  <span className="avatar">
                    {name.slice(0, 1).toUpperCase()}
                  </span>

                  <span className="leader-name">
                    {name}

                    {index === 0 && (
                      <small>TOP FAN</small>
                    )}
                  </span>

                  <strong>
                    {pts.toLocaleString()}
                    {" "}
                    <small>pts · {correct} exact</small>
                  </strong>
                </li>
              );
            })}
        </ol>
      )}
    </section>
  );
}

function ChatPanel({
  messages,
  value,
  sending,
  onChange,
  onSubmit,
  onSignIn,
  compact = false,
}: {
  messages: Data[];
  value: string;
  sending: boolean;
  onChange: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
  onSignIn: () => void;
  compact?: boolean;
}) {
  return (
    <section
      className={`card chat-card ${
        compact ? "compact" : ""
      }`}
    >
      <div className="section-title">
        <div className="chat-heading">
          <div className="heading-icon green">
            <MessageCircle size={16} />
          </div>

          <div>
            <h2>Fan chat</h2>
            <p>Good vibes only</p>
          </div>
        </div>

      </div>

      <div
        className="chat-messages"
        aria-live="polite"
        aria-label="Fan chat messages"
      >
        {messages.length === 0 ? (
          <div className="chat-empty">
            <Users size={20} />
            <span>
              The stands are warming up.
              <br />
              Say hello to fellow fans.
            </span>
          </div>
        ) : (
          messages.slice(-5).map((message, index) => {
            const sender = text(
              field(
                message,
                "name",
                "username",
                "user_name"
              ),
              "Fan"
            );

            return (
              <div
                className="chat-message"
                key={text(
                  field(message, "id", "message_id"),
                  `${sender}-${index}`
                )}
              >
                <span className="avatar avatar-small">
                  {sender.slice(0, 1).toUpperCase()}
                </span>

                <div>
                  <div className="chat-author">
                    {sender}

                    <time>
                      {text(
                        field(
                          message,
                          "created_at",
                          "time"
                        ),
                        ""
                      )}
                    </time>
                  </div>

                  <p>
                    {text(
                      field(
                        message,
                        "text",
                        "message",
                        "content"
                      ),
                      ""
                    )}
                  </p>
                </div>
              </div>
            );
          })
        )}
      </div>

      <form
        className="chat-composer"
        onSubmit={onSubmit}
      >
        <label
          className="sr-only"
          htmlFor={
            compact
              ? "chat-input-side"
              : "chat-input"
          }
        >
          Write a message
        </label>

        <input
          id={
            compact
              ? "chat-input-side"
              : "chat-input"
          }
          value={value}
          onChange={(event) =>
            onChange(event.target.value)
          }
          placeholder="Add to the conversation..."
          maxLength={500}
        />

        <button
          className="send-button"
          type="submit"
          disabled={sending || !value.trim()}
          aria-label="Send message"
        >
          {sending ? (
            <span className="spinner small" />
          ) : (
            <Send size={16} />
          )}
        </button>
      </form>

      {!getToken() && (
        <div className="chat-signin">
          Sign in to join in

          <button onClick={onSignIn}>
            Sign in <ArrowRight size={13} />
          </button>
        </div>
      )}
    </section>
  );
}

function AskCard({
  question,
  answer,
  error,
  asking,
  onChange,
  onSubmit,
  onSignIn,
  expanded = false,
}: {
  question: string;
  answer: string;
  error: string;
  asking: boolean;
  onChange: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
  onSignIn: () => void;
  expanded?: boolean;
}) {
  return (
    <section className={`ask-card ${expanded ? "ask-expanded" : ""}`}>
      <div className="ask-head">
        <span className="ask-icon">
          <Bot size={19} />
        </span>

        <div>
          <p>YOUR MATCH COMPANION</p>
          <h2>Ask the match</h2>
        </div>

        <Sparkles
          className="ask-spark"
          size={17}
        />
      </div>

      <p className="ask-copy">
        Curious about a stat or moment? Ask away.
      </p>

      <form
        className="ask-form"
        onSubmit={onSubmit}
      >
        <label
          className="sr-only"
          htmlFor="ask-question"
        >
          Ask a question about this match
        </label>

        <input
          id="ask-question"
          value={question}
          onChange={(event) =>
            onChange(event.target.value)
          }
          placeholder="Ask anything about this match..."
          maxLength={300}
        />

        <button
          aria-label="Submit question"
          disabled={asking || !question.trim()}
        >
          {asking ? (
            <span className="spinner small" />
          ) : (
            <ArrowRight size={17} />
          )}
        </button>
      </form>

      {asking && (
        <div className="ask-answer" role="status">
          <span className="spinner small" />
          Checking match data...
        </div>
      )}

      {answer && (
        <div className="ask-answer">
          <CircleHelp size={15} />
          <p>{answer}</p>
        </div>
      )}

      {error && (
        <div className="ask-error" role="alert">
          {error}
          {/auth/i.test(error) && (
            <button type="button" className="ask-signin" onClick={onSignIn}>
              Sign in to ask
            </button>
          )}
        </div>
      )}

      <div className="ask-foot">
        Answers are based on live match data.
      </div>
    </section>
  );
}

function AskWorkspace({
  question,
  answer,
  error,
  asking,
  onChange,
  onSubmit,
  onSignIn,
}: {
  question: string;
  answer: string;
  error: string;
  asking: boolean;
  onChange: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
  onSignIn: () => void;
}) {
  const suggestions = [
    "Who is the top scorer?",
    "What is the current run rate?",
    "How many wickets have fallen?",
    "What happened in the previous over?",
    "Who is the leading wicket-taker?",
  ];

  return (
    <section className="ask-workspace">
      <div className="ai-page-heading">
        <div className="ai-identity">
          <span className="ai-avatar"><Bot size={23} /></span>
          <div>
            <p className="eyebrow">MATCH DATA ASSISTANT</p>
            <h2>Ask Match AI</h2>
          </div>
        </div>
        <span className="ai-grounded"><ShieldCheck size={14} /> Grounded in this match</span>
      </div>
      <p className="ai-intro">
        Get answers about the game from recorded match data. If a stat isn't available, the assistant will say so.
      </p>
      <div className="suggested-questions" aria-label="Suggested questions">
        <span>TRY ASKING</span>
        <div>
          {suggestions.map((suggestion) => (
            <button type="button" key={suggestion} onClick={() => onChange(suggestion)}>
              {suggestion}
            </button>
          ))}
        </div>
      </div>
      <AskCard
        question={question}
        answer={answer}
        error={error}
        asking={asking}
        onChange={onChange}
        onSubmit={onSubmit}
        onSignIn={onSignIn}
        expanded
      />
    </section>
  );
}

function LoadingMatch() {
  return (
    <div
      className="loading-view"
      role="status"
      aria-label="Loading live match"
    >
      <div className="skeleton skeleton-kicker" />
      <div className="skeleton skeleton-title" />
      <div className="skeleton skeleton-hero" />
      <div className="skeleton skeleton-card" />
    </div>
  );
}

function ErrorPanel({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <div
      className="state-panel error-panel"
      role="alert"
    >
      <span className="state-icon">
        <Radio size={22} />
      </span>

      <h2>We can't reach the match right now</h2>

      <p>{message}</p>

      <button
        className="primary-button"
        onClick={onRetry}
      >
        Try again <ArrowRight size={15} />
      </button>

      <small>
        Make sure the local API is running, then try again.
      </small>
    </div>
  );
}

function EmptyPanel() {
  return (
    <div className="state-panel">
      <span className="state-icon">
        <Activity size={22} />
      </span>

      <h2>No live match available</h2>

      <p>
        There isn't a match to follow at this moment.
        Check back soon.
      </p>
    </div>
  );
}

function AuthDialog({
  mode,
  onMode,
  onClose,
  onAuthenticated,
  canClose = true,
}: {
  mode: "login" | "signup";
  onMode: (mode: "login" | "signup") => void;
  onClose: () => void;
  onAuthenticated: (token: string) => void;
  canClose?: boolean;
}) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy && canClose) onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [busy, onClose, canClose]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();

    if (mode === "signup" && password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setBusy(true);
    setError("");

    try {
      const response = await api<Data>(
        mode === "signup"
          ? "/api/auth/signup"
          : "/api/auth/login",
        {
          method: "POST",
          body: JSON.stringify(
            mode === "signup"
              ? {
                  name: name.trim(),
                  email: email.trim(),
                  password,
                }
              : {
                  email: email.trim(),
                  password,
                }
          ),
        }
      );

      const authToken = text(
        field(response, "access_token", "token")
      );

      if (!authToken) {
        throw new Error(
          "The server did not return a sign-in token."
        );
      }

      localStorage.setItem(
        "krikbuzz_token",
        authToken
      );

      onAuthenticated(authToken);
    } catch (authError) {
      setError(errorText(authError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (canClose && event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <section
        className="auth-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="auth-title"
      >
        {canClose && (
          <button
            className="modal-close icon-button"
            onClick={onClose}
            aria-label="Close sign-in dialog"
          >
            <X size={20} />
          </button>
        )}

        <div className="auth-showcase">
          <div className="auth-wordmark">
            <span className="brand-mark"><Activity size={21} strokeWidth={2.8} /></span>
            <span>krik<span className="brand-accent">buzz</span><small>LIVE MATCH CENTRE</small></span>
          </div>
          <div className="auth-showcase-copy">
            <p>YOUR SEAT IN THE STANDS</p>
            <h2>Every ball.<br />Every fan.</h2>
            <span>Follow the game, make your call, and be part of every moment.</span>
          </div>
          <span className="auth-showcase-foot"><Radio size={14} /> LIVE CRICKET · REAL FANS</span>
        </div>

        <div className="auth-content">
          <div className="auth-brand-mobile">
            <span className="brand-mark"><Activity size={20} /></span>
            <span>krik<span className="brand-accent">buzz</span></span>
          </div>
          <p className="eyebrow">{mode === "signup" ? "JOIN KRIKBUZZ LIVE" : "WELCOME BACK"}</p>
          <h2 id="auth-title">
            {mode === "signup" ? "Join the conversation" : "Welcome back, fan"}
          </h2>
          <p className="auth-subtitle">
            {mode === "signup"
              ? "Create your account and make every over count."
              : "Sign in to predict, chat, and climb the leaderboard."}
          </p>

          <form onSubmit={submit} className="auth-form">
            {mode === "signup" && (
              <label>
                Full name
                <input
                  autoComplete="name"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  required
                  maxLength={80}
                  placeholder="How should we call you?"
                />
              </label>
            )}

            <label>
              Email address
              <input
                type="email"
                autoComplete="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
                placeholder="you@example.com"
              />
            </label>

            <label>
              Password
              <span className="password-field">
                <input
                  type={showPassword ? "text" : "password"}
                  aria-label="Password"
                  autoComplete={mode === "signup" ? "new-password" : "current-password"}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  required
                  minLength={8}
                  placeholder="At least 8 characters"
                />
                <button
                  type="button"
                  className="password-toggle"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((visible) => !visible)}
                >
                  {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </span>
            </label>

            {mode === "signup" && (
              <label>
                Confirm password
                <input
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  required
                  minLength={8}
                  placeholder="Enter your password again"
                />
              </label>
            )}

            {error && <p role="alert" className="auth-error">{error}</p>}

            <button className="primary-button auth-submit" disabled={busy}>
              {busy ? (
                <><span className="spinner small" /> Please wait</>
              ) : (
                <>{mode === "signup" ? "Create account" : "Sign in"}<ArrowRight size={15} /></>
              )}
            </button>
          </form>

          <p className="auth-switch">
            {mode === "signup" ? "Already have an account?" : "New to Krikbuzz?"}{" "}
            <button
              onClick={() => {
                setError("");
                setConfirmPassword("");
                onMode(mode === "signup" ? "login" : "signup");
              }}
            >
              {mode === "signup" ? "Sign in" : "Create account"}
            </button>
          </p>

          <div className="privacy-note"><ShieldCheck size={13} /> Your details stay private.</div>
        </div>
      </section>
    </div>
  );
}

export default App;
