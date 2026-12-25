import { useEffect, useRef, useState } from "react";
import { apiBase } from "../services/api";

export type LiveEvent = Record<string, unknown> & { type?: string; seq?: number };
type ConnectionState = "connecting" | "live" | "reconnecting" | "offline";

function socketAddress(matchId: string, since: number): string {
  const base = apiBase || window.location.origin;
  const url = new URL("/ws", base);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.searchParams.set("matchId", matchId);
  url.searchParams.set("since", String(since));
  return url.toString();
}

export function useWebSocket(matchId: string | null, startingSequence: number, onEvent: (event: LiveEvent) => void) {
  const [status, setStatus] = useState<ConnectionState>("connecting");
  const callbackRef = useRef(onEvent);
  callbackRef.current = onEvent;

  useEffect(() => {
    if (!matchId) return;
    let active = true;
    let socket: WebSocket | null = null;
    let reconnectTimer = 0;
    let retry = 0;
    let lastSequence = startingSequence;

    const connect = () => {
      if (!active) return;
      setStatus(retry ? "reconnecting" : "connecting");
      socket = new WebSocket(socketAddress(matchId, lastSequence));
      socket.onopen = () => {
        retry = 0;
        if (active) setStatus("live");
      };
      socket.onmessage = (message) => {
        let event: LiveEvent;
        try {
          event = JSON.parse(message.data) as LiveEvent;
        } catch {
          return;
        }
        const seq = Number(event.seq);
        if (event.type !== "ball" || !Number.isFinite(seq)) {
          callbackRef.current(event);
          return;
        }
        if (seq <= lastSequence) return;
        lastSequence = seq;
        callbackRef.current(event);
      };
      socket.onerror = () => socket?.close();
      socket.onclose = () => {
        if (!active) return;
        retry += 1;
        setStatus("reconnecting");
        reconnectTimer = window.setTimeout(connect, Math.min(1000 * 2 ** (retry - 1), 12000));
      };
    };
    connect();
    return () => {
      active = false;
      window.clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [matchId]);

  return status;
}