import { useEffect, useEffectEvent } from "react";

import { useSend } from "../../racer";
import type { WheelDuty } from "./stick";

// Well inside the racer's command timeout (300 ms by default), so one late
// frame on Wi-Fi does not stop the robot mid-drive.
const COMMAND_PERIOD_MS = 50;

/**
 * While `currentDuty` is set, sends what it returns as a manual drive, which
 * the racer calibrates for the wheels, at a steady rate, so a changing stick costs no render; a zero drive goes out as soon as
 * it is cleared or the caller unmounts. The racer's command timeout is the
 * backstop for a lost connection, not the way to stop.
 */
export function useDriveCommands(currentDuty: (() => WheelDuty) | null) {
  const send = useSend();
  const isDriving = currentDuty !== null;

  const sendCurrent = useEffectEvent(() => {
    if (currentDuty !== null) send({ type: "manual_drive", ...currentDuty() });
  });

  useEffect(() => {
    if (!isDriving) return;
    sendCurrent();
    const timer = setInterval(() => sendCurrent(), COMMAND_PERIOD_MS);
    return () => {
      clearInterval(timer);
      send({ type: "drive", left: 0, right: 0 });
    };
  }, [isDriving, send]);
}
