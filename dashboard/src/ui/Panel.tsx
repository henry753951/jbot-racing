import { useId } from "react";
import type { ReactNode } from "react";
import { Heading } from "@astryxdesign/core/Heading";
import { HStack } from "@astryxdesign/core/HStack";
import { VStack } from "@astryxdesign/core/VStack";

import styles from "./Panel.module.css";

interface PanelProps {
  title: string;
  /** Compact live status shown at the end of the title row. */
  status?: ReactNode;
  children: ReactNode;
}

/** A titled region of the dashboard whose body fills the remaining height. */
export function Panel({ title, status, children }: PanelProps) {
  const headingId = useId();
  return (
    <VStack
      className={styles.root}
      as="section"
      aria-labelledby={headingId}
      gap={3}
      padding={4}
      height="100%"
    >
      <HStack className={styles.heading} align="center" gap={3} wrap="wrap">
        <Heading level={2} id={headingId}>
          {title}
        </Heading>
        {status}
      </HStack>
      <div className={styles.body}>{children}</div>
    </VStack>
  );
}
