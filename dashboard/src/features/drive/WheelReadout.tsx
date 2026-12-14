import { Divider } from "@astryxdesign/core/Divider";
import { Heading } from "@astryxdesign/core/Heading";
import { HStack } from "@astryxdesign/core/HStack";
import { Text } from "@astryxdesign/core/Text";
import { VStack } from "@astryxdesign/core/VStack";

import { useRacerStateSelector } from "../../racer";
import styles from "./WheelReadout.module.css";

function WheelBar({ side, duty }: { side: string; duty: number }) {
  const percent = Math.round(duty * 100);
  const reach = `${String(Math.min(50, Math.abs(duty) * 50))}%`;
  return (
    <VStack gap={1} align="center" className={styles.wheel}>
      <div
        className={styles.track}
        role="meter"
        aria-label={`${side} wheel duty`}
        aria-valuemin={-100}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={`${String(percent)}%`}
      >
        <div
          className={styles.fill}
          style={duty >= 0 ? { bottom: "50%", height: reach } : { top: "50%", height: reach }}
        />
      </div>
      <Text type="supporting" hasTabularNumbers>
        {`${String(percent)}%`}
      </Text>
      <Text type="supporting">{side}</Text>
    </VStack>
  );
}

function sameDuty(
  a: { left: number; right: number } | undefined,
  b: { left: number; right: number } | undefined,
): boolean {
  return a?.left === b?.left && a?.right === b?.right;
}

/**
 * The duty the motors have now, after the racer's safety rules, as one bar
 * per wheel centred on zero: up is forward. Re-renders only when it changes.
 * Nothing until the racer reports, and nothing while disconnected: its last
 * report is not what the wheels are doing now.
 */
export function WheelReadout() {
  const applied = useRacerStateSelector(
    (state) => state && { left: state.left, right: state.right },
    { isEqual: sameDuty },
  );
  if (applied === undefined) return null;
  return (
    <VStack gap={4}>
      <Divider />
      <Heading level={3}>Wheel duty</Heading>
      <HStack gap={6} justify="center">
        <WheelBar side="Left" duty={applied.left} />
        <WheelBar side="Right" duty={applied.right} />
      </HStack>
    </VStack>
  );
}
