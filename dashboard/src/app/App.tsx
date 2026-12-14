import { useId, useState } from "react";
import { AppShell } from "@astryxdesign/core/AppShell";
import { Heading } from "@astryxdesign/core/Heading";
import { Icon } from "@astryxdesign/core/Icon";
import { Text } from "@astryxdesign/core/Text";
import { Theme } from "@astryxdesign/core/theme";
import { useToast } from "@astryxdesign/core/Toast";
import { TopNav } from "@astryxdesign/core/TopNav";
import { Bot } from "lucide-react";

import { themes, defaultThemeSlug } from "../astryx-themes";
import { CameraView } from "../features/camera/CameraView";
import { useConnectionState, useHello, useRacerErrors } from "../racer";
import { StatusLabel } from "../ui/StatusLabel";
import { StopButton } from "../ui/StopButton";
import { ControlTabList, ControlTabPanel } from "./ControlTabs";
import type { ControlTab } from "./ControlTabs";
import styles from "./App.module.css";

function ConnectionLabel() {
  const connection = useConnectionState();
  switch (connection) {
    case "connected":
      return <StatusLabel label="Connected" tone="success" />;
    case "connecting":
      return <StatusLabel label="Connecting" tone="accent" isPulsing />;
    case "disconnected":
      return (
        <StatusLabel
          label="Disconnected"
          tone="error"
          tooltip="The racer is not answering; the page keeps trying. The racer stops the motors when the driving page's connection drops."
        />
      );
  }
}

/** Every request the racer refused, once per distinct message while it shows. */
function RacerErrorToasts() {
  const showToast = useToast();
  useRacerErrors((message) =>
    showToast({ type: "error", body: `Racer: ${message}`, uniqueID: `racer-error:${message}` }),
  );
  return null;
}

/**
 * One tree at every width, laid out by CSS: above 768px the camera fills the
 * page beside a 400px controls column whose tab strip stays pinned while the
 * panel scrolls; at 768px and below the camera takes half the screen and the
 * tab strip sticks below it as the page scrolls. Keeping the tree the same
 * means crossing the breakpoint never drops the picture.
 */
function Workspace() {
  const [tab, setTab] = useState<ControlTab>("drive");
  const panelId = useId();
  return (
    <div className={styles.workspace}>
      <div className={styles.camera}>
        <CameraView />
      </div>
      <section className={styles.controls} aria-label="Controls">
        <div className={styles.tabs}>
          <div className={styles.strip}>
            <ControlTabList selected={tab} onSelect={setTab} panelId={panelId} />
          </div>
        </div>
        <div className={styles.panel}>
          <ControlTabPanel selected={tab} id={panelId} />
        </div>
      </section>
    </div>
  );
}

export function App() {
  const name = useHello()?.name;
  return (
    <Theme theme={themes[defaultThemeSlug]} mode="system">
      <AppShell
        topNav={
          <TopNav
            heading={
              <div className={styles.navStart}>
                <div className={styles.brand}>
                  <Icon icon={Bot} />
                  <Heading level={3}>JBot Racing</Heading>
                </div>
                {name !== undefined && (
                  <span className={styles.robot}>
                    <Text type="label" color="secondary" maxLines={1}>
                      {name}
                    </Text>
                  </span>
                )}
              </div>
            }
            endContent={
              <div className={styles.navEnd}>
                <ConnectionLabel />
                <StopButton />
              </div>
            }
          />
        }
      >
        <RacerErrorToasts />
        <Workspace />
      </AppShell>
    </Theme>
  );
}
