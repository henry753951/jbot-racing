import {
  createContext,
  use,
  useCallback,
  useEffect,
  useEffectEvent,
  useRef,
  useSyncExternalStore,
} from "react";
import type { ReactNode } from "react";

import type { ClientMessage, Frame, Hello, State } from "../wire";
import type { ConnectionState, RacerClient } from "./RacerClient";

const RacerContext = createContext<RacerClient | null>(null);

export function RacerProvider({ client, children }: { client: RacerClient; children: ReactNode }) {
  return <RacerContext value={client}>{children}</RacerContext>;
}

function useRacerClient(): RacerClient {
  const client = use(RacerContext);
  if (client === null) throw new Error("Racer hooks must be used inside <RacerProvider>");
  return client;
}

export function useConnectionState(): ConnectionState {
  const client = useRacerClient();
  const subscribe = useCallback(
    (onChange: () => void) => client.onConnectionStateChange(onChange),
    [client],
  );
  return useSyncExternalStore(subscribe, () => client.connectionState);
}

/** The racer's hello on this connection; undefined while not connected. */
export function useHello(): Hello | undefined {
  const client = useRacerClient();
  const subscribe = useCallback((onChange: () => void) => client.onHelloChange(onChange), [client]);
  return useSyncExternalStore(subscribe, () => client.hello);
}

/**
 * `select` applied to the racer's newest state, re-rendering only when the selection
 * changes by `isEqual`. Selects from undefined until the first state and while not
 * connected.
 */
export function useRacerStateSelector<Selected>(
  select: (state: State | undefined) => Selected,
  { isEqual = Object.is }: { isEqual?: (a: Selected, b: Selected) => boolean } = {},
): Selected {
  const client = useRacerClient();
  const subscribe = useCallback((onChange: () => void) => client.onStateChange(onChange), [client]);
  const cache = useRef<{ state: State | undefined; selected: Selected } | null>(null);
  const getSnapshot = () => {
    const state = client.state;
    const previous = cache.current;
    if (previous !== null && previous.state === state) return previous.selected;
    const selected = select(state);
    const stable =
      previous !== null && isEqual(previous.selected, selected) ? previous.selected : selected;
    cache.current = { state, selected: stable };
    return stable;
  };
  return useSyncExternalStore(subscribe, getSnapshot);
}

/** Returns a stable function that sends to the racer; see `RacerClient.send`. */
export function useSend(): (message: ClientMessage) => boolean {
  const client = useRacerClient();
  return useCallback((message) => client.send(message), [client]);
}

/**
 * Calls `listener` with every camera frame, without rendering. While `isSubscribed` is
 * false nothing is delivered and, if nobody else listens, the racer sends no video.
 */
export function useFrameListener(
  listener: (frame: Frame) => void,
  { isSubscribed = true }: { isSubscribed?: boolean } = {},
): void {
  const client = useRacerClient();
  const onFrame = useEffectEvent(listener);
  useEffect(() => {
    if (!isSubscribed) return;
    return client.onFrame((frame) => onFrame(frame));
  }, [client, isSubscribed]);
}

/** Calls `listener` with every refusal from the racer; see `RacerClient.onError`. */
export function useRacerErrors(listener: (message: string) => void): void {
  const client = useRacerClient();
  const onError = useEffectEvent(listener);
  useEffect(() => client.onError((message) => onError(message)), [client]);
}

/**
 * Calls `listener` with every state from the racer, without rendering. For
 * per-sample consumers such as clock estimates.
 */
export function useRacerStateListener(listener: (state: State) => void): void {
  const client = useRacerClient();
  const onState = useEffectEvent(listener);
  useEffect(
    () =>
      client.onStateChange(() => {
        if (client.state !== undefined) onState(client.state);
      }),
    [client],
  );
}
