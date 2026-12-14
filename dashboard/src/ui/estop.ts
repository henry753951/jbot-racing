import type { ClientMessage } from "../wire";

/** Sends to the racer and reports whether it went out, as `useSend` returns it. */
export type Send = (message: ClientMessage) => boolean;

/** Why the e-stop did not go out. */
export class EstopError extends Error {
  override readonly name = "EstopError";
}

/**
 * Zeroes the drive at once, then latches the racer's e-stop. The zero goes out first so
 * the motors stop even if the latch does not. Throws EstopError when the e-stop was not
 * sent; the racer then stops the motors on its own when drives stop arriving or the
 * connection is gone.
 */
export function engageEstop(send: Send): void {
  send({ type: "drive", left: 0, right: 0 });
  if (!send({ type: "estop", engaged: true })) {
    throw new EstopError("Not connected to the racer");
  }
}

export function releaseEstop(send: Send): void {
  if (!send({ type: "estop", engaged: false })) {
    throw new EstopError("Not connected to the racer");
  }
}

export const STOP_SHORTCUT = "Escape";

/**
 * Whether a keydown is the stop shortcut. Escape still reaches fields and
 * dialogs first: typing in a field, or a key some control already handled
 * (closing a popover), never stops the robot.
 */
export function isStopShortcut(event: KeyboardEvent): boolean {
  if (event.key !== STOP_SHORTCUT || event.repeat || event.defaultPrevented) return false;
  const target = event.target;
  if (!(target instanceof HTMLElement)) return true;
  return !(
    target.isContentEditable ||
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement
  );
}
