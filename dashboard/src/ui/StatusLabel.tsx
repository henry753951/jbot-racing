import { HStack } from "@astryxdesign/core/HStack";
import { StatusDot } from "@astryxdesign/core/StatusDot";
import { Text } from "@astryxdesign/core/Text";

export type StatusTone = "neutral" | "accent" | "success" | "warning" | "error";

interface StatusLabelProps {
  label: string;
  tone: StatusTone;
  /** For states in progress: connecting, running. */
  isPulsing?: boolean;
  /** Longer explanation on hover and focus of the dot. */
  tooltip?: string;
}

/**
 * The dashboard's one status chip: a coloured dot and its name, so no state
 * is told by colour alone. Announced when it changes.
 */
export function StatusLabel({ label, tone, isPulsing = false, tooltip }: StatusLabelProps) {
  return (
    <HStack role="status" gap={1.5} align="center">
      <StatusDot variant={tone} label={label} isPulsing={isPulsing} tooltip={tooltip} />
      <Text type="label" color="secondary" aria-hidden>
        {label}
      </Text>
    </HStack>
  );
}
