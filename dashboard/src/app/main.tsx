import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import "./global.css";
import { App } from "./App";
import { RacerClient, RacerProvider, sameOriginRacerUrl } from "../racer";

const root = document.getElementById("root");
if (root === null) throw new Error("index.html is missing #root");

const client = new RacerClient({ url: sameOriginRacerUrl(window.location) });
client.connect();

createRoot(root).render(
  <StrictMode>
    <RacerProvider client={client}>
      <App />
    </RacerProvider>
  </StrictMode>,
);
