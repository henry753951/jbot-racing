import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { HStack } from "@astryxdesign/core/HStack";
import { Icon } from "@astryxdesign/core/Icon";
import { IconButton } from "@astryxdesign/core/IconButton";
import { Text } from "@astryxdesign/core/Text";
import { useTheme } from "@astryxdesign/core/theme";
import { ToggleButton } from "@astryxdesign/core/ToggleButton";
import { Tooltip } from "@astryxdesign/core/Tooltip";
import { CameraOff, Crosshair, Download } from "lucide-react";

import {
  useConnectionState,
  useFrameListener,
  useHello,
  useRacerStateListener,
  useRacerStateSelector,
} from "../../racer";
import { Panel } from "../../ui/Panel";
import { aimingOverlay, containRect } from "./aiming";
import { CameraPicture, measureSince } from "./cameraPicture";
import type { Picture } from "./cameraPicture";
import { RateMeter } from "./rateMeter";
import { RobotClock } from "./robotClock";
import styles from "./CameraView.module.css";

const READOUT_REFRESH_MS = 1_000;
/** The crosshair's arms, as a share of the picture's shorter side. */
const CROSSHAIR_SHARE = 0.08;

interface Readout {
  text: string;
  details: string;
}

function subscribeToVisibility(onChange: () => void) {
  document.addEventListener("visibilitychange", onChange);
  return () => document.removeEventListener("visibilitychange", onChange);
}

function usePageVisible(): boolean {
  return useSyncExternalStore(subscribeToVisibility, () => document.visibilityState === "visible");
}

function readout(
  shown: RateMeter,
  nowMs: number,
  cameraFps: number | undefined,
): Readout | undefined {
  const summary = shown.summary(nowMs);
  if (summary === undefined) return undefined;
  const age = summary.medianValue === undefined ? "" : ` · ${summary.medianValue.toFixed(0)} ms`;
  const racer =
    cameraFps === undefined ? "" : ` The racer's camera delivers ${cameraFps.toFixed(0)} fps.`;
  return {
    text: `${summary.perSecond.toFixed(0)} fps${age}`,
    details: `Pictures shown per second, and frame age: time from the racer receiving a frame to it being shown here, median over 2 s, on the robot's clock as its states report it.${racer}`,
  };
}

