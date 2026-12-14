import { Tab, TabList } from "@astryxdesign/core/TabList";

import { DrivePanel } from "../features/drive/DrivePanel";
import { RecordPanel } from "../features/record/RecordPanel";

const TABS = [
  { value: "drive", label: "Drive", Panel: DrivePanel },
  { value: "record", label: "Record", Panel: RecordPanel },
] as const;

export type ControlTab = (typeof TABS)[number]["value"];

interface ControlTabListProps {
  selected: ControlTab;
  onSelect: (tab: ControlTab) => void;
  panelId: string;
}

export function ControlTabList({ selected, onSelect, panelId }: ControlTabListProps) {
  return (
    <TabList
      role="tablist"
      value={selected}
      onChange={(value) => {
        const tab = TABS.find((candidate) => candidate.value === value);
        if (tab !== undefined) onSelect(tab.value);
      }}
      layout="fill"
      size="lg"
    >
      {TABS.map(({ value, label }) => (
        <Tab key={value} value={value} label={label} panelId={panelId} />
      ))}
    </TabList>
  );
}

/**
 * Only the selected panel is mounted, so leaving Drive unmounts it and stops
 * any drive in progress.
 */
export function ControlTabPanel({ selected, id }: { selected: ControlTab; id: string }) {
  const { label, Panel } = TABS.find((tab) => tab.value === selected) ?? TABS[0];
  return (
    <div id={id} role="tabpanel" aria-label={label}>
      <div className="panel-arrival">
        <Panel />
      </div>
    </div>
  );
}
