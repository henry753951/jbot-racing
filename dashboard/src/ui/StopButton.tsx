import { useEffect, useEffectEvent, useState } from "react";
import type { SVGProps } from "react";
import { AlertDialog } from "@astryxdesign/core/AlertDialog";
import { Button } from "@astryxdesign/core/Button";
import { Icon } from "@astryxdesign/core/Icon";
import { useToast } from "@astryxdesign/core/Toast";
import { Square } from "lucide-react";

import { useConnectionState, useRacerStateSelector, useSend } from "../racer";
import { engageEstop, isStopShortcut, releaseEstop } from "./estop";
import styles from "./StopButton.module.css";

/** How long the racer's state may take to show an e-stop change before it counts as lost. */
const CONFIRM_TIMEOUT_MS = 1_000;

function StopSign(props: SVGProps<SVGSVGElement>) {
  return <Square {...props} fill="currentColor" />;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/**
 * The e-stop. Stop robot zeroes the drive and latches the racer's e-stop;
 * Escape does the same from anywhere but a text field. While latched it reads
 * E-stopped and releasing takes a confirm. A change the racer's state does not
 * show within a second is reported.
 */
export function StopButton() {
  const connection = useConnectionState();
  const estopped = useRacerStateSelector((state) => state?.estopped);
  const send = useSend();
  const showToast = useToast();
  const [isConfirming, setIsConfirming] = useState(false);
  const [awaited, setAwaited] = useState<boolean | undefined>(undefined);
  const isConnected = connection === "connected";
  const isLatched = isConnected && estopped === true;
  // Released elsewhere (another page, the station) while the confirm was
  // open: drop it, or the next e-stop would open it unasked.
  if (!isLatched && isConfirming) setIsConfirming(false);
  if (awaited !== undefined && (awaited === estopped || !isConnected)) setAwaited(undefined);

  const reportUnconfirmed = useEffectEvent(() => {
    setAwaited(undefined);
    showToast({
      type: "error",
      body:
        awaited === true
          ? "Motors zeroed, but the racer did not confirm the e-stop. It stops the motors on its own when drive commands stop."
          : "The e-stop is still engaged: the racer did not confirm the release.",
      uniqueID: awaited === true ? "estop-failed" : "release-failed",
    });
  });
  useEffect(() => {
    if (awaited === undefined) return;
    const timer = setTimeout(() => reportUnconfirmed(), CONFIRM_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [awaited]);

  function stop() {
    try {
      engageEstop(send);
      setAwaited(true);
    } catch (error) {
      showToast({
        type: "error",
        body: `The e-stop did not go out: ${errorMessage(error)}. The racer stops the motors on its own when drive commands stop.`,
        uniqueID: "estop-failed",
      });
    }
  }

  const stopFromShortcut = useEffectEvent((event: KeyboardEvent) => {
    if (!isConnected || isLatched || !isStopShortcut(event)) return;
    stop();
  });
  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => stopFromShortcut(event);
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, []);

  function release() {
    try {
      releaseEstop(send);
      setAwaited(false);
    } catch (error) {
      showToast({
        type: "error",
        body: `The e-stop is still engaged: ${errorMessage(error)}`,
        uniqueID: "release-failed",
      });
    }
  }

  if (isLatched) {
    return (
      <>
        <Button
          label="Release e-stop"
          icon={<Icon icon={StopSign} />}
          onClick={() => setIsConfirming(true)}
          tooltip="E-stop engaged: nothing moves the motors until it is released."
          className={styles.latched}
        >
          <span className={styles.state}>E-stopped</span>
          <span className={styles.release}>Release</span>
        </Button>
        <AlertDialog
          isOpen={isConfirming}
          onOpenChange={setIsConfirming}
          title="Release the e-stop?"
          description="The e-stop is engaged. Releasing it lets drive commands from this page and the station move the robot again."
          actionLabel="Release e-stop"
          actionVariant="primary"
          isActionLoading={awaited === false}
          onAction={release}
        />
      </>
    );
  }

  return (
    <Button
      label="Stop robot"
      variant="destructive"
      icon={<Icon icon={StopSign} />}
      onClick={stop}
      isDisabled={!isConnected}
      tooltip={
        isConnected
          ? "Zero the motors and latch the e-stop. Shortcut: Esc"
          : "Not connected to the racer. It stops the motors on its own when the connection drops."
      }
      className={styles.stop}
    />
  );
}
