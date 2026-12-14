import { HStack } from "@astryxdesign/core/HStack";
import { Slider } from "@astryxdesign/core/Slider";
import { Text } from "@astryxdesign/core/Text";
import { VStack } from "@astryxdesign/core/VStack";

interface LimitSliderProps {
  label: string;
  value: number;
  onChange: (value: number) => void;
  /** Once per drag or keyboard step, when the value settles. */
  onChangeEnd?: (value: number) => void;
  min: number;
  max: number;
  step: number;
  format: (value: number) => string;
  /** Shown under the label: what the value does, in a few words. */
  description?: string;
}

/**
 * A slider whose value sits on the label row, right-aligned in tabular
 * figures, so stacked sliders keep full-width tracks of equal length.
 */
export function LimitSlider({
  label,
  value,
  onChange,
  onChangeEnd,
  min,
  max,
  step,
  format,
  description,
}: LimitSliderProps) {
  return (
    <VStack gap={1}>
      <HStack justify="between" align="center" aria-hidden>
        <Text type="label" color="secondary">
          {label}
        </Text>
        <Text type="label" weight="semibold" hasTabularNumbers>
          {format(value)}
        </Text>
      </HStack>
      <Slider
        label={label}
        isLabelHidden
        value={value}
        onChange={(next: number) => onChange(next)}
        onChangeEnd={onChangeEnd && ((next: number) => onChangeEnd(next))}
        min={min}
        max={max}
        step={step}
        valueDisplay="none"
        formatValue={format}
        description={description}
      />
    </VStack>
  );
}
