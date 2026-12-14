import { useEffect, useEffectEvent, useRef } from "react";
import type { KeyboardEvent, PointerEvent } from "react";

import { ChevronUp, LockKeyhole, Unplug } from "lucide-react";

import { driveKeyFor, keysStick, pointerStick } from "./stick";
import type { DriveKey, Stick } from "./stick";
import styles from "./Joystick.module.css";

export function InactivePad({ disconnected = false }: { disconnected?: boolean }) {
  const Icon = disconnected ? Unplug : LockKeyhole;
  return (
    <div className={styles.inactive} aria-hidden>
      <Icon size={22} strokeWidth={1.75} />
    </div>
  );
}

interface JoystickProps {
  /** Every move of the stick, null when let go; also null on unmount. */
  onChange: (stick: Stick | null) => void;
}

/**
 * A hold-to-drive pad: drag with any pointer, or focus it and hold WASD or the
 * arrow keys. Keys only count while the pad has focus, so typing elsewhere
 * never drives, and anything that takes focus away lets go of the stick.
 * The knob follows the stick without rendering, so a drag costs no React work.
 */
export function Joystick({ onChange }: JoystickProps) {
  const pointerId = useRef<number | null>(null);
  const keys = useRef(new Set<DriveKey>());
  const pad = useRef<HTMLDivElement>(null);
  const knob = useRef<HTMLDivElement>(null);

  function move(stick: Stick | null) {
    const { x, y } = stick ?? { x: 0, y: 0 };
    knob.current?.style.setProperty("translate", `${String(x * 75)}% ${String(-y * 75)}%`);
    pad.current?.setAttribute("data-active", String(stick !== null));
    onChange(stick);
  }

  function keyStickOrNull(): Stick | null {
    return keys.current.size > 0 ? keysStick(keys.current) : null;
  }

  function release() {
    pointerId.current = null;
    keys.current.clear();
    move(null);
  }

  function handlePointer(event: PointerEvent<HTMLDivElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const radius = bounds.width / 2;
    move(
      pointerStick(
        event.clientX - bounds.left - radius,
        event.clientY - bounds.top - radius,
        radius,
      ),
    );
  }

  function handlePointerEnd(event: PointerEvent<HTMLDivElement>) {
    if (event.pointerId !== pointerId.current) return;
    pointerId.current = null;
    move(keyStickOrNull());
  }

  function handleKey(event: KeyboardEvent<HTMLDivElement>, isDown: boolean) {
    // macOS sends no keyup for a key released while Command is held, so a
    // held drive key cannot be trusted once Command is involved.
    if (event.metaKey || event.key === "Meta") {
      keys.current.clear();
      if (pointerId.current === null) move(null);
      return;
    }
    const key = driveKeyFor(event.code);
    if (key === undefined) return;
    event.preventDefault();
    if (isDown) keys.current.add(key);
    else keys.current.delete(key);
    if (pointerId.current === null) move(keyStickOrNull());
  }

  const releaseStick = useEffectEvent(release);
  useEffect(() => {
    const handleBlur = () => releaseStick();
    const handleVisibility = () => {
      if (document.hidden) releaseStick();
    };
    window.addEventListener("blur", handleBlur);
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      window.removeEventListener("blur", handleBlur);
      document.removeEventListener("visibilitychange", handleVisibility);
      releaseStick();
    };
  }, []);

  return (
    <div
      ref={pad}
      className={styles.pad}
      role="application"
      aria-roledescription="drive pad"
      aria-label="Drive pad. Hold and drag, or hold W A S D or the arrow keys while it has focus."
      tabIndex={0}
      data-active={false}
      onPointerDown={(event) => {
        if (pointerId.current !== null) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        event.currentTarget.focus();
        pointerId.current = event.pointerId;
        handlePointer(event);
      }}
      onPointerMove={(event) => {
        if (event.pointerId === pointerId.current) handlePointer(event);
      }}
      onPointerUp={handlePointerEnd}
      onPointerCancel={handlePointerEnd}
      onLostPointerCapture={handlePointerEnd}
      onKeyDown={(event) => {
        if (!event.repeat || event.metaKey) handleKey(event, true);
        else if (driveKeyFor(event.code) !== undefined) event.preventDefault();
      }}
      onKeyUp={(event) => handleKey(event, false)}
      onBlur={release}
      onContextMenu={(event) => event.preventDefault()}
    >
      {[0, 90, 180, 270].map((angle) => (
        <ChevronUp
          key={angle}
          aria-hidden
          className={styles.direction}
          size={20}
          style={{ rotate: String(angle) + "deg" }}
        />
      ))}
      <div ref={knob} className={styles.knob} />
    </div>
  );
}