function savePicture(picture: Picture): void {
  const url = URL.createObjectURL(new Blob([picture.jpeg], { type: "image/jpeg" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `frame-${String(picture.seq).padStart(6, "0")}.jpg`;
  link.click();
  // Some browsers read the URL after click() returns.
  setTimeout(() => URL.revokeObjectURL(url), READOUT_REFRESH_MS);
}

/**
 * The racer's camera, letterboxed on a canvas straight from the decoded
 * bitmap, so a frame never renders React; video is asked for only while the
 * page is visible. An aiming overlay helps set the camera pitch, and the
 * current frame saves as the JPEG the camera produced.
 */
export function CameraView() {
  const connection = useConnectionState();
  const hello = useHello();
  const cameraFps = useRacerStateSelector((state) => state?.camera_fps);
  const isPageVisible = usePageVisible();
  const { token } = useTheme();
  const [picture] = useState(() => new CameraPicture());
  const [isAiming, setIsAiming] = useState(false);
  const [info, setInfo] = useState<Readout | undefined>(undefined);
  const hasPicture = useSyncExternalStore(
    (onChange) => picture.subscribe(onChange),
    () => picture.picture !== undefined,
  );
  const isUndecodable = useSyncExternalStore(
    (onChange) => picture.subscribe(onChange),
    () => picture.isUndecodable,
  );
  const canvas = useRef<HTMLCanvasElement>(null);
  const shown = useRef(new RateMeter());
  const clock = useRef(new RobotClock());
  const cameraFpsRef = useRef(cameraFps);
  const isConnected = connection === "connected";
  const isActive = isConnected && isPageVisible;

  useEffect(() => {
    cameraFpsRef.current = cameraFps;
  }, [cameraFps]);

  useEffect(() => {
    picture.setActive(isActive);
    return () => picture.setActive(false);
  }, [picture, isActive]);
  useFrameListener((frame) => picture.offer(frame), { isSubscribed: isActive });
  useRacerStateListener((state) => clock.current.add(state.t, Date.now()));

  const lineColor = token("--color-data-yellow-2");
  const lineShadow = token("--color-data-gray-5");
  useEffect(() => {
    const element = canvas.current;
    const context = element?.getContext("2d");
    if (!element || !context) return;
    let scheduled = 0;
    let paintedSeq: number | undefined;

    const paint = () => {
      scheduled = 0;
      const startedAt = performance.now();
      context.clearRect(0, 0, element.width, element.height);
      const current = picture.picture;
      if (current === undefined) return;
      if (current.seq !== paintedSeq) {
        paintedSeq = current.seq;
        const robotNow = clock.current.robotSeconds(Date.now());
        shown.current.add(
          performance.now(),
          robotNow === undefined ? undefined : (robotNow - current.t) * 1000,
        );
      }
      const area = containRect(current.bitmap.width / current.bitmap.height, element);
      context.drawImage(current.bitmap, area.x, area.y, area.width, area.height);
      if (isAiming) {
        const scale = window.devicePixelRatio;
        const { lines, ring } = aimingOverlay(
          area,
          Math.min(area.width, area.height) * CROSSHAIR_SHARE * 2,
        );
        for (const [color, width] of [
          [lineShadow, 3 * scale],
          [lineColor, scale],
        ] as const) {
          context.strokeStyle = color;
          context.lineWidth = width;
          context.beginPath();
          for (const [x1, y1, x2, y2] of lines) {
            context.moveTo(x1, y1);
            context.lineTo(x2, y2);
          }
          context.moveTo(ring.x + ring.radius, ring.y);
          context.arc(ring.x, ring.y, ring.radius, 0, 2 * Math.PI);
          context.stroke();
        }
      }
      measureSince("camera view: draw", startedAt);
    };
    const request = () => {
      scheduled ||= requestAnimationFrame(paint);
    };
    const resize = () => {
      const scale = window.devicePixelRatio;
      element.width = Math.round(element.clientWidth * scale);
      element.height = Math.round(element.clientHeight * scale);
      request();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    const unsubscribe = picture.subscribe(request);
    request();
    return () => {
      unsubscribe();
      observer.disconnect();
      cancelAnimationFrame(scheduled);
    };
  }, [picture, isAiming, lineColor, lineShadow]);

  useEffect(() => {
    const timer = setInterval(() => {
      const next = readout(shown.current, performance.now(), cameraFpsRef.current);
      setInfo((previous) =>
        previous?.text === next?.text && previous?.details === next?.details ? previous : next,
      );
    }, READOUT_REFRESH_MS);
    return () => clearInterval(timer);
  }, []);

  const empty = !isConnected
    ? {
        title: connection === "connecting" ? "Connecting to racer" : "Racer disconnected",
        description: "The picture appears once the racer answers. It is tried again on its own.",
      }
    : isUndecodable
      ? {
          title: "Camera frames cannot be shown",
          description: "This browser could not decode the racer's JPEG frames.",
        }
      : !hasPicture
        ? {
            title: "No camera picture",
            description:
              cameraFps === 0
                ? "The racer is up, but its camera delivers no frames. Check the camera and the racer's log."
                : hello === undefined
                  ? "Waiting for the racer."
                  : `Waiting for frames from the ${String(hello.camera_width)} × ${String(hello.camera_height)} camera.`,
          }
        : undefined;

  return (
    <Panel
      title="Camera"
      status={
        <HStack className={styles.tools} gap={1} align="center">
          {hasPicture && info !== undefined && (
            <Tooltip content={info.details}>
              <Text type="supporting" color="secondary" hasTabularNumbers maxLines={1}>
                {info.text}
              </Text>
            </Tooltip>
          )}
          <ToggleButton
            label="Aiming overlay"
            tooltip="Aiming overlay: centre crosshair, centre line and thirds, for setting the camera pitch"
            icon={<Icon icon={Crosshair} />}
            isIconOnly
            size="sm"
            isPressed={isAiming}
            onPressedChange={setIsAiming}
          />
          <IconButton
            label="Save frame"
            tooltip="Save the current frame as the camera's JPEG"
            icon={<Icon icon={Download} />}
            variant="ghost"
            size="sm"
            isDisabled={!hasPicture}
            onClick={() => {
              if (picture.picture !== undefined) savePicture(picture.picture);
            }}
          />
        </HStack>
      }
    >
      <div className={styles.frame}>
        <canvas
          ref={canvas}
          className={styles.picture}
          hidden={empty !== undefined}
          role="img"
          aria-label={isAiming ? "Camera picture with the aiming overlay" : "Camera picture"}
        />
        {empty !== undefined && (
          <EmptyState
            isCompact
            icon={<Icon icon={CameraOff} />}
            title={empty.title}
            description={empty.description}
          />
        )}
      </div>
    </Panel>
  );
}
