import { useState } from "react";
import { Button } from "@astryxdesign/core/Button";
import { Divider } from "@astryxdesign/core/Divider";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { Heading } from "@astryxdesign/core/Heading";
import { HStack } from "@astryxdesign/core/HStack";
import { Icon } from "@astryxdesign/core/Icon";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { VStack } from "@astryxdesign/core/VStack";
import { Circle, Square, Unplug } from "lucide-react";

import { useConnectionState, useRacerStateSelector, useSend } from "../../racer";
import { StatusLabel } from "../../ui/StatusLabel";
import { RUN_LABEL } from "../../wire";

const DEFAULT_LABEL = "manual";

interface Recording {
  run: string | null;
  frames: number;
}

function sameRecording(a: Recording | undefined, b: Recording | undefined): boolean {
  return a?.run === b?.run && a?.frames === b?.frames;
}

function labelProblem(label: string): string | undefined {
  if (label === "") return "Enter a label for the run.";
  if (!RUN_LABEL.test(label)) {
    return "Use a–z, 0–9, - or _, up to 40.";
  }
  return undefined;
}

/**
 * Starts and stops a run on the racer, which records every camera frame and
 * the applied wheel duty to its disk. The racer's refusals show as toasts.
 */
export function RecordPanel() {
  const connection = useConnectionState();
  const recording = useRacerStateSelector(
    (state) => state && { run: state.recording, frames: state.recorded_frames },
    { isEqual: sameRecording },
  );
  const send = useSend();
  const [label, setLabel] = useState(DEFAULT_LABEL);
  const problem = labelProblem(label);

  if (connection !== "connected" || recording === undefined) {
    return (
      <VStack padding={4}>
        <EmptyState
          isCompact
          icon={<Icon icon={Unplug} />}
          title={connection === "connecting" ? "Connecting to racer" : "Racer disconnected"}
          description="Recording will be available once the racer answers."
        />
      </VStack>
    );
  }

  const isRecording = recording.run !== null;
  function start() {
    if (problem === undefined) send({ type: "record", on: true, label });
  }

  return (
    <VStack padding={4} gap={5}>
      <VStack gap={3}>
        <HStack justify="between" align="center" gap={2} wrap="wrap">
          <Heading level={3}>Run</Heading>
          {isRecording ? (
            <StatusLabel label="Recording" tone="error" isPulsing />
          ) : (
            <StatusLabel label="Not recording" tone="neutral" />
          )}
        </HStack>
        {isRecording ? (
          <VStack gap={1}>
            <Text type="code" maxLines={1}>
              {recording.run}
            </Text>
            <Text type="supporting" hasTabularNumbers>
              {`${String(recording.frames)} ${recording.frames === 1 ? "frame" : "frames"} recorded`}
            </Text>
          </VStack>
        ) : (
          <TextInput
            label="Label"
            description="Becomes part of the run's name, after its start time."
            value={label}
            onChange={setLabel}
            onEnter={start}
            status={problem === undefined ? undefined : { type: "error", message: problem }}
            statusVariant="detached"
            autoCapitalize="none"
            hasAutoCorrect={false}
            hasSpellCheck={false}
            width="100%"
          />
        )}
        {isRecording ? (
          <Button
            label="Stop recording"
            icon={<Icon icon={Square} />}
            onClick={() => send({ type: "record", on: false, label: "" })}
            width="100%"
          />
        ) : (
          <Button
            label="Start recording"
            variant="primary"
            icon={<Icon icon={Circle} />}
            onClick={start}
            isDisabled={problem !== undefined}
            width="100%"
          />
        )}
      </VStack>
      <Divider />
      <VStack gap={1}>
        <Text type="supporting">Runs stay on the robot. To copy them to the laptop, run:</Text>
        <Text type="code" size="sm">
          just station pull USER@HOST
        </Text>
      </VStack>
    </VStack>
  );
}
