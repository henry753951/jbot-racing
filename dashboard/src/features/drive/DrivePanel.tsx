import { useRef, useState } from "react";
import { Divider } from "@astryxdesign/core/Divider";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { Heading } from "@astryxdesign/core/Heading";
import { HStack } from "@astryxdesign/core/HStack";
import { InfoTip } from "@astryxdesign/core/InfoTip";
import { Text } from "@astryxdesign/core/Text";
import { VStack } from "@astryxdesign/core/VStack";

import { useConnectionState, useRacerStateSelector, useSend } from "../../racer";
import { InactivePad, Joystick } from "./Joystick";
import { LimitSlider } from "./LimitSlider";
import { stickDuty } from "./stick";
import type { Stick } from "./stick";
import { useDriveCommands } from "./useDriveCommands";
import { WheelReadout } from "./WheelReadout";

const DEFAULT_STICK_SCALE = 0.5;

function percent(value: number): string {
  return `${(value * 100).toFixed(0)}%`;
}

/** The racer's duty limit, edited by drag and sent when the drag ends. */
function MaxDutySlider() {
  const send = useSend();
  const maxDuty = useRacerStateSelector((state) => state?.max_duty);
  const [draft, setDraft] = useState<number | undefined>(undefined);
  // Hold the dragged value until the racer reports it, so the thumb does not jump back.
  if (draft !== undefined && draft === maxDuty) setDraft(undefined);
  if (maxDuty === undefined) return null;
  return (
    <LimitSlider
      label="Max duty"
      value={draft ?? maxDuty}
      onChange={setDraft}
      onChangeEnd={(value) => {
        // Slider steps carry float noise; the racer echoes exactly what it is sent.
        const rounded = Math.round(value * 100) / 100;
        if (send({ type: "set_max_duty", max_duty: rounded })) setDraft(rounded);
        else setDraft(undefined);
      }}
      min={0.05}
      max={1}
      step={0.05}
      format={percent}
      description="The racer clamps every wheel to this, from any client."
    />
  );
}

export function DrivePanel() {
  const connection = useConnectionState();
  const estopped = useRacerStateSelector((state) => state?.estopped);
  const [stickScale, setStickScale] = useState(DEFAULT_STICK_SCALE);
  // The stick moves at pointer rate; only holding it or letting go renders.
  // Losing the right to drive unmounts the pad, which lets go.
  const stick = useRef<Stick | null>(null);
  const [isHeld, setIsHeld] = useState(false);
  const canDrive = connection === "connected" && estopped === false;

  useDriveCommands(
    canDrive && isHeld ? () => stickDuty(stick.current ?? { x: 0, y: 0 }, stickScale) : null,
  );

  if (connection !== "connected") {
    return (
      <VStack padding={4}>
        <EmptyState
          isCompact
          icon={<InactivePad disconnected />}
          title={connection === "connecting" ? "Connecting to racer" : "Racer disconnected"}
          description="Driving will be available once the racer answers."
        />
      </VStack>
    );
  }

  return (
    <VStack padding={4} gap={5}>
      {estopped !== false ? (
        <EmptyState
          isCompact
          icon={<InactivePad />}
          title={estopped === true ? "E-stop engaged" : "Waiting for the racer"}
          description={
            estopped === true
              ? "Release the e-stop in the top bar to drive."
              : "Driving starts once the racer reports its state."
          }
        />
      ) : (
        <VStack gap={2} align="center">
          <Joystick
            onChange={(next) => {
              stick.current = next;
              setIsHeld(next !== null);
            }}
          />
          <HStack gap={1} align="center">
            <Text type="supporting">{isHeld ? "Release to stop" : "Hold and drag to drive"}</Text>
            <InfoTip
              label="Keyboard driving"
              content="Focus the pad and hold WASD or the arrow keys. Release the keys or move focus away to stop."
            />
          </HStack>
        </VStack>
      )}
      <Divider />
      <VStack gap={4}>
        <Heading level={3}>Duty limits</Heading>
        <LimitSlider
          label="Stick scale"
          value={stickScale}
          onChange={setStickScale}
          min={0.1}
          max={1}
          step={0.05}
          format={percent}
          description="Wheel duty at full stick, on this page only."
        />
        <MaxDutySlider />
      </VStack>
      <WheelReadout />
    </VStack>
  );
}
